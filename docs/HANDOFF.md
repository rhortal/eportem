# Handoff

Where the work stands and how to pick it up, for the next session or another
machine. This file holds host-specific details (host names, paths, logins), so
the portability test skips it, like `docs/OPERATIONS.md` and `TODO.md`. Update it at the
end of each session. General guidance lives in `CLAUDE.md`, the live host in
`docs/OPERATIONS.md`, the plan in
`docs/refactor/PLAN.md`, the decisions in `docs/refactor/DECISIONS.md`.

## Start here (2026-12-17, afternoon, on the work Mac): misleading "log in again" after a missed lunch (D-033)

- Run 86 `lunch_break` (13:28): ReadTimeout at ePortem; the dashboard still offered
  "Comida", so `unknown` and **not recorded** (state read at 14:40: working). Run 87
  `after_lunch` (14:25): no resume button (still working), HTTP sent nothing, fell back
  to the browser, which met Turnstile: `HumanLoginNeeded`, although the saved session
  was valid. The owner's lunch break is missing from Registro Jornada for the day.
- Fix (D-033): no browser fallback when the cause is `ButtonNotFound`; the run ends
  `not_recorded` with an alert saying ePortem's state doesn't allow the action.
  `make check` passes. Live on `omv` since 16:46 CET (`0abcdca`, backup
  `/data/backups/checkin-20261217-154623.db`, no migration; readyz 200, stop_day still planned).
- ePortem record (by hand, the owner's times): added Trabajo 08:56–10:19 for 17/12.
  A Comida added over the open 10:19 stretch is refused as overlapping. Instead, at 16:51
  Pausar→Comida then Reanudar→Trabajo, then edited: Trabajo 10:19:28–13:28, Comida
  13:28–14:25, added Trabajo 14:25–16:51:22. 2 Nov–16 Dec are complete (8 Dec holiday).
- 18:06 stop_day recorded over HTTP (run 88) with the new code. Time off 2026-12-22 to
  2027-01-07 added (day change id 2). The ePortem session ends 2026-12-25, so run
  `eportem-login` before 09:00 on Friday 2027-01-08 unless runs turn out to renew it.

## Start here (2026-12-17, on the work Mac): ePortem's login moved to Turnstile; logging in by hand (D-032), live

- 08:56 CET `start_day` (run 85) failed: "Login rejected by reCAPTCHA". Cause: ePortem
  replaced reCAPTCHA with Cloudflare Turnstile on the login page that morning, and
  Turnstile fails the container's Chromium (headless, Xvfb, nodriver all tried) and any
  Chrome with a DevTools port. Findings in `docs/http-api-investigation.md`.
- Fix (`9e82ba3`, live 10:29 CET, backup before `/data/backups/checkin-20261217-092740.db`,
  no migration): `checkin.py eportem-login` (skill 1.1.0) on the laptop opens Chrome
  without a DevTools port, the owner logs in with "Mantener sesión iniciada", the cookies
  go to `PUT /api/v1/eportem-session`. Day check warns 3 days before `.ASPXAUTH` ends;
  Turnstile on the login page fails a run at once (`HumanLoginNeeded`) with an alert.
- Today: a session was first put in by hand (10:16), the owner was clocked in at 10:19
  (`checkin.py clock start_day --location office --yes`), then the real
  `eportem-login` ran end to end at 10:31 from the work Mac: session saved, ends
  **2026-12-25 11:31 CET**. Lunch, back and stop planned as usual.
- Next: watch whether runs renew `.ASPXAUTH` (its `expires` is now kept in the saved
  session; compare with 2026-12-25 after a few days of runs). If not, the day check will
  warn from 22 December; log in again with `eportem-login`.

## Start here (2026-12-05, later, on the personal laptop): cron removed (D-031), live

- PLAN.md phase 8 step 6, done three days before the planned 8 December at the owner's
  request (every run since the switch was recorded, no failed day checks). Repository
  (`e938e2f`): the cron scripts, `utility/`, `config/`, `command/`, the cron-only tests,
  `import-legacy`, `shadow-report` and the cron-format code in `checkin/core/schedule.py`
  are gone; the tag `archive/cron-scripts` (pushed) keeps the last tree with them. The
  browser-flow, notification and contract tests that leaned on cron files were ported to
  `checkin` (`tests/core/`, `tests/fake/test_contract.py`); `check-contract --user` is
  the contract check now. README rewritten from the top in service terms; CLAUDE.md,
  D-031, PLAN.md, TODO.md updated. `make check` passes.
- Host: CheckIn now runs from the standalone clone `/home/pi/Apps/checkin` (same Compose
  project and volume; `.env` moved, `chmod 600`). Backup before the swap
  `/data/backups/checkin-20261205-085552.db`; the new container took the scheduler lock at
  09:58 CET, readyz 200. The crontab's ePortem lines are removed (backup
  `/home/pi/crontab.bak-20261205-cron-cleanup`). `/home/pi/Apps/eportem` and
  `/home/pi/Apps/eportem-refactor` are deleted, with the plaintext `config/.env` and the
  cookies; the cron `logs/` are in `/home/pi/Backups/eportem-cron-logs-20261205.tar.gz`.
  `docs/OPERATIONS.md` rewritten for this set-up (deploy is now `git pull --ff-only`).
