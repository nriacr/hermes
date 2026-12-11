#!/usr/bin/python3
"""Authenticated, internal Amazon cart transport. No checkout or generic CDP API."""
import hmac
import json
import os
import re
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request, urlopen

import websocket

ROOT = Path('/share/hermes-cart')
TOKEN = secrets.token_urlsafe(48)
CART_URL = 'https://www.amazon.com.tr/gp/cart/view.html'
# Only these short codes leave the bridge; no URL, HTML or exception text.
ERRORS = {'unsupported_request', 'unsupported_save_fields', 'unsupported_cart_fields', 'browser_not_running',
          'amazon_page_required', 'amazon_read_failed'}


# view='cart': Chromium reduces the ~1 MB cart page to the few fields the cart flow needs,
# so neither the page nor its personal details cross to Hermes. Fixed code, no caller input.
CART_SUMMARY_JS = r'''(h)=>{const nav=(h.match(/id="nav-link-accountList-nav-line-1"[^>]*>([^<]*)</)||[])[1];
if(nav===undefined||!h.includes('id="sc-active-cart"'))return null;
const tok=(m)=>{const i=h.indexOf(m);if(i<0)return '';const t=/name="anti-csrftoken-a2z"\s+value="([^"]+)"/.exec(h.slice(i));return t?t[1]:'';};
const rows=[...h.matchAll(/<div\b[^>]*\bdata-itemtype="active"[^>]*>/g)].map(m=>{
const a=Object.fromEntries([...m[0].matchAll(/\b(data-[a-z-]+)="([^"]*)"/g)].map(x=>[x[1],x[2]]));
const n='name="submit.save-for-later.'+a['data-itemid']+'"';const j=h.indexOf(n);
const v=j<0?null:/^\s+value="([^"]*)"/.exec(h.slice(j+n.length,j+n.length+200));
return {asin:a['data-asin']||'',itemid:a['data-itemid']||'',price:a['data-price']||'',quantity:a['data-quantity']||'',save_value:v?v[1]:''};});
return {nav,rows,cart_token:tok('id="activeCartViewForm"'),add_token:tok('class="add-to-cart-data')};}'''

# view='offer': the product/offer-listing page reduced to its add-to-cart offers: the new
# offer of the buy box and every Amazon Depo second-hand offer. Fixed code, no caller input.
OFFER_SUMMARY_JS = r'''(h)=>{const d=new DOMParser().parseFromString(h,'text/html');
const f=(e)=>{if(!e)return null;const v=(n)=>{const i=e.querySelector('input[name="'+n+'"]');return i?i.value:'';};
const id=v('items[0.base][offerListingId]')||v('offerListingID');
return id?{offer_id:id,price:v('items[0.base][customerVisiblePrice][amount]'),token:v('anti-csrftoken-a2z')}:null;};
const usedSel='#usedBuySection, #usedAccordionRow, [data-csa-c-slot-id="usedAccordionRow"], #aod-offer, .aod-offer';
const depo=[...d.querySelectorAll('#usedBuySection, #usedAccordionRow, #aod-offer, .aod-offer')].filter(c=>{
const t=(c.textContent||'').toLocaleLowerCase('tr');return t.includes('amazon depo')&&(t.includes('ikinci el')||t.includes('kullanılmış'));})
.map(f).filter(Boolean);
d.querySelectorAll(usedSel).forEach(e=>e.remove());
return {captcha:!!d.querySelector('form[action*="validateCaptcha"]'),new:f(d.querySelector('#addToCart')),depo};}'''


class BridgeError(ValueError):
    pass


