# PROJECT KNOWLEDGE BASE

**Generated:** 2026-10-02
**Updated:** 2026-12-20 — Notification Centre (manager-scoped preferences, manual plain-text sends, history/resend REST endpoints; `NotificationPreference`, `Notification.created_by`)
**Commit:** b24fa5e
**Branch:** main

## OVERVIEW

Web app for organizing scientific conferences (CTU FNSPE, Dept. of Software Engineering).
Django 6.1 + DRF + SimpleJWT backend, React 19 (Vite 6) frontend, SQLite DB.
Two independent deployables, coupled only via REST API. Deployed as Docker images under subpath `/conference/`.
Multi-conference: a `Conference` model owns every domain row; a landing page at the root lists all conferences, each conference SPA lives at `/<slug>/`, and the API is scoped under `/api/<slug>/`.

## STRUCTURE

```
scientific-conference/
├── backend/      # Django project + single app `core` (all domain logic) — see backend/AGENTS.md
├── frontend/     # Vite React SPA (landing + per-conference sites) — see frontend/AGENTS.md
├── screenshots/  # visual regression captures (gitignored; regenerate via scripts/capture-screenshots.sh)
├── scripts/      # repo-level tooling (capture-screenshots.sh: seeds backend, builds frontend, captures landing + all conference routes)
├── .github/workflows/  # single workflow: builds/pushes 2 GHCR images on push to main
├── README.md           # stack + local setup + URL anatomy
└── docs/         # admin_guide.md (admin manual; MUST be updated when app is extended) + deployment.md (container images, proxy requirements) + assets/ (guide screenshots ONLY, not app assets)
```

No root Makefile / docker-compose / package.json / requirements.txt. Each app builds itself.
`.venv/`, `.omo/`, `.codegraph/` are local tool artifacts (gitignored).

## WHERE TO LOOK

| Task | Location | Notes |
|------|----------|-------|
| Add/change API endpoint | `backend/backend/urls.py` (global routes) + `backend/core/urls.py` (slug-scoped tails) + `backend/core/views.py` | explicit `path()`, no router; global = auth + `/api/conferences/` only |
| Change data model | `backend/core/models.py` | then `makemigrations`; every domain model carries a `conference` FK |
| Create/edit/delete a conference | Django admin (`Conference` model) | CRUD via admin only (superuser-only); delete gated by `Conference.is_referenced()` (domain rows; `managers` grants and `notification_preferences` metadata are excluded) |
| Grant/revoke conference access | Django admin (`ConferenceManagers` model) | superuser-only; one row = manager of that conference; no role column, no SPA grant screen |
| Backend config/env vars | `backend/backend/settings.py` | single env-driven file, no dev/prod split |
| Admin login / OAuth flow | `backend/core/auth/` (views, adapters, serializers) + flags in `backend/backend/settings.py`; frontend: `AdminLoginModal/`, `OAuthCallback/` | GitLab OAuth primary, password behind `AUTH_PASSWORD_LOGIN_ENABLED`; conditional route registration in `backend/backend/urls.py` (`build_urlpatterns`) |
| Frontend routing | `frontend/src/App.jsx` | one flat HashRouter route table; renders `Landing` (no router) when no slug in path (or the slug matches no conference — with a not-found banner) |
| Conference slug resolution | `frontend/src/utils/conferenceSlug.js` | pathname-parsed module singleton; `initConferenceSlug()` in main.jsx |
| Any backend HTTP call | `frontend/src/utils/api.js` | `buildApiUrl` (slug-scoped, `GLOBAL_API_PREFIXES` allowlist) / `buildMediaUrl` / `fetchWithAuth` |
| Notification Centre / notification REST API | `backend/core/notifications/` (`service.py`, `compose.py`), `backend/core/models.py`, `backend/core/views.py`; frontend `frontend/src/components/NotificationCentre/` | manager-scoped `/api/<slug>/admin/notification-preferences/me/` and `/api/<slug>/admin/notifications/` (list omits body, detail adds body, preview/send/resend); fan-out, manual batch and shared requeue in `service.py`; details in `backend/AGENTS.md` |
| New UI component | `frontend/src/components/<Name>/` | `<Name>.jsx` + `<Name>.module.css` |
| Docker images | `backend/Dockerfile`, `frontend/Dockerfile` | separate build contexts (matrix in CI); frontend has `VITE_BASE_PATH` ARG |
| Admin usage rules | `docs/admin_guide.md` | behavioral constraints on delete/publish/multi-conference flows |
| Deployment (images, proxy) | `docs/deployment.md` | universal frontend image + BASE_PATH/API_BASE, backend RELATIVE_URL_ROOT, reverse-proxy requirements |
| Visual regression baseline | `scripts/capture-screenshots.sh` → `screenshots/` | full-page PNGs (landing + public + admin routes), 1440x900; plus open Notification details captures desktop/mobile; landing has an identical-PNG guard; rerun after UI changes and diff `screenshots/*.png` |

