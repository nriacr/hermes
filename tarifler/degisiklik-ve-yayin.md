# Değişiklik, yayın ve kurulum akışı

## Önkoşul

- Geliştirme, test, sürüm, yayın veya Pi kurulumu istenmişse oku. Yetki yalnız açık iş talimatıyla verilir; yalnız analiz isteği kurulum yetkisi vermez. Alfred ortak işlem kilidi: [Alfred tarifleri](https://github.com/nriacr/alfred/blob/main/tarifler/dizin.md).

## Adımlar

### Açık geliştirme ve kurulum yetkisi (Nuri, 2026-11-02)

For development and bug fixes explicitly requested by Nuri, the working agent
is authorized to prepare diagnostic code, intermediate test releases and new
features, test them, publish to GitHub main, install on the Pi and verify live
behavior. Necessary Hermes restarts are included; do not request approval again
for each installation within that requested work. This includes the Trendyol
variant diagnostic installation prepared on 2026-11-02.

Existing backup, source equality, testing and user-data protection requirements
remain in force. Data deletion and restoration from a backup require separate
explicit authorization. Real site-read tests run through Hermes on the Pi.
This work authorization does not override platform access or approval decisions.

1. Inspect the current implementation and relevant tests before editing.
2. Confirm the working tree and current version in `ha-addon/config.yaml`.
3. Add a regression test that demonstrates parser or business-rule bugs.
4. Make the smallest coherent architectural change; remove superseded logic.
5. Run focused tests (`tests/`, `python -m unittest`) while iterating, then
   run `sh tools/check.sh` before release.
6. The owner's 2026-10-14 decision retires the Home Assistant release
   coordinator. Codex, Claude and other authorized agents may each publish,
   install and verify their own changes under the existing human instruction.
   No chat ID, HA_RELEASE_OPERATOR, queue submission or coordinator approval is
   required. Analysis-only requests do not authorize installation.
7. Work in a separate topic worktree. Integrate onto current origin/main without
   overwriting another agent's work. Keep only your own topic in the commit.
8. Use the canonical Home Assistant bin/ha-exclusive for the entire multi-step
   publish/install transaction. It is a process mutex, independent of agent
   identity. The installer and rollback scripts acquire it automatically.
   Reserve runtime versions with bin/ha-version --repo WORKTREE --change patch;
   it fetches current main and considers all prior reservations, including the
   retired queue's numbers. Never recycle a reserved/published number. Update
   ha-addon/CHANGELOG.md for each runtime release. Documentation/tool-only
   changes do not bump the running application version.
9. Preserve the repository's own .githooks/pre-push access/workflow check. It
   contains no chat ownership guard. Never print credentials or bypass a real
   access denial. Installation retains tests, daily backup validation, exact
   installed version, runtime health and behavior-specific live verification.
10. After each job, update only its relevant entries in changelogs/durum.md:
    done, planned, blocked/not done (with reason), actual checks and publication/
    installation status. Include date/Agent and necessary backup/rollback evidence
    for live changes. Do not create a separate job report unless the user asks.
    Keep required ha-addon/CHANGELOG.md release notes short. Never claim tests or
    installation that did not happen. Merge concurrent list edits without loss.
    Read Alfred's tarifler/dizin.md (docs/YAYIN_AKISI.md was retired) when relevant; its current rules
    supersede old worktree instructions. Preserve required checks and data safety.

The owner updated the backup policy on 2026-10-09: Home Assistant's own daily
full backup is the backup schedule. Do not schedule backups or backup checks
from Codex, and do not create a new backup for each update. Before installation,
verify and reuse the newest available full backup containing Hermes. Create an
additional backup only when the owner explicitly asks. Restoring a daily backup
also restores its code and data; changes since that backup are lost.
`tools/install_rpi.sh` therefore refuses to start when the working tree is dirty, when HEAD is not
exactly origin/main (Home Assistant installs the code on GitHub main), or when the newest
usable backup is older than 36 hours (`HERMES_BACKUP_MAX_AGE_HOURS`).

Going back from a bad release is a code rollback, not a data restore: run
`sh tools/prepare_code_rollback.sh <good-commit>`, which republishes the earlier add-on code as a new
patch version under `bin/ha-exclusive` (it commits only; push and `tools/install_rpi.sh` follow).
`tools/rollback_rpi.sh` restores Hermes's `/data` from the backup and runs only with the owner's explicit
approval and `HERMES_CONFIRM_DATA_RESTORE=evet`.

Documentation and deployment-tool-only changes do not require an add-on version bump.

### Tamamlanma ölçütü

- The reported behavior is fixed at its root and covered by a regression test.
- Other providers still pass their tests.
- `sh tools/check.sh` passes.
- Ingress/public/mobile parity is preserved.
- No secrets or runtime state are committed.
- Runtime changes include a version bump and are pushed to GitHub.
- The Raspberry Pi add-on is updated after each runtime release and its
  installed version/state are verified.
- Relevant changelogs/durum.md entries record actual changes/checks briefly;
  avoid separate reports and redundant messages.

## Kabul

- Tamamlanma ölçütündeki her madde sağlanmıştır; `sh tools/check.sh` geçer; çalışma zamanı değişikliğinde kurulu sürüm ve canlı davranış doğrulanmıştır.

## Durma koşulu

- Çalışma kopyası kirliyse, HEAD `origin/main` değilse veya en yeni yedek 36 saatten eskiyse `tools/install_rpi.sh` başlamaz; atlatma. Yapılandırma kontrolü başarısızsa yeniden başlatma yok. Veri geri yükleme ayrı açık insan yetkisi ister.
