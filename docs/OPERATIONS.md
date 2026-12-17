# Operations: the live host

Notes about the host that runs CheckIn for the owner (`omv`), and its state.
None of this is visible from the code, but it matters when a run fails. This
file names hosts, paths and accounts, so the portability test skips it. General
guidance for working on the repository is in `CLAUDE.md`. The current state of
ongoing work is in `docs/HANDOFF.md`. Open items for the host are in `TODO.md`.

## The host

`omv`: an OpenMediaVault NAS, Debian 13 trixie, Intel N95, 15 GB RAM, user `pi`.
CheckIn runs from `/home/pi/Apps/checkin`, a standalone clone on `main` (since
2026-12-05; before that it ran from the worktree `/home/pi/Apps/eportem-refactor`
of the old cron checkout `/home/pi/Apps/eportem`, both now deleted). From the
home LAN it is `ssh omv`; from outside, `ssh omve` (port 61022). Docker and
Docker Compose are installed, with nginx-proxy-manager for HTTPS (admin UI on
port 82).

## Deploying and the Git remotes

`origin` is Gitea, over HTTPS:
`https://gitea.tiorob-home.mywire.org/roberto/eportem.git` (SSH on port 22
isn't reachable from outside the LAN). Gitea pushes on to GitHub
(`github.com/rhortal/eportem`) by itself. Push to Gitea only.

## The CheckIn service (since 2026-11-24)

CheckIn has clocked for the owner since 2026-11-24 09:30, and is the only thing
that clocks since cron was removed on 2026-12-05 (D-031). Compose project
`checkin`, run from `/home/pi/Apps/checkin`, data in the volume
`checkin_checkin-data` (mounted at `/data`), settings in `.env` there (`chmod
600`), local port 8095 behind nginx-proxy-manager. Its address is
`https://checkin-app.hortal.me` since 2026-11-25 (`CHECKIN_PUBLIC_URL`; proxy
host 74, Let's Encrypt, Force SSL), watched by Montastic on `/healthz`.

`https://checkin.hortal.me` is the public website on Cloudflare Pages (project
`checkin`, built from `website/`; see `docs/HANDOFF.md`), not the app. Deploy it
with `website/deploy.sh`, from either laptop: on the work Mac it is the only
sanctioned way (wrangler there is logged in to the employer's account; the
script ignores that and uses the personal Pages-only token in the untracked
`website/deploy.env`).

To deploy the service:

```
cd /home/pi/Apps/checkin
docker compose -p checkin exec checkin python -m checkin backup
git pull -q --ff-only
docker compose -p checkin up -d --build
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8095/readyz   # 200
```

Only at a quiet time: never between 17:45 and 18:15, or within 15 minutes of any
planned clock, on a working day (the runs page or `/api/v1/runs` shows today's).
After a restart the scheduler takes its lock about 2 minutes later, once the old
container's heartbeat is stale, so re-planning shows up then. The service's day
check runs 40 minutes after the last action and alerts on Telegram and Slack.

Once a day, on the first tick after a start and then every 24 hours, the
scheduler deletes what is past its retention (D-030) and logs a
`checkin.retention` line when it deletes anything. The first run on 2026-12-05
deleted 1 expired session and 1 device grant. Runs go back to 2026-11-17 (the
cron-era runs before that were never imported), so no run log is old enough to
go before about mid-February 2027.

**Backups and rollback.** `python -m checkin backup` (above) writes
`/data/backups/checkin-YYYYMMDD-HHMMSS.db` inside the volume and keeps the
newest 7. To roll back a deploy: `git checkout -q --detach <previous commit>`,
`docker compose -p checkin up -d --build`, and if a migration ran, stop the
service and copy the backup taken before the deploy over `/data/checkin.db`
first. Return to `main` with `git checkout -q main` at the next deploy. There is
no cron fallback any more.

The read-only contract check against the real ePortem site runs inside the
container, at a time no run is due:
`docker compose -p checkin exec checkin python -m checkin check-contract --user <name>`.

## The cron era (until 2026-12-05)

Until 2026-11-24 the owner was clocked by cron calling `run.sh` in the
checkout `/home/pi/Apps/eportem`; from then until 2026-12-05 those crontab lines
were commented out as the rollback. On 2026-12-05 (D-031):

- The crontab's ePortem lines (the commented clocking and verify-day lines, the
  ePortem `MAILTO` and a commented weekly `pip3` line) were removed. The crontab
  before that is `/home/pi/crontab.bak-20261205-cron-cleanup`. The older
  `/home/pi/crontab.bak-20261124-switch` was deleted with the checkout.
- The cron checkout and the worktree were deleted, with the plaintext
  `config/.env`, `config/.env.bak` and the saved ePortem cookies. Its `logs/`
  folder (no secrets; `logs/actions.log` only goes back to 2026-11-16) is in
  `/home/pi/Backups/eportem-cron-logs-20261205.tar.gz`.
- The code is the tag `archive/cron-scripts` on Gitea.

What the cron set-up taught that still applies is in the sections below.

## The ePortem session (since 2026-12-17, D-032)

ePortem's login has Cloudflare Turnstile since 2026-12-17, which the container's
Chromium can't pass, so the service no longer logs in by itself. The owner logs in
on a laptop with `checkin.py eportem-login` (the skill, `~/.config/checkin/agent.json`
holds its token), with "Mantener sesión iniciada" ticked; the session (`.ASPXAUTH`,
8 days) is stored encrypted in `eportem_sessions`. The day check alerts on Telegram
and Slack 3 days before it ends. If a run fails with `HumanLoginNeeded`: log in again
the same way, then clock the missed action with `checkin.py clock ... --yes` if it is
still the same day. The first session was put in by hand on 2026-12-17 10:16 CET, at
the time of the first failure (run 85), before the endpoint was deployed.

## Chromium

The service uses the Chromium inside its Docker image (Debian's `chromium` and
`chromium-driver`, version-matched), only to log in when the saved ePortem
session has expired; clock actions go over HTTP (see
`docs/http-api-investigation.md`). On 2026-12-05 the image had
`156.0.8078.129`. The host has no Chromium of its own since 2026-12-05:
`chromium`, `chromium-common`, `chromium-driver` and `python3-selenium` (only
ever for cron) were removed with their now-unused dependencies (GTK 3, ATK,
dconf, icon themes). The Chromium processes still seen on the host belong to
Paperless's Gotenberg container, which bundles its own.

The `USER_AGENT` constant in `checkin/core/browser.py` names a Chrome major
version. When Chromium's major version changes, `create_driver()` notices,
restarts the browser once with the right version in the UA and logs a line
saying so; update the constant to avoid that extra start. The UA is set with
the launch flag on purpose: a per-page DevTools override would not reach the
reCAPTCHA frames.

Chromium only logs in when the login page has no Turnstile (see the section above), which on the real site is no longer the case. If logins start failing, check the run's log first. The login page rejects a
browser it thinks is automated via reCAPTCHA v3 (error "No se ha podido
verificar que no es un robot" in the page after submit). History worth knowing:
Chromium 150.0.7871.46 (July 2026) crashed with `SIGTRAP` on essentially every
headless launch on this host, an upstream regression, and was held at 149.x
from 2026-07-06 to 2026-07-27; `--single-process` still crashed on 150.x. A
quick test inside the container:
`docker compose -p checkin exec checkin chromium --headless --disable-gpu --no-sandbox --dump-dom about:blank`.

## Slack and Telegram

Each person's channels are in the database, with tokens encrypted, and are
edited on the web UI's settings page. The owner's Slack channel uses the
app's bot token (`bot_token`, `xoxb-`, scope `chat:write`) for notifications,
so they arrive as a message from the app in the DM with the app and alert (a
message to your own DM posted as yourself arrives silently). The user token
(`user_token`, ends `a598`, scopes `identify,users:write,users.profile:write`)
sets the Slack status and finds the owner's user ID for the DM; it can't post
messages. Order in the Slack channel: webhook, else bot token, else user token.

## Mail

Postfix relays outbound mail via `<mail relay host>:465` (implicit TLS) as
`<relay sender address>`. CheckIn doesn't send mail; this matters for the
host's other cron jobs. Key files: `/etc/postfix/sasl_passwd` (relay
credentials), `/etc/postfix/sender_canonical` (rewrites outgoing sender to
`<relay sender address>`, sender only, never recipient; don't use
`smtp_generic_maps` for this, it also rewrites matching recipients and will
misdeliver mail). `/etc/postfix/recipient_canonical` maps local system users
(root/pi/admin/@omv.local) to `<owner's personal email>`; don't remove it.