## CODE MAP

Codegraph covers Python only (JS unindexed); refs via pyright LSP.

| Symbol | Type | Location | Refs | Role |
|--------|------|----------|------|------|
| `Conference` | model | backend/core/models.py | all domain models FK to it | single row owns the slug plus all logistics and web config; reserved slugs + deadline ordering in `clean()`; `__str__` = slug |
| `ConferenceScopedMixin` | mixin | backend/core/views.py | most scoped views | resolves `conference_slug` URL kwarg → eager 404, queryset filter, `perform_create`, serializer context |
| `get_conference_or_404` | function | backend/core/views.py | function views + mixin | shared slug→Conference resolution |
| `ConferenceListView` | view | backend/core/views.py | the ONLY unscoped API view | public card list, server-ordered running→future asc→past desc |
| `Conference.is_referenced()` | method | backend/core/models.py | `ConferenceAdmin` + tests | any reverse relation row exists → the admin refuses deletion; `managers` (grants) and `notification_preferences` (manager opt-in flags) are the two metadata exclusions; `Notification` rows still block |
| `ConferenceManagers` | model | backend/core/models.py | `IsConferenceManager`, `ConferenceManagersAdmin`, `AuthUserSerializer` | per-conference grant (unique conference+user); a row grants management, `is_superuser` bypasses |
| `IsConferenceManager` / `can_manage_conference` | permission / helper | backend/core/permissions.py | every scoped admin view + PDF views | superuser OR manager grant for the resolved conference; the permission falls back to `view.kwargs["conference_slug"]` for `@api_view` functions |
| `core/registration.py` policy layer | module | backend/core/registration.py | every registration write path | pure functions (`validate_conference_configuration`, `derived_stay_dates`, `default_contribution_type`, `validate_common_fields`, `clear_attend_fields`, `validate_date_order`, `normalize_new_submission`, `normalize_submission_update`) called by `Conference.clean()`, `ParticipantSubmission.clean()`, serializers, Django-admin forms and the CSV importer — the single home of registration rules, no mirrored conditionals |
| `Conference.registration_collect_dates` / `ParticipantSubmission.stay_dates_derived` | fields | backend/core/models.py | registration policy | dates toggle + per-submission provenance: off = public form/CSV derive the conference range and set `stay_dates_derived`; any real admin/participant date override clears it; all displays (badges, tracking, participants) print stored submission dates only, collapsing equal dates |
| `registrationRequirements(info)` | function | frontend/src/utils/registrationRequirements.js | Registration page + EditWebInfoRegistration live preview | derived "Required registration data" list: name/email/affiliation always, participation type only when >1 type allowed, contribution wording per allowed talk/poster combination, dates only when `registration_collect_dates` |
| `ParticipantSubmission.publish()` / `.unpublish()` | method | backend/core/models.py | core workflow | creates public rows or removes them while keeping the submission pending; dedup scoped to `conference` |
| `Notification` | model | backend/core/models.py | `core/notifications/` (service + delivery + compose), `NotificationAdmin`, `send_pending_notifications`, manager REST history/resend | conference-scoped e-mail outbox/audit row, one per participant/organizer message for submission received/updated, one per publication (submission_published), and one per participant manual message (`kind="manual"`, nullable `created_by`); statuses pending/sending/retrying/sent/failed/skipped, `next_attempt_at` + `lease_token`/`lease_expires_at` drive claiming, `failed` is terminal after three attempts, unique `dedupe_key` dedupes received events and manual batch rows; manager-scoped REST history list omits `body`, detail adds `body`/`last_error` |
| `NotificationPreference` | model | backend/core/models.py | organizer fan-out in `core/notifications/service.py`, preference REST view | per-conference manager opt-in flags (`notify_submission_received`, `notify_submission_updated`, default off, unique conference+user); not an access grant, excluded from `is_referenced()`; GET is side-effect free and PATCH `/me/` is the only write path |
| `core/notifications/compose.py` | module | backend/core/notifications/compose.py | preview/send views + tests | strict single-pass `{{ token }}` allowlist renderer (`name`, `email`, `affiliation`, `reference`, `tracking_link`, `conference_title`, `abstract_title`, `arrival_date`, `departure_date`); no Django template evaluation; `tracking_link` body-only; 500 recipients, 200-char single-line subject, 50k-char body; malformed/unknown tokens rejected |
| `generate_program_pdf` / `generate_badges_pdf` | function | backend/core/views.py | PDF endpoints | per-conference reportlab PDFs; badges header = `badge_title or title`, footer = `location`; need `core/fonts/*.ttf` |
| DRF views | classes | backend/core/views.py | scoped via core/urls.py + ConferenceListView | public `AllowAny` + admin `IsConferenceManager` |
| `App` | component | frontend/src/App.jsx | entry | renders `<Landing/>` when no slug (or unknown slug, with a not-found banner), else HashRouter + all routes + layout shell |
| `NotificationCentre` | components | frontend/src/components/NotificationCentre/ | App.jsx route, AdminPanel card, EditParticipants `?submission=` deep link | admin route `/admin-panel/notifications` with Settings / Send email / History tabs; local state only, plain-text bodies, client UUID `batch_id`; details in `frontend/AGENTS.md` |
| `Landing` / `ConferenceCard` | components | frontend/src/components/Landing/ | root page | cards grouped Running/Upcoming/Past; whole card is a plain `<a>` to `/<slug>/`; `unknownSlug` prop renders the not-found banner |
| `fetchWithAuth` / `buildApiUrl` / `buildMediaUrl` | functions | frontend/src/utils/api.js | many files | sole API client; 401-refresh queue; slug scoping via `GLOBAL_API_PREFIXES` allowlist |
| `GitLabAuthorizeView` / `GitLabLoginView` / `LogoutView` | views | backend/core/auth/views.py | backend/backend/urls.py (global, flag-conditional) | SPA OAuth entry points: signed 10-min state carries the conference slug; code exchange sets HttpOnly JWT cookies + session and returns `next`; logout blacklists the refresh cookie, clears cookies + session |
| `SessionJWTCookieMiddleware` | middleware | backend/core/auth/middleware.py | `core/auth/cookies.py` | mirrors session login/logout on `/admin/` and `/api/auth/allauth/` to JWT cookies; the narrow path gate prevents double-processing SPA auth endpoints |
| `link_gitlab_account` | mgmt command | backend/core/management/commands/link_gitlab_account.py | operators, admin guide | reassigns a GitLab SocialAccount to a local user, never touches `is_staff`; `--delete-orphan` guarded by Person.user / ParticipantSubmission.linked_user |
| `OAuthCallback` | component | frontend/src/components/OAuthCallback/ | App.jsx (path-level, before the router) | exchanges the OAuth code at `/api/auth/gitlab/`; the browser stores HttpOnly cookies, then it redirects to `next`; route lives outside HashRouter |