- No cron rollback exists any more: rolling back is an older commit plus a database
  backup (OPERATIONS, "Backups and rollback").
- Website deployed with the privacy page (en, es, ca: retention periods, security
  record), Pages deployment `e21ea12a`, checked live. From the personal laptop, which
  has no `website/deploy.env`: built with `website/build.py` and deployed with
  `wrangler pages deploy` on its OAuth login (the personal account), with
  `CLOUDFLARE_HORTALME_DNS_TOKEN` unset for the command.
- Removed from `omv`: `chromium`, `chromium-common`, `chromium-driver`,
  `python3-selenium` and their unused dependencies; nothing else on the host used them
  (Gotenberg has its own). CheckIn healthy after, its container's Chromium starts.

## Earlier (2026-12-05, on the personal laptop): bounds on everything that grows (D-030), live

- History by date range (at most 31 days, shortcuts, earlier/later), the same cap on
  `GET /api/v1/runs`, daily retention (`checkin/retention.py`, three new
  `CHECKIN_KEEP_*` settings), clipped run logs, 1 MB request bodies, per-person row
  caps, text and password lengths, and a bounded rate limiter. Tests in
  `tests/service/test_limits.py`; `make check` passes. README, D-030 and SKILL.md
  updated. No migration.
- Also fixed: holiday names and time-off notes on the home and calendar pages are
  marked `translate="no"`. Without it the untranslated-text test failed in any week
  with a public holiday showing (it failed on `main` this week, 8 December).
- Live on `omv` since 2026-12-05 09:31 CET (`cd34178`; a Saturday, no runs planned).
  Backup before: `/data/backups/checkin-20261205-083003.db`. readyz 200, the new
  container took the scheduler lock, and the first retention deleted only 1 expired
  web session and 1 device grant: the service's runs start on 2026-11-17, so no run
  log was old enough. No migration, so rolling back is checking out `2c9b3f3` and
  rebuilding.
- The website's privacy page (en, es, ca) now states the retention periods and the
  security record (sign-ins, changes, session addresses; legitimate interest), dated
  5 December 2026; deployed later the same day (above).
- The README's top Features list, stale then, was rewritten with the cron clean-up.

## Earlier (2026-11-29, on the work Mac): old volumes deleted

- Deleted on `omv`: the volumes `eportem_eportem-data`, `eportem_glitchtip-db`,
  `eportem_glitchtip-uploads` (no container used them) and
  `/srv/mergerfs/datauu/Dockerdata/paperless/db.MOVED-TO-SSD-20261121`; its `backupu`
  copy goes with the next mirror run (`--delete`). Paperless and CheckIn healthy after.
- Live runs 2026-11-25 to 2026-11-27 all `recorded`, no errors. The container's start
  at 03:31 UTC on 2026-11-29 is the Sunday 04:30 host reboot, not a crash.
- README now opens with a "Try it" line pointing would-be beta testers to
  `https://checkin.hortal.me` (`72d9ccb`, visible on GitHub). The portability test allows
  that host by name, and the local denylist's `hortal.me` no longer matches inside an
  allowed URL host (only there).
- Next: the cron clean-up (PLAN.md phase 8, step 6) about 2026-12-08, if the coming
  week is clean too. Its README rewrite should also refresh the top of the README: the
  Features list still describes the cron scripts ("triggered by cron", `EPORTEM_HTTP`).

## Earlier (2026-11-25, afternoon, on the work Mac): three languages (D-029)

- The web UI and the website speak English, Spanish and Catalan. UI texts moved from
  `checkin/web/i18n.py` to JSON catalogues in `checkin/locales/` (`checkin/i18n.py`);
  run actions and statuses now show as words ("Start of day", "Inicio de jornada",
  "Inici de jornada") instead of `start_day`; the remaining hard-coded English is
  translated; tests fail on a missing key or untranslated page text (README
  "Languages"). Website: `/ca/` pages and partials, a generated language switcher
  and `hreflang` links (`LANGUAGES` in `website/build.py`). No migration.
- Live: website deployed 12:58 (Pages deployment `9cbf232d`, `/ca/` and the switcher
  checked); app `bb18122` on `omv` since 13:46 (backup
  `/data/backups/checkin-20261125-134618.db`, readyz 200, the day's remaining runs
  still planned). No migration, so rolling back is checking out `a0db5e7` and
  rebuilding.
- Next for languages (TODO): notifications, alerts, emails, API errors in each
  person's language; Basque and Galician.

## Earlier (2026-11-25, late morning, on the work Mac): agent skill live; website deployed

