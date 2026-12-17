# CheckIn

CheckIn clocks in and out on ePortem for you: start of day, lunch break, back from lunch and end of day, at home or at the office, on the schedule you set.

It can tell you on Telegram and Slack each time it clocks, alert you when something goes wrong, and keep your Slack status in step with your day.

**Try it:** CheckIn is in final testing at <https://checkin.hortal.me>, and early-access places are limited. If you clock on ePortem and would like to be a beta tester, that page tells you how to get in touch.

ePortem is a SaaS solution used in Spain for HR-related tasks. CheckIn automates the functionality that enables people to track the time they spend at work every day, as required by Spanish law.

CheckIn is an independent project, not made, endorsed or supported by ePortem; "ePortem" is a trademark of its owner and is used here only to say which site CheckIn works with. The project was called ePortem until 2026-11-21: the service still reads its old `EPORTEM_*` settings and `eportem.db` database file (see [Running the service](#running-the-service-with-docker)).

## Features

- **A service for several people:** one container with a web UI, a JSON API and its own scheduler (no cron). Each person signs in, adds their ePortem account and sets their schedule.
- **Clocking over HTTP**, the same request the dashboard's buttons send, with a saved ePortem session. Since ePortem's login asks for a person (Cloudflare Turnstile), you log in yourself on your computer and the skill hands CheckIn the session, which lasts days. When it can't be told whether a request was recorded, nothing is retried, so nothing is clocked twice.
- **Schedules:** working-day templates (European 9–18, Spanish 9–18 with lunch 14:30–15:30, short Friday, summer hours, or your own week), home and office days (alternating weeks too), public holidays by region, periods with another template, and single-day changes: time off, a business trip, a location, other times, work on a public holiday.
- **A random offset** per person, so the times don't look robotic; the clock-in is only ever before the start time and the clock-out after the stop time.
- **Notifications** on Telegram and Slack, and the Slack status ("Working at home", "Away for lunch", "On a business trip"...).
- **Alerts and a day check:** a run that failed, may not have been recorded, or missed its window alerts on your channels, and an end-of-day check says if anything is missing and warns when your ePortem session is about to end.
- **History** by date range, with each run's log; **English, Spanish and Catalan**; a **skill for AI agents**; health checks, metrics, error reports and a heartbeat for whoever runs it.

## How clocking works

At midnight (in each person's time zone) the scheduler plans the day: which
actions, at what time, at home or at the office, with the random offset. A run
starts at its planned minute, never after its window (15 minutes either side of
the schedule's time) has closed: a run that can't start in time is skipped and
alerts. One run per person, day and action: a restart or a second scheduler can
never clock twice.

A run sends the action over HTTP, the same `reghorario.cshtml` call the
dashboard's buttons make, with the person's saved ePortem session (see
[Logging in to ePortem](#logging-in-to-eportem)). Then:

- **Recorded:** the server answered with a clock result. An answer that isn't
  one (an error page, an empty or unexpected body) is not trusted.
- **Checked on the dashboard:** if the request failed or the answer wasn't a
  clock result, the dashboard is read up to 3 times, 5 seconds apart. If it no
  longer offers the button, the action was recorded.
- **Not recorded, so the browser tries:** the dashboard still offers the
  button and the request can't have reached the server. The run falls back to
  clicking through the dashboard in Chromium.
- **Not recorded, nothing to try:** the dashboard has no button for the action,
  because ePortem is in a state where it doesn't apply (an earlier action didn't
  go through, or someone clocked by hand). Nothing is sent, the browser isn't
  tried (it would see the same dashboard), and the run alerts.
- **Unknown, never retried:** the request timed out or the connection dropped
  after it was sent, or the dashboard can't be read. The run is marked
  `unknown` and alerts: check Registro Jornada by hand.

In the browser, an action waits up to 30 seconds for its button, reopening the
page every minute for up to 10 minutes during an ePortem outage (logging in again
if the session was lost). A login is tried 3 times, and one run never submits the
login form more than 4 times. If the page doesn't offer the action (for example
`after_lunch` with no lunch break to resume, or `start_day` on a day already
started), nothing is clicked and the run fails with an explanation and the page's
address and title in its log. `lunch_break` only ever sends the "Comida" pause.
HTTP is on for every account by default (the ePortem account page can turn it
off, leaving the browser alone).
Details of the HTTP work: `docs/http-api-investigation.md`.

Each run's log (what was tried, the fallback, the notifications) is on the
History page, and through `GET /api/v1/runs/ID/log`.

### Logging in to ePortem

Since 17 December 2026 ePortem's login form is behind Cloudflare Turnstile, which
fails any automated browser, and even a browser a person drives if it was started
with a DevTools port. So CheckIn doesn't log in by itself any more: you log in on
your own computer and give CheckIn the session (decision D-032).

- **Logging in:** `checkin.py eportem-login` (the [skill](#ai-agents-the-checkin-skill),
  signed in to your CheckIn). It opens Chrome (or Chromium, Edge, Brave) with a new,
  empty profile on ePortem's login page. Log in with **"Mantener sesión iniciada"**
  ticked. Once the login cookie is in the profile, the window closes, the profile is
  reopened headless on a blank page just to read the site's cookies, the cookies go
  to CheckIn (`PUT /api/v1/eportem-session`), and the profile is deleted. CheckIn
  keeps the session only if it opens the dashboard; it never clocks.
- **How long it lasts:** with "Mantener sesión iniciada" the login cookie
  (`.ASPXAUTH`) lasted 8 days on 17 December 2026. Runs keep a renewed cookie if
  ePortem sends one.
- **Before it ends:** the end-of-day check alerts when the session ends within 3
  days (or has ended), so you can log in again before a run needs it.
- **If it has ended anyway:** a run whose session expired fails at once with an
  alert saying to log in again, without trying the browser. A login page without
  Turnstile (the fake ePortem, or if ePortem drops it) is still logged in to with
  Chromium as before.

## Notifications, alerts and the Slack status

Each person adds their channels on the Notifications page, and chooses for each
whether it gets clock notifications, failure alerts, or both (and for Slack, the
status). "Send a test" sends one message. Notifications and the status are sent
after the action is recorded, each on its own with a 15-second timeout, so a
failing one never fails the run or stops the others; the run's log says which
failed. Tokens and webhook addresses are removed from any error text.

- **Telegram:** a bot token and the chat ID to send to.
- **Slack:** a bot token (`xoxb-`, with the `chat:write` bot scope) sends from the
  app, so Slack alerts you; a user token (`xoxp-`) is needed for the status
  (`users.profile:write`) and to find your user ID, where the bot sends. Set a
  channel (a channel or user ID, not a name) to send somewhere else. A webhook URL,
  if set, is used for the messages instead of the tokens. To set up the bot: in the
  Slack app, OAuth & Permissions, add `chat:write` under Bot Token Scopes,
  reinstall the app and copy the Bot User OAuth Token. The error messages say which
  scope or setting is missing.

Alerts go to the channels marked for failure alerts:

- a run that failed, was not recorded, or may or may not have been recorded;
- a run whose window closed before it could start, or actions missed while the
  service was down;
- the day check, 40 minutes after a person's last action
  (`CHECKIN_VERIFY_AFTER_MINUTES`), when any of the day's actions is not recorded.

## Running the service with Docker

The multi-user service runs as one container: web UI, API, scheduler, health
checks and metrics on one port, data in one volume. It needs nothing else
(SQLite by default; Postgres through `CHECKIN_DATABASE_URL` for more than one
replica).

```bash
cp .env.example .env
docker compose build
# put the output in CHECKIN_SECRET_KEY in .env, and keep a copy somewhere safe
docker compose run --rm checkin python -m checkin config new-key
docker compose up -d
docker compose exec checkin python -m checkin create-admin YOUR_NAME
```

Then open `http://127.0.0.1:8080`, sign in, and work through the setup
checklist: ePortem account (verify it; it logs in and never clocks), working-day
template, home days, notifications.

- **HTTPS and a hostname:** put any reverse proxy in front (Caddy, Traefik,
  nginx, nginx-proxy-manager...) pointing at port 8080, set `CHECKIN_PUBLIC_URL`
  to its address (e.g. `https://checkin.example.com`) and `CHECKIN_TRUSTED_PROXIES`
  to the proxy's address. `CHECKIN_PUBLISH` controls where Compose publishes the
  port (default: `127.0.0.1:8080`, local only).
- **Monitoring:** `/healthz` (process up), `/readyz` (database and scheduler),
  `/metrics` (Prometheus, with `CHECKIN_METRICS_TOKEN`), error reports to Sentry or
  GlitchTip (`CHECKIN_SENTRY_DSN`), and a dead-man switch (`CHECKIN_HEARTBEAT_URL`,
  pinged every minute while the scheduler is healthy).
- **Backups:** `docker compose exec checkin python -m checkin backup` copies the
  database to `/data/backups/` (newest 7 kept). Back up that folder and your
  `CHECKIN_SECRET_KEY`; without the key the stored ePortem passwords can't be read.
  To restore, stop the service and put a backup back as `/data/checkin.db`. (Installs from before the rename keep
  using `/data/eportem.db` while no `checkin.db` exists; old `EPORTEM_*` settings
  still work and log a warning naming the new one.)
- **What is kept:** once a day the scheduler deletes what is past its retention:
  each run's full log after `CHECKIN_KEEP_RUN_LOGS_DAYS` (90; the run keeps its
  status and error), runs and end-of-day checks after `CHECKIN_KEEP_RUNS_DAYS`
  (3650: ten years, so history goes back to each person's first day), the audit log after `CHECKIN_KEEP_AUDIT_DAYS` (730), expired web sessions,
  and tokens 30 days after they were revoked or expired. A run stores at most
  64,000 characters of log (the start and the end; the middle is cut).
- **Limits:** history is read at most 31 days at a time, in the web UI and in
  `GET /api/v1/runs` (422 beyond that); request bodies over 1 MB get 413; each
  person can keep up to 1,000 day changes, 300 local holidays, 200 periods, 50 own
  templates, 10 notification channels and 50 live API tokens (409 past that); free
  texts have maximum lengths (422), and passwords at most 256 characters.
- **Upgrades:** `git pull && docker compose build && docker compose up -d`; the
  database is migrated on start.
- **Sizing:** the image is about 1.4 GB (it includes Chromium). Chromium only
  starts to log in, one at a time by default (`CHECKIN_BROWSER_CONCURRENCY`).
  `docker-compose.yml` gives it 512 MB of shared memory and 1 GB in total.
- **Trying it without a real ePortem account:** `docker compose --profile dev up -d`
  also starts the fake ePortem (account `DEMO` / `demo-password`); set
  `CHECKIN_TARGET_URL=http://fake-eportem:8081` in `.env` and restart.

## AI agents (the CheckIn skill)

People with an account can let an AI agent (Claude Code, or any agent that uses
skills) read and change their CheckIn, and clock in or out now, by asking in their
own words. The skill is in `skill/checkin/` (`SKILL.md` and `scripts/checkin.py`,
standard library only, Python 3.9+); decision D-028 has the reasons.

- **Getting it:** only from the app, never from the public website. The API tokens
  page has a "For AI agents" box with a text to paste into the agent. It holds a
  personal install link (`/skill/<link>/install.sh`, signed, valid 24 hours) that
  installs the skill into `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/checkin`, or
  another folder with `sh -s -- --dir DIR`, and a zip download. The skill updates
  itself from the app (`checkin.py update`, or a note at most once a day).
- **Signing in:** `checkin.py login` asks the app for a code (device flow) and
  prints a link; the person opens `/device`, checks the code, chooses read or
  read and write, and approves; `checkin.py login --wait` then gets the agent its
  own token (90 days, listed and revocable on the tokens page). No password is
  ever typed into the agent, and the token is kept in `~/.config/checkin/agent.json`
  (mode 600), never printed. `checkin.py logout` revokes it.
- **Using it:** `status` (today and the next run), `state` (what ePortem shows right
  now, read-only), `clock start_day|lunch_break|after_lunch|stop_day [--location
  home|office] --yes` (a real clock event, through the same runs as the schedule),
  `eportem-login [--browser PATH]` (log in to ePortem yourself and give CheckIn the
  session, see [Logging in to ePortem](#logging-in-to-eportem)), and
  `get|post|put|patch|delete PATH [JSON] [key=value...]` for the rest of `/api/v1`.
- **API added for it:** `POST /api/v1/device/code`, `POST /api/v1/device/token`,
  `GET /api/v1/status`, `GET /api/v1/eportem/state`, `PUT /api/v1/eportem-session`,
  `DELETE /api/v1/tokens/current`,
  `GET /api/v1/skill` and `/api/v1/skill/checkin.zip`.
- **In this repository:** link the skill into the checkout's own Claude Code skills
  to manage your account from here: `mkdir -p .claude/skills && ln -s
  ../../skill/checkin .claude/skills/checkin`, and put `{"app_url":
  "https://checkin.example.com"}` in `skill/checkin/defaults.json`. Both are gitignored.

## Service settings

The service is configured only through these settings; nothing
install-specific is in the code or the image. Set them as environment variables,
or in a TOML file named by `CHECKIN_CONFIG_FILE` (keys in lower case, without the
prefix). Secrets can also be read from a file with `CHECKIN_<NAME>_FILE`.
`.env.example` lists them all. `python -m checkin migrate` creates the database. `python -m checkin scheduler` runs the scheduler in the foreground (set `CHECKIN_DRY_RUN=true` to plan and log without sending anything). `python -m checkin serve` runs the web app, the JSON API (`/api/v1`, documented at `/api/docs`) and the scheduler together; create the first admin with `python -m checkin create-admin NAME` (or `CHECKIN_ADMIN_USERNAME`/`CHECKIN_ADMIN_PASSWORD`) and an API token with `python -m checkin create-token NAME --scopes read,write`. The web UI (English, Spanish and Catalan; see Languages below) shows this week and next, where one tap switches a day between home and office; the schedule (built-in templates such as European 9–18, Spanish 9–18 with lunch 14:30–15:30, short Friday, summer hours; or your own week), home days, public holidays by region and periods; a calendar for time off, business trips and one-off changes; notifications; history (any range of up to 31 days, with shortcuts for the last 7 or 30 days, this or last week and this or last month, and earlier/later links); your random offset; API tokens; and admin pages. Check the settings with `python -m checkin config check`,
and see what is in effect with `python -m checkin config show`. The table is
generated from `checkin/settings.py` by `python -m checkin config docs`.

<!-- settings-table:start -->
| Setting | Default | What it does |
|---|---|---|
| **Server** | | |
| `CHECKIN_PUBLIC_URL` |  | The address people use to reach this instance, e.g. https://checkin.example.com. Used in links and emails. Default: http://localhost:<port>. |
| `CHECKIN_HOST` | `0.0.0.0` | Address to listen on inside the container. |
| `CHECKIN_PORT` | `8080` | Port to listen on (web UI, API, admin, health, metrics). |
| `CHECKIN_TRUSTED_PROXIES` |  | Reverse proxies whose X-Forwarded-* headers are believed (comma-separated IPs or CIDRs). |
| `CHECKIN_SECURE_COOKIES` |  | Send cookies only over HTTPS. Default: on when the public URL is https. |
| `CHECKIN_ROOT_PATH` |  | Serve under a sub-path, e.g. /checkin, behind a proxy. |
| **Storage** | | |
| `CHECKIN_DATA_DIR` | `/data` | Where the database, backups and diagnostics live. |
| `CHECKIN_DATABASE_URL` |  | SQLAlchemy URL. Default: SQLite in the data dir. Postgres (postgresql+psycopg://...) is needed for more than one replica. |
| `CHECKIN_SECRET_KEY` |  | Required. Encrypts stored credentials and tokens (a Fernet key: `python -m checkin config new-key`). Losing it means everyone re-enters their credentials. Secret: also `_FILE`. |
| `CHECKIN_OLD_SECRET_KEYS` |  | Previous secret keys, still accepted for reading while rotating (comma-separated). Secret: also `_FILE`. |
| `CHECKIN_KEEP_RUN_LOGS_DAYS` | `90` | Days to keep each run's full log text. Older runs keep their status and error, without the log. |
| `CHECKIN_KEEP_RUNS_DAYS` | `3650` | Days to keep runs (history) and end-of-day checks. The default, 10 years, keeps everyone's history from their first day. |
| `CHECKIN_KEEP_AUDIT_DAYS` | `730` | Days to keep the audit log. |
| **Target site** | | |
| `CHECKIN_TARGET_URL` | `https://eportem.es` | The ePortem site to automate. Point it at the fake ePortem for trying things out. |
| `CHECKIN_BROWSER_USER_AGENT` |  | Override the browser's User-Agent. Default: a desktop Chrome matching the installed version. |
| `CHECKIN_CHROMIUM_PATH` |  | Chromium binary, if not on the PATH. |
| `CHECKIN_CHROMEDRIVER_PATH` |  | chromedriver binary, if not on the PATH. |
| `CHECKIN_BROWSER_CONCURRENCY` | `1` | Browser logins allowed at the same time. |
| `CHECKIN_HEADLESS` | `true` | Run the browser without a window. |
| `CHECKIN_BROWSER_SANDBOX` | `true` | Use Chromium's own sandbox. The Docker image turns it off (it can't start as a non-root user there; the container isolates it instead). |
| **Defaults for new users** | | |
| `CHECKIN_DEFAULT_TIMEZONE` | `Europe/Madrid` | Time zone for new users. |
| `CHECKIN_DEFAULT_LOCALE` | `es` | Language for new users: a code with a catalogue in checkin/locales (en, es, ca...). |
| `CHECKIN_DEFAULT_HOLIDAY_COUNTRY` | `ES` | Country for public holidays (ISO code); empty for none. |
| `CHECKIN_DEFAULT_HOLIDAY_REGION` |  | Region for public holidays, e.g. MD (Madrid), CT (Catalonia). |
| `CHECKIN_DEFAULT_TEMPLATE` | `european-9-18` | Working-day template for new users (a built-in key). |
| `CHECKIN_DEFAULT_JITTER_BEFORE_MINUTES` | `5` | Random offset for new users: start up to this many minutes before an action's time. The clock-in and clock-out never fall inside the working day: they go only before the start or after the stop, spread over before + after minutes. Each person changes their own in their profile. |
| `CHECKIN_DEFAULT_JITTER_AFTER_MINUTES` | `4` | Random offset for new users: start up to this many minutes after an action's time. |
| **Scheduling** | | |
| `CHECKIN_WINDOW_MINUTES` | `15` | An action may run this many minutes either side of its time, never later. Everyone's random offset must fit inside it. |
| `CHECKIN_VERIFY_AFTER_MINUTES` | `40` | The end-of-day check runs this long after a user's last action. |
| `CHECKIN_DRY_RUN` | `false` | Plan and log, but never send a clock action. |
| **Accounts** | | |
| `CHECKIN_REGISTRATION` | `closed` | Who can create an account: closed (admins only), invite, open. |
| `CHECKIN_REQUIRE_EMAIL_VERIFICATION` | `true` | New accounts must confirm their email. |
| `CHECKIN_ADMIN_USERNAME` |  | Creates this admin on first start, if no admin exists. |
| `CHECKIN_ADMIN_EMAIL` |  | Email of that first admin. |
| `CHECKIN_ADMIN_PASSWORD` |  | Password of that first admin. Secret: also `_FILE`. |
| **Email** | | |
| `CHECKIN_SMTP_HOST` |  | SMTP server for verification, password reset and alerts. Empty: no email. |
| `CHECKIN_SMTP_PORT` | `587` | SMTP port. |
| `CHECKIN_SMTP_SECURITY` | `starttls` | starttls, tls (implicit, usually port 465) or none. |
| `CHECKIN_SMTP_USERNAME` |  | SMTP login. |
| `CHECKIN_SMTP_PASSWORD` |  | SMTP password. Secret: also `_FILE`. |
| `CHECKIN_SMTP_FROM` |  | From address for the emails this instance sends. |
| **Observability** | | |
| `CHECKIN_LOG_LEVEL` | `INFO` | Log level. |
| `CHECKIN_LOG_FORMAT` | `json` | Log lines as JSON or plain text. |
| `CHECKIN_METRICS_TOKEN` |  | Bearer token required on /metrics. Empty: /metrics is off. Secret: also `_FILE`. |
| `CHECKIN_SENTRY_DSN` |  | Report errors to Sentry or GlitchTip. Empty: off. Secret: also `_FILE`. |
| `CHECKIN_SENTRY_ENVIRONMENT` | `production` | Environment name in error reports. |
| `CHECKIN_HEARTBEAT_URL` |  | POSTed to every minute while the scheduler is healthy (a GlitchTip heartbeat monitor, healthchecks.io...), so a dead instance gets noticed. |
| `CHECKIN_ADMIN_ALERT_CHANNEL` |  | Where admin alerts go, e.g. telegram:<chat id> or slack:<channel id>. |
<!-- settings-table:end -->

## Languages

The web UI speaks English, Spanish and Catalan. Each person picks theirs in their
profile (`CHECKIN_DEFAULT_LOCALE` for new users; before signing in, the browser's
language). The texts are one JSON catalogue per language in `checkin/locales/`
(D-029): keys are the English text, or a code such as `start_day` for the values the
service stores. To add a language, copy `en.json` to `<code>.json` (for example
`eu.json`), set `_language` to the language's own name and translate the values; it
then appears in the profile and is accepted everywhere. `make check` fails while any
catalogue misses a key or a `{placeholder}`, and while a page shows text that never
went through `t()`. The public website has the same three languages (see below).
Notifications, alerts, emails, API errors and the CLI are still English only.

## Public website

`website/` is a static site that presents CheckIn, in English, Spanish and Catalan: what it
does, how it works, terms of use, privacy and a legal notice. No public sign-up (early
access by email), no cookies, nothing loaded from other sites in the source. Copy
`website/site.env.example` to `website/site.env` (untracked: your name, contact email,
site address and host), then `python3 website/build.py` writes `website/dist/`, built
for Cloudflare Pages (extensionless links, a 404 page per language; `--example` builds
a preview with made-up values). Its pictures are drawings of
the product, never screenshots; `website/VISUALS.md` lists where each comes from
(the notes in the source are stripped from the built pages). The site presents the
skill for AI agents but never publishes it (D-028). To deploy to Cloudflare Pages
with a Pages-only token kept in the untracked `website/deploy.env`, isolated from any
other Cloudflare credentials on the machine: `website/deploy.sh` (`--check` only
checks the token). Details in `website/README.md`.

## Development

The clock engine is the `checkin.core` package. It reads no environment variables and no files: the site URL, the account's activity IDs, the credentials, where the session cookies are kept and how to start a browser are all arguments, and progress messages go through a `say` callable instead of `print`.

- `checkin/core/actions.py` - one clock action: HTTP first, browser click flow as the fallback, follow-ups that never fail a recorded action
- `checkin/core/clock_http.py` - the HTTP clock client; `clock_and_verify()` tells "nothing recorded" (safe to fall back) from "outcome unknown"
- `checkin/core/browser.py` - starts Chromium so it looks like a desktop browser, and fills in the login form
- `checkin/core/notify.py` - Telegram, Slack and the Slack status, with secrets scrubbed
- `checkin/core/calendar.py`, `templates.py`, `schedule.py` - how a day is resolved (templates, periods, home days, holidays, day changes), the built-in templates, and times and random offsets
- `checkin/core/target.py`, `activities.py`, `cookies.py` - the site URLs, the account's activity IDs, and the session stores (file or memory)

Around it, the service:

- `checkin/scheduler/` - plans each person's day and runs their actions on time (`planner.py`, `scheduler.py`), building each action from the database (`runner.py`)
- `checkin/service.py` - everything a person can do, shared by the web UI and the API, with input checks and the audit log
- `checkin/web/` - the FastAPI app (`app.py`), the JSON API (`api.py`), the web UI (`ui.py`, `templates/`) and sign-in sessions
- `checkin/db/` - the tables (`models.py`), migrations, encryption of stored secrets (`crypto.py`)
- `checkin/auth.py`, `device.py`, `skill.py` - passwords, API tokens and rate limits; agents signing in; serving the skill
- `checkin/retention.py`, `ops.py`, `cli.py`, `settings.py`, `i18n.py` - housekeeping, monitoring and backups, the command line, the settings, the languages

The cron scripts that came before the service (`run.sh`, `main.py`, `eportem_action.py`, `utility/`, `config/`) were removed on 2026-12-05 (D-031); the tag `archive/cron-scripts` keeps the last tree that had them.

### The fake ePortem and the contract check

There is only one real ePortem account to test with, and it is in live use, so
development and tests run against a fake: `fake_eportem/` serves the login form,
the clock dashboard and the clock endpoint for several accounts, each with its
own activity IDs and clock state, and can inject faults (server errors, a
maintenance page, dropped connections before or after recording, slow answers,
expired sessions, reCAPTCHA rejections). Its button attributes come from real
captures; its layout is what the Selenium flow clicks. Run it on its own with
`python -m fake_eportem --account ALICE:secret` (local use only).

`tests/fake/` runs the engine against it over HTTP; `tests/browser/` drives a real
headless Chromium through the login form and every click path (it skips itself
when no browser can start).

`python -m checkin check-contract --user NAME`, run where the service runs (for
Docker, `docker compose exec checkin python -m checkin check-contract --user NAME`),
checks that the real site still has the structure the engine relies on, with that
person's account, activity IDs and saved session from the database: the login
form's fields, the clock box on the page a login lands on, the dashboard layout and
its buttons. It is read-only and never requests the clock URL, but it reuses and
refreshes the saved session (logging in with the browser only if it has expired),
so don't run it just before a scheduled clock run. Outside the service, give the
credentials with `--env-file FILE` (`EPORTEM_USERNAME`, `EPORTEM_PASSWORD`) and the
IDs with `--activity-ids OFFICE,HOME,LUNCH`; `--save DIR` keeps the two pages (they
hold account data).

### Where the code lives

The public repository is <https://github.com/rhortal/eportem>, a mirror of the
maintainer's own Git server. Open issues and pull requests there.

### Checks

`make check` runs the linter (`ruff`), the test suite (`pytest`, with
coverage, and a floor of 85% for `checkin/`) and the portability test, from a `.venv` that `make venv` builds
with Python 3.13 and `requirements-dev.txt`. `make test-fast` skips the real-browser tests. The same checks, plus a build and smoke test of the
Docker image, are defined for Gitea Actions in `.gitea/workflows/check.yml` (they run once Actions are
enabled for the repository and a runner is registered).

The portability test (`tests/test_portability.py`) fails when a tracked file
has an email address outside the example domains, a private IP address, or a
URL whose host isn't on its allow-list. `docs/OPERATIONS.md`, `docs/HANDOFF.md`,
`TODO.md` and `docs/http-api-investigation.md` are skipped: they are the maintainer's notes
about their own host. To also catch names that are only personal to you (a
host name, a domain, your email), list them one per line in
`.portability-denylist` at the top of the repository. That file is
gitignored, so the names never get committed.

## Releases

Releases are annotated Git tags (`git tag -l -n9 'v*'` lists them with their notes; `git checkout v1.0.0` gets one back):

- `v2.0.0` (2026-11-24): the multi-user service (`checkin/`): its own scheduler, web UI and API, Docker. It replaced cron after its first clean live day. The cron scripts stayed as the rollback until 2026-12-05 (D-031; tag `archive/cron-scripts`).
- `v1.0.0` (2026-11-17): the cron scripts (`run.sh` → `main.py` → `eportem_action.py`), clocking over HTTP with the browser as the fallback, the last state before the refactor.

The version in `pyproject.toml` (also reported by the API and in error reports) matches the latest tag; change all three places together.

## Acknowledgements

- ChatGPT, Claude, Qwen, Gemma and Gemini
- XPath Helper Chrome extension
- The Selenium docs
- Lots and lots of patience

## About Me
I'm learning Python and exploring ways to automate daily tasks at work as a way to improve my Python skills.