## CONVENTIONS

- Cross-app contract: REST under `/{RELATIVE_URL_ROOT}api/`, authenticated with HttpOnly JWT cookies (`conference-jwt-access` / `conference-jwt-refresh`); `fetchWithAuth` sends `credentials: "include"` and `X-CSRFToken` for unsafe methods. Cookies are scoped to the deployment subpath. Frontend base URL from `VITE_BACKEND_API_BASE_URL` (Vite env, inlined at build via import.meta.env).
- Scoped API contract: all `/api/auth/*` routes and `/api/conferences/` are global (registered in `backend/backend/urls.py` BEFORE the slug include); EVERYTHING else is served under `/api/<slug>/…` via `include("core.urls")` and must filter/assign by conference. New class views use `ConferenceScopedMixin`; new function views use `get_conference_or_404()`. Unknown slug → 404 for every scoped route (enforced in `initial()`).
- Admin auth: GitLab OAuth is the primary sign-in; password login stays behind `AUTH_PASSWORD_LOGIN_ENABLED` (fallback/testing/break-glass). Two admin surfaces share one sign-in: the React admin panel (HttpOnly JWT cookies) and the Django admin (session, via `SESSION_LOGIN`). `SessionJWTCookieMiddleware` bridges session login/logout on `/admin/` and `/api/auth/allauth/` to JWT cookies, so either surface can sign in or out both. JWTs are delivered only as HttpOnly `conference-jwt-access` / `conference-jwt-refresh` cookies; no token is returned in auth JSON or stored in localStorage. The OAuth state nonce is bound to a short-lived HttpOnly, SameSite=Lax cookie and consumed once at the code exchange, so only the browser that started the sign-in can finish it. `is_staff` is always granted manually — no GitLab group sync, no e-mail auto-connect. Conference access is granted manually per conference (`ConferenceManagers`); `is_staff` alone grants none. `GITLAB_OAUTH_CALLBACK_URL` must be the SPA callback and must match the GitLab application registration exactly. Logout (`/api/auth/logout/`) requires a valid access cookie, blacklists the refresh cookie, clears both JWT cookies and the Django session.
- `Conference` is the single config row: logistics, web texts and the accommodation description live on it. Read endpoints (`/api/conferences/`, `conference-info/`, `accommodation/`) must stay side-effect free — never reintroduce lazy `get_or_create` rows in views.
- Registration policy lives in `backend/core/registration.py` and is shared by every write path (public `/submit/`, tracking PATCH, admin serializer, Django-admin forms, CSV import — CSV parity comes from `ParticipantSubmissionImportSerializer` subclassing the public create serializer). Rules: name/email/affiliation required, affiliation ≥ 3 chars, abstract ≤ 250 words, title required for talk/poster, contribution type constrained to `registration_allow_*`, attend clears the contribution fields. `Conference.registration_collect_dates` decides whether arrival/departure are collected; single-day conferences must turn it off and off requires both conference dates (both enforced via `validate_conference_configuration` in `Conference.clean()` + `ConferenceInfoWriteSerializer.validate()`). Dates-off creates derive the full conference range with `stay_dates_derived = True`; any real date override clears the flag; tracking PATCH with dates off drops injected date keys instead of re-deriving; admin updates may override. The old free-text required-data field on `Conference` is gone — the public "Required registration data" list is derived client-side by `frontend/src/utils/registrationRequirements.js` (one helper for the Registration page and the EditWebInfoRegistration preview); do not reintroduce free-text required-data configuration or a CSV conference-date fallback.
- JWT is global across conferences; AUTHORIZATION is per conference. A token carries no grants: every scoped request re-checks `ConferenceManagers` against the resolved conference (`IsConferenceManager`), so revoking access takes effect immediately. Superusers are global. Do not scope tokens per conference and do not put grants in JWT claims.
- Subpath deployment is first-class on BOTH sides. Backend: `RELATIVE_URL_ROOT` env feeds URL prefixes, STATIC_URL, MEDIA_URL, cookie paths. Frontend: `HashRouter` + Vite `base` from `VITE_BASE_PATH` (default `./`, also the `frontend/Dockerfile` ARG default, so built asset URLs stay relative and depth-independent; the actual prefix comes from `BASE_PATH` at runtime). The outer proxy must serve the SPA index.html for any non-file path under the root (esp. `/<root>/<slug>/`) that is not routed to the backend. Any new route/URL must honor all of this.
- Notification Centre contract: `Notification` is exposed over REST only to conference managers under `/api/<slug>/admin/...` (own preferences GET/PATCH, preview, send, history list/detail, resend), every endpoint `IsConferenceManager` + conference-scoped; the history list omits `body` (capped `limit` default 100, max 500, newest first), detail adds `body` and `last_error` and never exposes `dedupe_key`/lease/attempt-scheduling fields. Automatic organizer copies of received/updated go to the information desk (when set) and opted-in managers, deduplicated case-insensitively per event with the info desk winning and manager tie-break by lowest user id; organizer templates stay token-free and publication has no organizer copy; manual sends are plain-text only, recipient-limited to selected current-conference submissions, never copied to the info desk, and idempotent by client `batch_id`. No pagination elsewhere; the history `limit` is the sole capped-list exception.
- Env-driven config only: backend `os.getenv(..., dev_default)`; no settings split, no django-environ.
- Commits: Conventional Commits — `<type>(<optional scope>): <imperative subject>`; types: feat / fix / docs / style / refactor / test / chore / build / ci. One logical change per commit.
- Commit message lines are ≤ 72 characters (subject and body, kernel-style); wrap body prose instead of emitting one long line.
- Commits with AI assistance carry a Linux-kernel-style trailer, after a blank line at message end: `Assisted-by: <tool>:<model>` (e.g. `Assisted-by: Opencode:kimi-k3`). Multiple trailers allowed.
- History before 2026-10-02 predates this policy (plain imperative subjects) — do not rewrite it.
- Backend has its own AGENTS.md; frontend has its own AGENTS.md. Domain detail lives there, not here.