- CheckIn from AI agents (D-028; README "AI agents"; PLAN "After the cutover") is in
  `main` (`a0db5e7`) and live on `omv` since 10:46: device-flow sign-in (`/device`),
  `GET /api/v1/status` (runs now carry `at`, the real local time), `GET
  /api/v1/eportem/state`, `DELETE /api/v1/tokens/current`, the skill in
  `skill/checkin/` (1.0.1), served only to account holders from the API tokens page
  (signed 24-hour install link) and updated through `/api/v1/skill`. Migration 0003
  applied. Backups before each restart: `/data/backups/checkin-20261125-093854.db`
  (before 0003) and `checkin-20261125-094654.db`. Rolling back to 2.0.0 needs the
  first one restored: 2.0.0 doesn't know revision 0003.
- The owner signed in an agent from the work Mac's checkout: token "Agent: Claude
  Code on personal laptop (eportem repo)" (the name is wrong: it was the work Mac),
  read and write, until 2027-02-23, in `~/.config/checkin/agent.json`.
  `.claude/skills/checkin` is a symlink to `skill/checkin` and
  `skill/checkin/defaults.json` names `https://checkin-app.hortal.me` (both
  gitignored; recreate them on the personal laptop to use the skill there).
  `checkin.py state` read the real dashboard correctly (working, after the 08:58
  clock-in), so the state rule holds on the real site.
- **Website deployed**, twice on 2026-11-25: from the personal laptop (deployment
  `cca864e1`, built from `c316485`), then from the work Mac (`4dcc6cbf`, about 11:10)
  once the build stripped HTML comments (the pictures' notes named repository files).
  Live: the home section "Or just ask your AI agent", `/agents`, `/es/agents`;
  `/skill/*` answers 404 on the site.
- **Deploying the website** from either laptop: `website/deploy.sh` (`--check` first
  if in doubt). It uses only the personal Pages-only token in `website/deploy.env`
  (untracked, `chmod 600`; on the work Mac since 2026-11-25, recreate it from
  `deploy.env.example` elsewhere) and runs wrangler isolated from the work Mac's
  `CLOUDFLARE_*` tokens and its employer `wrangler login`. `website/site.env` now
  exists on the work Mac too.
- The skill isn't set up on the personal laptop yet (symlink, `defaults.json`,
  sign-in: see above). The agent token's name says "personal laptop" but it is the
  work Mac (TODO.md).
- Commit `2dffe03` (personal laptop) carries a `Co-Authored-By` trailer against the
  no-attribution rule; removing it needs a force-push of `main`, the owner's call.
- Later, if asked: ePortem's other pauses and switching home/office while working.

## Start here (2026-11-25, morning, on the personal laptop)

- **The app is now `https://checkin-app.hortal.me`**; `https://checkin.hortal.me` is the
  public website on Cloudflare Pages (see "Public website" below). On `omv`: DNS record and proxy
  host 74 (cert 94) for the app, `CHECKIN_PUBLIC_URL` changed (backup
  `.env.bak-20261125-hostname`), container recreated at 09:18 after the clock-in (08:58,
  HTTP); today's runs intact; proxy host 73 and its cert deleted. Montastic watches the
  new `/healthz`; the owner signed in on the new name.
- The website's contact address `checkin@hortal.me` is a Mailu alias to the local mailbox
  `roberto@hortal.com` (Gmail fetches that over POP). Not straight to Gmail: forwards out of
  Mailu are refused by the SMTP2GO relay (homelab repo, `hosts/omv/services/mailu.md`).
- The `website` branch was merged into `main` on 2026-11-25 and deleted; the site's source
  is `website/` on `main`.
- Next is unchanged: volumes about 2026-11-28, cron clean-up about 2026-12-08.

## Public website (live since 2026-11-25)

- `https://checkin.hortal.me` is the site in `website/` (D-027; `website/README.md`), on
  **Cloudflare Pages**: project `checkin` on the owner's personal Cloudflare account
  (`checkin.pages.dev` was taken, so its address is `checkin-api.pages.dev`; the `checkin`
  CNAME, proxied, points there). Pages can't pull from Gitea; deploys are direct uploads:
  `python3 website/build.py && wrangler pages deploy website/dist --project-name checkin --branch main`.
  Check `wrangler whoami` first: the personal account, never the work Mac's (its wrangler and
  `CLOUDFLARE_*` tokens belong to the employer).
- `website/site.env` (untracked, on the personal laptop): `SITE_URL=https://checkin.hortal.me`,
  the owner's name, `CONTACT_EMAIL=checkin@hortal.me`, `HOSTING_PROVIDER=Cloudflare`.
- Content as of 2026-11-25: "in final testing, early-access places are limited" (home status
  line, FAQ, legal notice, terms, privacy); a FAQ inviting people on other time-recording
  systems to write; no claim about pictures of ePortem in the footer (the one generic
  illustration is named in the legal notice). The legal pages are a first draft to review
  before the service takes users.