def allowed(method, url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc != 'www.amazon.com.tr' or p.fragment:
        return False
    if p.path.startswith('/gp/aod/ajax'):
        query = dict(parse_qsl(p.query))
        return method == 'GET' and set(query) <= {'asin', 'pc'} and bool(re.fullmatch('[A-Z0-9]{10}', query.get('asin', ''))) and query.get('pc', 'dp') == 'dp'
    if p.query and (p.query != 'condition=used' or not p.path.startswith('/gp/offer-listing/')):
        return False
    if method == 'GET':
        return bool(re.fullmatch(r'/(?:dp/[A-Z0-9]{10}/?|gp/offer-listing/[A-Z0-9]{10}/?|gp/cart/view.html)', p.path))
    return method == 'POST' and bool(re.fullmatch(
        r'/(?:gp/add-to-cart(?:/ref=[A-Za-z0-9_-]+)?/?|gp/aws/cart/add.html|cart/add-to-cart(?:/ref=[A-Za-z0-9_-]+)?|cart(?:/ref=[A-Za-z0-9_-]+)?|gp/cart/view.html)', p.path))


def amazon_page():
    """The Amazon tab whose cookies authenticate the fetch; reopens the cart tab when it was closed."""
    try:
        pages = json.loads(urlopen('http://127.0.0.1:9222/json/list', timeout=3).read())
    except OSError:
        raise BridgeError('browser_not_running') from None
    page = next((p for p in pages if p.get('type') == 'page'
                 and urlsplit(p.get('url', '')).netloc == 'www.amazon.com.tr'), None)
    if page is None:
        try:
            page = json.loads(urlopen(Request('http://127.0.0.1:9222/json/new?' + CART_URL, method='PUT'), timeout=5).read())
            time.sleep(3)
        except OSError:
            raise BridgeError('amazon_page_required') from None
    return page


def browser_fetch(method, url, body='', view=''):
    if not allowed(method, url) or not isinstance(body, str) or len(body) > 65536 or view not in ('', 'cart', 'offer'):
        raise BridgeError('unsupported_request')
    if method == 'POST':
        fields = parse_qsl(body, keep_blank_values=True, max_num_fields=80)
        allowed_fields = {'clientName', 'ASIN', 'ASIN.1', 'asin', 'offeringID.1', 'offerListingID', 'quantity', 'quantity.1', 'submit.addToCart', 'add-to-cart', 'anti-csrftoken-a2z', 'session-id', 'storeID', 'sellerID', 'smid', 'currencyCode', 'submit.add-to-cart', 'items[0.base][asin]', 'items[0.base][offerListingId]', 'items[0.base][quantity]', 'items[0.base][customerVisiblePrice][amount]', 'items[0.base][customerVisiblePrice][currencyCode]'}
        saving = urlsplit(url).path == '/cart' or urlsplit(url).path.startswith('/cart/ref=') or urlsplit(url).path == '/gp/cart/view.html'
        if saving:
            buttons = [k for k, _ in fields if re.fullmatch(r'submit\.save-for-later\.[A-Za-z0-9_-]{1,120}', k)]
            if len(buttons) != 1 or any(k not in {'anti-csrftoken-a2z', 'csrfToken', 'hasMoreItems', *buttons} for k, _ in fields):
                raise BridgeError('unsupported_save_fields')
        elif not fields or any(k not in allowed_fields or ('quantity' in k and v != '1') for k, v in fields):
            raise BridgeError('unsupported_cart_fields')
    page = amazon_page()
    sock = websocket.create_connection(page['webSocketDebuggerUrl'], timeout=15, origin='http://localhost')
    # Cookies stay in Chromium. Only this fixed fetch expression is accepted;
    # callers cannot navigate, execute arbitrary code or access other sites.
    # A cart POST is not followed: its redirect would leave the allow-list. The caller re-reads the cart.
    options = {'method': method, 'credentials': 'include', 'redirect': 'follow' if method == 'GET' else 'manual'}
    if method == 'POST':
        options.update(body=body, headers={'Content-Type': 'application/x-www-form-urlencoded'})
    result = {'cart': '{status:r.status,cart:(' + CART_SUMMARY_JS + ')(html)}',
              'offer': '{status:r.status,offer:(' + OFFER_SUMMARY_JS + ')(html)}'}.get(view, '{status:r.status,html}')
    expression = ('(async()=>{const o=' + json.dumps(options) + ';o.signal=AbortSignal.timeout(8000);'
                  'const r=await fetch(' + json.dumps(url) + ',o);'
                  'const html=await r.text();return ' + result + ';})()')
    try:
        sock.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {
            'expression': expression, 'awaitPromise': True, 'returnByValue': True}}))
        while True:
            result = json.loads(sock.recv())
            if result.get('id') == 1:
                value = result.get('result', {}).get('result', {}).get('value')
                if not isinstance(value, dict) or len(value.get('html', '')) > 8_000_000:
                    raise BridgeError('amazon_read_failed')
                return value
    finally:
        sock.close()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass  # No URLs, headers, authenticated HTML or credentials in logs.

    def do_POST(self):
        if self.path != '/fetch' or not hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + TOKEN):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 100000:
                raise ValueError('invalid_request')
            request = json.loads(self.rfile.read(size))
            result = browser_fetch(request.get('method'), request.get('url', ''), request.get('body', ''), request.get('view', ''))
            payload = json.dumps(result).encode()
            self.send_response(200)
        except Exception as exc:
            code = str(exc) if isinstance(exc, BridgeError) and str(exc) in ERRORS else 'amazon_browser_unavailable'
            payload = json.dumps({'error': code}).encode()
            self.send_response(503)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def main():
    os.umask(0o077)
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(ROOT, 0o700)
    target = ROOT / 'bridge.json'
    temp = ROOT / 'bridge.tmp'
    temp.write_text(json.dumps({'url': 'http://local-hermes-browser:8098/fetch', 'token': TOKEN,
                                'created': time.time()}))
    os.chmod(temp, 0o600)
    temp.replace(target)
    HTTPServer(('0.0.0.0', 8098), Handler).serve_forever()


if __name__ == '__main__':
    main()