## ANTI-PATTERNS (THIS PROJECT)

- NEVER switch `HashRouter` back to `BrowserRouter` or navigate with `window.location.href` — breaks the `/conference/` subpath deployment (deliberate fix in ec29448). Use `useNavigate()` / `window.location.hash`.
- NEVER hardcode backend URLs in components — always `buildApiUrl`/`buildMediaUrl`/`fetchWithAuth` (fix 7209ddc swept many files for this).
- NEVER "fix" the dual fetch-prefixing (`configuredFetch.js` global patch + `buildApiUrl`): they coexist only via `startsWith('http')` guards; touching one side risks double-prefixed URLs.
- NEVER add an API endpoint outside the `/api/<slug>/` include without conference scoping — the route-table lock in `backend/core/test_conference_isolation.py` fails the suite for any unscoped route.
- Public writes are limited to registration (`/submit/`) and token-based submission edits (`/track/<token>/`). Never reintroduce anonymous create on participants or abstracts; `Abstract.participant` is required and cascades, and `ParticipantAdmin` deletion must unpublish linked submissions first.
- NEVER send notification e-mail inside the request/response cycle outside the explicit `NOTIFICATIONS_DELIVERY=inline` mode: the production default (`outbox`) writes a `Notification` row and lets the long-running drain send it, while inline sends only after commit and records failures on the row instead of raising into the response; manual batches follow the same rule and are recorded before any SMTP attempt. The publication e-mail is queued through the same path (`submission_published`, no dedupe: every transition to approved sends) and has no organizer copy. Never BCC or copy a participant's tracking link to the info desk or any shared mailbox: the tracking link is a bearer capability, so participant and organizer messages are separate rows and the organizer templates are token-free. Manual manager e-mails are plain text rendered from the strict token allowlist (no HTML, arbitrary recipients, attachments, or info-desk copy); `tracking_link` is body-only and history list payloads omit `body` (detail is manager-scoped and includes it). Manual sends must stay idempotent by the client `batch_id`.
- Auth routes are global under `/api/auth/` and must stay registered BEFORE the slug include (or `/api/auth/*` is captured as a conference_slug prefix and 404s). NEVER include `dj_rest_auth.urls` wholesale at `/api/auth/` — it shadows the custom login/logout registration.
- The SPA OAuth callback is a PATH route (`/<root>/oauth/callback`, matched by `isOAuthCallbackPath()` before the slug logic). NEVER move it into a HashRouter fragment and never let the slug singleton treat `oauth` as a conference slug.
- NEVER auto-provision conference access or admin rights from GitLab: no social group authorization, no e-mail auto-connect, no automatic `is_staff`, no automatic `ConferenceManagers`. Linking and access grants are manual (Django admin or `link_gitlab_account`).
- NEVER authorize a scoped admin view with `IsAdminUser` or a bare `is_staff` check — `is_staff` grants no conference access. Use `IsConferenceManager` (class views and `@api_view` functions) or `can_manage_conference` (plain Django PDF views).
- NEVER bypass `AUTH_PASSWORD_LOGIN_ENABLED` with an always-on password-capable backend — keep the flag-aware backends (`core.auth.backends.FlagAwareModelBackend` / `FlagAwareAllauthBackend`), which enforce the flag at `authenticate()` time.
- NEVER expose the allauth GitLab provider routes when `AUTH_GITLAB_LOGIN_ENABLED=False` — `SOCIALACCOUNT_PROVIDERS["gitlab"]["APPS"]` must stay empty and the allauth provider 404 guard must stay registered.
- NEVER put JWTs back into JSON or localStorage — keep them in HttpOnly `conference-jwt-access` / `conference-jwt-refresh` cookies and use the cookie-aware refresh/logout endpoints.
- Do not widen `SessionJWTCookieMiddleware` beyond `/admin/` and `/api/auth/allauth/`: SPA login/logout/GitLab endpoints manage their own cookies, and broadening the gate risks double processing.
- NEVER change `GITLAB_OAUTH_CALLBACK_URL` without updating the GitLab application registration: the redirect URI must match exactly (no trailing-slash tolerance), or GitLab rejects the sign-in.
- NEVER delete or allow deleting a Conference that still has related rows: every domain model cascades from `Conference`, so `ConferenceAdmin` gates deletion on `Conference.is_referenced()`, keeps bulk actions off (`actions = None`), and re-checks in `delete_model`/`delete_queryset`. Do not bypass or weaken this guard. The deliberate metadata exclusions are `managers` (access grants) and `notification_preferences` (manager opt-in flags): neither is content and both cascade; everything else, including `Notification` rows, still blocks deletion (with tests).
- NEVER widen the Django administration beyond `SuperuserOnlyAdminMixin` (`core/admin.py`): it must override all five `has_*_permission` methods, including `has_add_permission` (the CSV import wizard gates on it, and the target conference is a form field). Conference data is managed through the SPA; the Django admin is a superuser tool.
- The frontend conference-slug singleton (`utils/conferenceSlug.js`) must NOT use react-router hooks — `useLocation` is hash-based and never sees the `/<slug>/` path prefix. It parses `window.location.pathname` once at startup; keep it that way.
- NEVER commit `.venv/`, `db.sqlite3`, `media/`, `staticfiles/` (a venv was once committed: 4c321da).
- `.github/workflows/quality.yml` runs ruff/pyright/pytest + biome/vitest on push to `main` and PRs. The Docker publish workflow does NOT depend on it — a red quality run does not block image pushes.
- Do not treat cascade deletes as accidental: deleting a ConferenceDay deletes its Sessions+Talks; deleting an Abstract deletes its Talk (the FK sits on Talk); deleting a HikingRoute deletes its Stops; deleting a Conference deletes everything (UI path disabled, see above). NOTE: deleting a day or an unscheduled talk ORPHANS the linked abstract — deliberate admin choice (2026-10-03); do not add cascades unilaterally. The admin guide warns about deleting days (see its Edit Program chapter), and `UnscheduledTalkDeleteView` 400s on scheduled talks; keep both guards.
- The dormant lines in `backend/Dockerfile` (RUN-time collectstatic, VOLUME declarations) are disabled on purpose — startup collectstatic lives in the active CMD; gunicorn has been the active server since 2026-10-06 (the old `manage.py runserver` prod note is obsolete). (The `frontend/Dockerfile` nginx.conf COPY used to be dormant too; it is active again since the universal-image rework — `frontend/nginx.conf` is the universal, deployment-value-free server config.)
- If the app is extended, update `docs/admin_guide.md` (see its closing note); deployment changes go to `docs/deployment.md`.