- Analytics: Cloudflare Web Analytics from the `hortal.me` zone's automatic install (one beacon
  per page, checked in headless Chrome); the Pages project's own toggle is off on purpose, so
  visits count once, in the zone's site. If the zone's install is ever turned off, turn the
  Pages toggle on and redeploy. The app's CSP blocks the injected script, so signed-in pages
  aren't counted.
- 404 pages per language and root-absolute, extensionless links (`/privacy`, `/es/`), the way
  Pages serves them; preview with `npx wrangler pages dev website/dist`.
- Hosting history: agreed 2026-11-24 on the work Mac (site on Pages at the address people
  already have, app on its own name one level below the zone, since Cloudflare's free
  certificate covers only one level); done 2026-11-25 from the personal laptop (see "Start
  here"). Rollback: set the `checkin` CNAME back to `hortal.me` (proxied), recreate a proxy host
  for it, restore `.env.bak-20261125-hostname` on `omv`.

## Start here (end of the 2026-11-24 session on the work Mac, about 18:50)

The hand-over on the work Mac is done. (The public website then lived on the branch
`website`, merged into `main` on 2026-11-25.) State:

- **CheckIn clocks for real on `omv` since 09:30 on 2026-11-24**; cron no longer
  clocks. The first full day was clean, all at home: start 09:02 (cron, before the
  switch), lunch 13:32 and back 14:28, stop 18:03:41 (CheckIn, over HTTP, no errors),
  CheckIn's day check ok at 18:40.
- **D-026 is live:** the clock-in only ever before the template's start, the
  clock-out only ever after its stop (08:51-08:59:30 and 18:00:30-18:09 with the
  defaults; checked for 2026-11-25). Templates still say 9:00 and 18:00.
- **`main` is now the service** (fast-forwarded to `refactor/multiuser-service` at
  `96c4d25`, 18:45, pushed to Gitea). `omv`'s worktree
  `/home/pi/Apps/eportem-refactor` is detached at `origin/main` (it can't check out
  `main` itself: the cron checkout `/home/pi/Apps/eportem` has it). The commits since
  `4c76e63` were docs only, so the rebuild kept the same container; `/readyz` 200.
  The cron checkout was not pulled (it stays at `54477fa`, the rollback).
- **Branches:** `main` is the service; work goes on `main` or a branch from it.
  `refactor/multiuser-service` was deleted (local and Gitea) on 2026-11-24 once
  merged: every commit of it is in `main`. `website` (the public website) was merged
  on 2026-11-25 and deleted.
- **Releases (tags):** `v1.0.0` = `54477fa`, the cron scripts before the refactor;
  `v2.0.0` = the service as merged, after the first clean day (version 2.0.0 in
  `pyproject.toml`, the API and error reports). Deployed on `omv` at 19:15 the same
  evening (worktree at `ed9bdc6`, `/readyz` 200, the API reports 2.0.0; today's
  runs and day check intact after the restart).
- **To update `omv` from now on:** in the worktree, `git fetch -q origin && git
  checkout -q --detach origin/main && docker compose -p checkin up -d --build`.
  Never restart between 17:45 and 18:15, or near any clock time, on a working day.
- **Next:** steps 3 and 4 of "After the switch" (volumes about 2026-11-28; the cron
  clean-up about 2026-12-08, after two clean weeks).

## Switched to CheckIn (2026-11-24, 09:20-09:30)

CheckIn on `omv` now clocks for real; cron no longer does (PLAN.md phase 8, step 3).
- Rehearsal first: a throwaway Compose project with the dry run off against the
  fake (own database, port 8197, no channels). Verify logged in by browser, then
  `start_day` over HTTP, then after expiring the fake's session `lunch_break` logged
  in again and clocked; the fake saw exactly one event each. Removed with `down -v`.
- Crontab: backup `/home/pi/crontab.bak-20261124-switch`. The six clocking lines and
  the 18:40 `--verify-day` line are commented out with the prefix
  `#SWITCHED-TO-CHECKIN-20261124`; the home one-shot lines for today were removed
  (they had already run at 00:05).
- Worktree moved to `05f8848` (docs only since `625d8b0`, same image). `import-legacy`
  run again from the cron checkout: fresh session cookies (cron's 09:02 login) and
  today's `start_day` stored as recorded (`legacy-http`), so it isn't repeated.
- `.env`: `CHECKIN_DRY_RUN=false`, `CHECKIN_TARGET_URL` removed (default
  `https://eportem.es`); backup `.env.bak-20261124-switch`. Recreated with
  `docker compose -p checkin up -d` (no `--profile dev` from now on); the fake
  container removed. Ready at once; `config show` confirms both settings.
- Today as planned by the service, all home: lunch_break 13:31, after_lunch 14:27,
  stop_day 17:55 (local), then its own day check 40 minutes after the last action.
  Telegram and Slack channels are on (imported from `config/.env`).
- To update from now on (superseded: see "Start here", now `origin/main`): `git fetch -q origin && git checkout -q --detach
  origin/refactor/multiuser-service && docker compose -p checkin up -d --build`
  (no `--profile dev`).
- **Rollback** (step 5): `docker compose -p checkin stop` in the worktree, then
  `crontab /home/pi/crontab.bak-20261124-switch` (its one-shot line is date-guarded,
  harmless). The cron checkout and `config/.env` are unchanged. Note the service
  holds the newer session cookies only if it had to log in; cron logs in by itself
  when its own cookies expire.
- Next: watch the first full day (step 4): each run on the runs page or `/runs`,
  the day check, Telegram/Slack messages. Then two clean weeks before step 6
  (delete `legacy/` and the cron docs). The shadow-report command no longer applies.

## After the switch: agreed with the owner (2026-11-24)

- 15:13: D-026 deployed (`4c76e63`): the clock-in only before the start time, the
  clock-out only after the stop time. On start-up the service moved today's
  stop_day from 17:55 to 18:03 (the new scheduler takes the lock about 2 minutes
  after a restart, so re-planning shows up then, not at once). Lunch 13:32 and back
  14:28 were clocked over HTTP before that.

1. Done 2026-11-24: the 13:31 run and the whole day checked; clean.
2. Done 2026-11-24 18:45 (see "Start here"). If the day is clean: fast-forward `main` to `refactor/multiuser-service` (no
   conflicts: `main` has nothing the branch lacks), push, and point the worktree on
   `omv` at `main` instead of the branch. The branch keeps `run.sh` and the cron
   path at the root, so the cron checkout (the rollback) still works after a pull.
3. Done 2026-11-29: deleted the volumes `eportem_eportem-data`,
   `eportem_glitchtip-db`, `eportem_glitchtip-uploads`, and on the homelab side
   `Dockerdata/paperless/db.MOVED-TO-SSD-20261121`.
4. About 2026-12-08, after two clean weeks (PLAN.md phase 8, step 6): delete the
   cron scripts and their docs, rewrite the operations sections of README and
   `docs/OPERATIONS.md`; on `omv` remove the cron checkout, the commented crontab
   lines and their backup, the `.env` and crontab `.bak` files, and consider a
   tidier home for the service than `/home/pi/Apps/eportem-refactor`.

## Home on Tuesday 2026-11-24 (set 2026-11-23; done)

- The owner works from home on 2026-11-24 (a normal office day), and plans the
  switch that morning before 9:00. Both systems know:
  - Service: a day change (`kind: location`, home, 2026-11-24, id 1) added through
    the API with a one-off token (revoked); `resolve()` gives home, "changed for
    this day". Runs for the day are planned at midnight.
  - Cron: `location_override.txt` only works for the current day, so `pi`'s crontab
    has a date-guarded line at 00:05 on 2026-11-24 running
    `override_location.py home` (marker `#eportem-home-oneshot-20261124`, log
    `logs/home-oneshot-20261124.log`; crontab backup
    `/home/pi/crontab.bak-20261123-home-oneshot`). Remove those two lines after the day
    (or at the switch, when the clocking lines are commented out).

## Shadow verdict (2026-11-23)

- `shadow-report --days 6` exits 0 at 18:08: 2026-11-19, 2026-11-20 and 2026-11-23
  all match cron on every action, location and minute (today: 08:56/08:55,
  13:33/13:28, 14:30/14:33, 17:59/17:59, office). `omv` rebooted early on
  2026-11-22 (weekly) and the service came back by itself. Ready for the switch
  (PLAN.md phase 8, steps 3-5), at a quiet time chosen by the owner.
- Same day, homelab: the cloud-drives backup (watched by the new heartbeats) had
  been failing, probably since 2026-09-24: nginx-proxy-manager's probe rule
  403'd `.git` folders over Nextcloud WebDAV, and Google Drive had dangling
  shortcuts. Both fixed; a manual run copied everything with 0 errors.

## Where things stand (2026-11-21, end of session)

- Shadow on `omv` healthy as Compose project `checkin` (dry run, fake target):
  2026-11-19 and 2026-11-20 match cron; `https://checkin.hortal.me` shows CheckIn.
- Pre-switch checklist in PLAN.md phase 8 is complete except the shadow report:
  public hostname, Telegram alerts from GlitchTip, Montastic on `/healthz`, and
  the owner signed in. GlitchTip is now the host's own stack (homelab repo,
  `hosts/omv/services/glitchtip.md`), on a shared Postgres.
- Next, in order: (1) Monday 2026-11-23 evening, the shadow report (command in
  "Shadow on `omv`" below; now `-p checkin`); if it matches, (2) the switch
  (PLAN.md phase 8, steps 3-5) at a quiet time. Before switching, consider a
  rehearsal with the dry run off against the fake (a separate throwaway stack),
  since the shadow never exercises the send.
- Open questions for the owner: the region for public holidays; CI (a Gitea
  Actions runner already exists on `debian`, see below); the multilingual item
  in `TODO.md`.
- Clean-ups due about 2026-11-28, with the owner's OK: the volumes
  `eportem_eportem-data`, `eportem_glitchtip-db`, `eportem_glitchtip-uploads`;
  on the homelab side `Dockerdata/paperless/db.MOVED-TO-SSD-20261121`.

## Renamed to CheckIn (2026-11-21)

- The project is CheckIn (D-025); "ePortem" stays only where it names the site.
  The shadow was moved over the same day: old project stopped
  (`docker compose -p eportem --profile dev down`), worktree on the rename commit,
  `.env` lines `EPORTEM_*` renamed to `CHECKIN_*` (backup
  `.env.bak-20261121-rename`, also `docker-compose.override.yml.bak-20261121-rename`),
  new project `checkin` created, the old volume's data copied into
  `checkin_checkin-data` with `eportem.db*` renamed to `checkin.db*`, then started.
  Checked: healthy, dry run, `checkin.db`, the public site shows CheckIn,
  `shadow-report` OK for every day, heartbeat pings arriving, no old-name warnings.
- nginx-proxy-manager's host 73 now forwards to `checkin-checkin-1` (changed in its
  SQLite database and in `73.conf`, then `nginx -t` and a reload; backups
  `database.sqlite.bak-20261121-checkin` in its data folder and
  `/home/pi/npm-proxy_host-73.conf.bak-20261121`).
