# Home Assistant uyumluluğu

## Önkoşul

- Eklenti ayarı, port, Supervisor erişimi, sağlık yolu, sensör veya olay adı değişiyorsa oku.

## Adımlar

- Keep add-on slug `hermes`, ingress port `8099`, public port `8100`, and health
  route `/health` unless an explicit migration is approved.
- Preserve `hassio_api: true`; settings writes and restarts depend on Supervisor
  access through the add-on's own `/addons/self/...` endpoint (4.2.5 dropped
  `hassio_role: manager`; if that ever stops working, restore it and the
  slug-based path from 4.2.4). `homeassistant_api: true` publishes the
  Hermes sensors and the `hermes_firsat` event; their names are a public
  interface for the user's automations.
- Each site reads in its own sequential queue; never add parallel requests
  within one site. Shared cycle state is changed only under the monitor lock.
- The container runs one process (`python -m hermes`): the monitor loop in the
  main thread; the ingress (8099) and public (8100) servers and Telegram in
  threads. A single coordinator schedules independent site rounds and one durable
  notification consumer. Shared state is changed under the monitor lock, including
  delivery acknowledgement. Panel resets are queued at a barrier between active rounds.
- `/health` reports the monitor: it fails when the loop has stopped or a cycle
  hangs, and the Supervisor watchdog then restarts Hermes. With invalid
  settings the panel stays up (health ok) and shows the error.
- Persistent runtime data stays under `/data`; code stays under `/app`.
- Do not expose the public dashboard without its token path and the user's
  reverse proxy/tunnel controls.

## Kabul

- Eklenti adı `hermes`, portlar 8099/8100 ve `/health` korunur; sensör ve `hermes_firsat` olayı adları değişmez.

## Durma koşulu

- Açık bir geçiş onayı olmadan bu genel arayüzler değiştirilmez. Halka açık panel jetonsuz ve kullanıcının ters vekil/tünel denetimi olmadan açılmaz.