## COMMANDS

```bash
# Backend (workdir backend/; uv-managed env in backend/.venv/)
uv sync                               # install deps from uv.lock
uv run python manage.py makemigrations && uv run python manage.py migrate
uv run python manage.py createsuperuser
uv run python manage.py runserver     # :8000
uv run pytest                         # backend suite (pytest-django;
                                      #   incl. conference model/isolation/conference-info/conferences-endpoint/
                                      #   registration-policy/registration-normalization/import/tracking/migration/
                                      #   notification-centre/compose suites)
uv run ruff check . && uv run ruff format --check .
uv run pyright                        # type check via django-stubs
uv run python manage.py loaddata conferences.json participants.json program.json  # seed: demo conferences, participants with abstracts/submissions, organizers/committee, a scheduled program (day + chaired session + talk per participant) for every conference
uv run python manage.py link_gitlab_account <gitlab-username> <local-username> [--delete-orphan]  # reassign a GitLab social account to a local user (never touches is_staff)

# Frontend (workdir frontend/)
npm install
npm run start                         # :3000, uses .env.development ("/" = landing, "/wsc2026/" = conference)
CI=true npm test                      # one-shot Vitest (incl. conferenceSlug/api/programRefresh/Landing/Header/registrationRequirements/NotificationCentre suites)
npm run build                         # compile (ESLint plugin disabled)
npm run lint                          # Biome lint (0 errors gate, CSS included)
npm run format:check                  # Biome format gate
bash scripts/capture-screenshots.sh   # visual regression baseline -> screenshots/ (PNGs incl. landing; --backend-port/--frontend-port flags, fails fast on port conflicts)

# Docker (as CI does)
docker build backend/                 # -> ghcr.io/<repo>-backend
docker build frontend/                # -> ghcr.io/<repo>-frontend (universal image; configure at runtime with BASE_PATH, see frontend/docker-entrypoint.d/)
```