- GlitchTip display names renamed (organisation "CheckIn", project "checkin",
  monitor "checkin scheduler"); slugs unchanged, so the DSN and heartbeat URL are
  the same.
- Rollback copies to delete after about a week: the volume `eportem_eportem-data`
  (with `eportem_glitchtip-db`, `eportem_glitchtip-uploads`).
- Not renamed: the Gitea/GitHub repository, the worktree path
  `/home/pi/Apps/eportem-refactor`, the live cron checkout `/home/pi/Apps/eportem`
  and `main`.

## Shadow check (2026-11-21)

- `shadow-report --days 4` exits 0: 2026-11-19 and 2026-11-20 match cron on
  every action, location and minute (the 18th is imported history). One more
  working day (Monday 2026-11-23) makes the 3 the plan asks for.
- `omv` rebooted at 08:02 on 2026-11-19 (unplanned). The service came back
  (`unless-stopped`) and planned and ran the day. The fake had no restart
  policy and has been down since (exit 255); a dry run never contacts the
  target, so it didn't matter. `docker-compose.yml` now restarts it too; it
  comes back on the next update of the shadow.
- Watchtower restarts GlitchTip and its Postgres (now the shared `postgres`) around 04:00 when their pinned
  major tags get a new image (Postgres 18.7 on 2026-11-21). That gives a few
  failed heartbeat pings and error-report retries in the service log at that
  time (seen 2026-11-19 04:05). Harmless; the service's own image has
  Watchtower disabled.