## NOTES

- EditProgram.jsx and api.js URL helpers are the highest-churn areas. Both have real tests now (EditProgram lifecycle + api client suites), but the component depth (DaySchedule/TalkCard interactions) is still thin territory — refactor with care.
- `.env.production` is deliberately absent: the frontend image is universal and carries no deployment values. The Vite ARGs (`VITE_BACKEND_API_BASE_URL`, `VITE_BASE_PATH`, both defaulting to empty/relative) are only build-time fallbacks; deployments configure the running container with `BASE_PATH` (and optionally `API_BASE`), which the image entrypoint writes into `app-config.js` — the app reads that file before the Vite values (see `frontend/src/utils/appConfig.js`).
- Backend prod image runs gunicorn (WSGI) behind the frontend nginx; it never serves static/media itself (the frontend nginx serves the shared volumes).
- JWT cookies: 15m access / 3d refresh; `fetchWithAuth` refreshes transparently on 401 and sends `X-CSRFToken` for unsafe methods. No application-level auth throttle is configured; rate-limit login/admin paths and the Notification Centre bulk send/resend endpoints at the proxy/WAF. Cookies are scoped to the deployment subpath and are global across conferences (no per-conference scoping).
- The prod reverse proxy (mmg-webapps) must map any non-file path under `/conference/` (especially `/conference/<slug>/`) to the SPA index.html; `api/`, `admin/`, `media/` keep routing to the backend. The legacy `/conference-demo/` prefix permanently redirects to `/conference/`. Documented in README.md and docs/deployment.md.
- Old bookmarks like `/conference/#/program` (or the legacy `/conference-demo/#/program`) now land on the landing page (path, not hash, selects the conference) — deliberate "always render landing"; users click through. An unknown slug (`/typo-in-the-slug/`) also renders the landing, with a static banner naming the slug (`useConferenceExists` tri-state: unknown/exists/absent; fetch failures fail open to the conference shell so a backend hiccup cannot blank the site).
- Deployed at `https://mmg-webapps.fjfi.cvut.cz/conference/` (root = landing; `wsc2026` = seeded conference)