- The out-of-memory kill in the host's kernel log on 2026-11-20 11:13 was
  `immich_machine_learning`, not ePortem.
- The service logs JSON to `docker logs checkin-checkin-1`;
  `docker logs --since` returned nothing for it on 2026-11-21, so read the
  whole log and filter.

## Public hostname: done (found 2026-11-21)

- `checkin.hortal.me` already had a proxied CNAME to `hortal.me` in Cloudflare
  and an nginx-proxy-manager host (`proxymanager`, `proxy_host/73.conf`) to
  `http://checkin-checkin-1:8080` (was `eportem-eportem-1` until the rename) with a Let's Encrypt certificate and Force
  SSL, added after 2026-11-18. Nothing was written to DNS or the proxy.
- Checked from outside: `/healthz` 200 (GET and HEAD), `/readyz` ready, `/login`
  200, `/` and `/admin` redirect to the sign-in, `/metrics` and `/api/v1/me`
  401. No proxy host points at GlitchTip. `/readyz` answers 503 for about two
  minutes after the container is recreated, until the new scheduler takes the
  lock; an uptime monitor should use `/healthz`.
- `ddclient`'s Cloudflare token (`/home/pi/dockers/ddclient/config/ddclient.conf`,
  the `zone=hortal.me` block) works: active, and it sees only the `hortal.me`
  zone. Its value is in single quotes in the file; strip them before use, and
  never print it. Only read with it so far.
- Signed in at `https://checkin.hortal.me` as `roberto` (2026-11-21).
- Outside uptime monitor: Montastic (the owner's existing account; alerts by email
  from `no-reply@email.montastic.com` to the owner's Gmail) watches
  `https://checkin.hortal.me/healthz`, added 2026-11-21. It already watches
  hortal.com, hortal.me, Home Assistant and Jellyfin.
- GlitchTip alerts go to Telegram (2026-11-21): project alert "Telegram" (any issue
  with 1 event in 10 minutes, plus uptime monitors) with a generic-webhook recipient
  `https://api.telegram.org/bot<token>/sendMessage?chat_id=414665210`: the bot and
  chat Home Assistant and the cron set-up use (`rhmhome_bot`, from `config/.env`).
  The token is in GlitchTip's database. Telegram takes the webhook's `text` and
  ignores its `attachments`, so a message only says "GlitchTip Alert" or "GlitchTip
  Uptime Alert": open GlitchTip for the detail. Checked end to end with a test error
  (issue 2 in GlitchTip, still open; resolve it in the UI).
- Fixed the same day: the heartbeat monitor had been created on 2026-11-18 with
  `monitor_type="heartbeat"`; GlitchTip's value is `"Heartbeat"`. Pings were recorded,
  but every scheduled check treated it as a URL monitor with no URL and marked it
  down, so it flapped every minute from 2026-11-18 (unnoticed, no alert existed;
  four Telegram messages went out before it was found). Set to `"Heartbeat"`; steady
  up since 09:43 UTC. Create monitors in GlitchTip's UI, not by hand in the shell.

## Where things stood (2026-11-18, night)

- Phases 0-7 done on the branch: the engine (`checkin/core`), the fake, the
  calendar and templates, settings, the database, the scheduler, auth and API,
  the web UI (English/Spanish) and Docker with GlitchTip. `make check` passes
  (about 555 tests, coverage floor 85% on `checkin/`). Last commit on the
  branch: now in `main` (the branch was deleted after the 2026-11-24 merge).
- Phase 8 started: the read-only contract check against the real site passed
  from `omv` (18:50), and the shadow runs on `omv` in dry run next to cron
  (below). Nothing on `omv`'s live checkout or crontab was changed.
- Next, in order: (1) compare the shadow with cron each evening from
  2026-11-19; (2) make `checkin.hortal.me` public (done, see above);
  (3) done: GlitchTip alerts go to Telegram, Montastic watches `/healthz`;
  (4) after about 3 matching working days, the switch (PLAN.md phase 8).
- Open questions for the owner: the region for public holidays (only Spain's
  national ones now); where GlitchTip alerts should go (it has no email);
  whether to use `ddclient`'s Cloudflare token (below); where CI should run
  (D-024: the workflow sits in `.gitea/workflows/` and runs nowhere yet; either
  give the Gitea→GitHub mirror token the `workflow` scope and move it back, or
  enable Gitea Actions with a runner on `omv`). Found 2026-11-21: a runner
  already exists, container `gitea-runner` (`gitea/act_runner:0.6`) on `debian` next to
  Gitea; check whether it's registered and Actions are on, then `.gitea/workflows/check.yml`
  could run there).

## Continuing on another machine

- Clone from Gitea (HTTPS works from outside the LAN):
  `git clone https://gitea.tiorob-home.mywire.org/roberto/eportem.git && cd eportem`
  (`main` holds the service and the public website, `website/`). Commit
  and push to Gitea only.
- `make venv` needs `python3.13` (`brew install python@3.13`, or
  `make venv PYTHON=/path/to/python3.13`), then `make check`. `make test-fast`
  skips the real-browser tests (those need Chrome; Selenium fetches the driver).
- Recreate the untracked `.portability-denylist` at the repository root (it
  makes the portability test catch personal names locally), one per line:
  `omv`, `omve`, `tiorob-home`, `mywire.org`, `wallstreetenglish.com`,
  `hortal.me`.
- Docker Desktop is only needed to build and try the image locally.
- `omv` is `ssh omv` on the home LAN and `ssh omve` from outside (port 61022);
  the new machine needs those SSH aliases and its key authorised for `pi`.
- Personal values never go in tracked files except this file,
  `docs/OPERATIONS.md`, `TODO.md` and `docs/http-api-investigation.md` (all
  skipped by the portability test).

## Shadow on `omv` (since 2026-11-18 evening)

- Worktree `/home/pi/Apps/eportem-refactor` (then detached at
  `origin/refactor/multiuser-service`; since 2026-11-24 at `origin/main`, see
  "Start here"). To update, as it was then:
  `cd /home/pi/Apps/eportem-refactor && git fetch -q origin && git checkout -q
  --detach origin/refactor/multiuser-service && docker compose -p checkin
  --profile dev up -d --build`. **Not** `--profile errors` any more: GlitchTip
  moved out of this project on 2026-11-21 (below), and that profile would start
  a second, empty GlitchTip here.
- Untracked there: `.env` (`chmod 600`; secrets generated on `omv`;
  `CHECKIN_DRY_RUN=true`; `CHECKIN_TARGET_URL=http://fake-eportem:8081`;
  `CHECKIN_PUBLIC_URL=https://checkin.hortal.me`; `CHECKIN_PUBLISH=127.0.0.1:8095`;
  `CHECKIN_TRUSTED_PROXIES=192.168.32.0/20` (nginx-proxy-manager's network);
  metrics token; GlitchTip DSN and heartbeat URL on `glitchtip:8000`) and
  `docker-compose.override.yml` (joins `ngingx-proxy-manager_default` and the
  `glitchtip` network; previous version `.bak-20261121`).
- Containers: `checkin-checkin-1` (`127.0.0.1:8095`) and
  `checkin-fake-eportem-1`, about 115 MB together. Compose project `checkin`,
  data volume `checkin_checkin-data` (database `checkin.db`).
- GlitchTip is its own stack since 2026-11-21: `/home/pi/dockers/glitchtip`,
  container `glitchtip` (`127.0.0.1:8098`, network `glitchtip`), on the shared
  Postgres (`/home/pi/dockers/postgres`, database `glitchtip`), for every
  service on `omv`. Its data (organisation, project, DSN key, heartbeat monitor,
  the Telegram alert, issues) moved with it, so `.env` didn't change. The old
  volumes `eportem_glitchtip-db` and `eportem_glitchtip-uploads` are kept for
  rollback; delete them after about a week. Details in the homelab repo,
  `hosts/omv/services/glitchtip.md`.
- Logins: the service user `roberto` (admin), password in
  `/home/pi/.eportem-admin-password`; GlitchTip `admin@hortal.me`, password in
  `/home/pi/.glitchtip-admin-password` (both `chmod 600`, 24 random characters).
  GlitchTip has the organisation "CheckIn" (slug `eportem`, which is in the
  heartbeat URL), project "checkin" (slug `eportem`, id 1; DSN in `.env`) and a
  heartbeat monitor "checkin scheduler". To open the UIs from a laptop:
  `ssh -L 8095:127.0.0.1:8095 -L 8098:127.0.0.1:8098 omv` (or `omve`).
- Daily comparison with cron (run in the worktree; exit 0 = every day matches):
  `cat /home/pi/Apps/eportem/logs/actions.log | docker compose -p checkin exec -T
  checkin python -m checkin shadow-report --user roberto --actions-log /dev/stdin
  --days 3`
- To re-import the cron set-up (the container's user can't read `pi`'s
  `chmod 600` files, so stream copies in and delete them after):
  ```
  cd /home/pi/Apps/eportem
  FILES="config/.env config/config.json config/.session_cookies.json $(ls logs/actions.log*)"
  for f in holiday_override.txt location_override.txt business_trip_override.txt; do test -f $f && FILES="$FILES $f"; done
  cd /home/pi/Apps/eportem-refactor
  tar -C /home/pi/Apps/eportem -cf - $FILES | docker compose -p checkin exec -T checkin sh -c "rm -rf /tmp/legacy && mkdir -m 700 /tmp/legacy && tar -x -C /tmp/legacy"
  docker compose -p checkin exec -T checkin python -m checkin import-legacy --user roberto --from /tmp/legacy --dry-run
  docker compose -p checkin exec -T checkin python -m checkin import-legacy --user roberto --from /tmp/legacy
  docker compose -p checkin exec -T checkin rm -rf /tmp/legacy
  ```
- To stop the shadow entirely: `docker compose -p checkin --profile dev
  down` in the worktree (add `-v` to delete its data too; that would also
  delete the old GlitchTip volumes). GlitchTip keeps running.

## Making `checkin.hortal.me` public (as planned on 2026-11-18; now done, see above)

- What was found on 2026-11-18: the `CLOUDFLARE_*_API_TOKEN` variables in the
  work Mac's environment belong to the Wall Street English account (they see
  only work zones, not `hortal.me`): never use them for personal domains. The
  `bw` CLI there is locked and points at the work vault. There is no Cloudflare
  connection in Composio. `hortal.me`'s DNS is on Cloudflare
  (`hope`/`vern.ns.cloudflare.com`); `checkin.hortal.me` has no record yet. The
  `ddclient` container on `omv` probably holds a Cloudflare token for
  `hortal.me`; using it was offered to the owner, not done.
- Steps: (1) a DNS record for `checkin.hortal.me` shaped like the other
  `hortal.me` records that reach `omv`; (2) in nginx-proxy-manager (admin UI on
  `omv` port 82; login needed), a proxy host `checkin.hortal.me` →
  `http://checkin-checkin-1:8080`, with a Let's Encrypt certificate and Force
  SSL; (3) sign in at `https://checkin.hortal.me` as `roberto`; (4) keep
  GlitchTip and `/metrics` off the public proxy; (5) optional: behind Cloudflare
  the per-address sign-in limit sees Cloudflare's addresses (the per-user limit
  still works); trusting `CF-Connecting-IP` from Cloudflare's ranges would fix
  that (D-022).
- Then an outside uptime monitor (done 2026-11-21 with Montastic, see above) on
  `https://checkin.hortal.me/healthz` (GET or HEAD), since GlitchTip on `omv`
  can't notice `omv` itself going down.
