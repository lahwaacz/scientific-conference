# FRONTEND KNOWLEDGE BASE

## OVERVIEW

Vite 6 (vite build / vitest) + React 19 SPA.

## STRUCTURE

```
frontend/
├── public/                  # static assets + the default (empty) app-config.js
├── index.html               # Vite entry document at the project root (not public/); loads ./app-config.js before the bundle
├── vite.config.mjs          # plugins, base from VITE_BASE_PATH (default './'), vitest config
├── docker-entrypoint.d/     # 20-app-config.sh: writes app-config.js from BASE_PATH/API_BASE at container start
├── src/
│   ├── main.jsx             # entry: initConferenceSlug() + applyBaseUrlToFetch, mounts App
│   ├── App.jsx              # renders <OAuthCallback/> when isOAuthCallbackPath() (path-level,
│   │                        # outside the router), <Landing/> when isLandingPage(), else
│   │                        # HashRouter route table + layout shell (Header/Footer are per-conference only)
│   ├── configuredFetch.js   # global fetch monkeypatch
│   ├── index.css            # only global CSS (plus bootstrap)
│   ├── utils/conferenceSlug.js  # pathname-parsed slug module singleton (landing vs conference)
│   │                        # + isOAuthCallbackPath(): recognizes /oauth/callback before the slug logic
│   ├── utils/api.js         # API client: API_BASE_URL, buildApiUrl (slug-scoped,
│   │                        # GLOBAL_API_PREFIXES allowlist), buildMediaUrl, fetchWithAuth
│   ├── utils/access.js      # canManageConference(user, slug): is_superuser OR managed_conferences
│   ├── utils/registrationRequirements.js  # pure helper deriving the "Required registration
│   │                        # data" list from conference-info (Registration page +
│   │                        # EditWebInfoRegistration live preview)
│   ├── utils/programRefresh.js  # slug-scoped localStorage dirty flag, re-fetch program
│   │                        # after admin edits (key: program_needs_refresh_<slug>)
│   ├── pages/               # thin route wrappers (Home, Program, Abstracts, Participants, Registration)
│   └── components/          # component dirs incl. Landing, real logic lives here
├── .env.development         # VITE_BACKEND_API_BASE_URL=http://localhost:8000
├── nginx.conf               # NOT installed in image (Dockerfile COPY commented out)
└── Dockerfile               # build ARGs for backend URL + base path, exported via ENV;
                             # override with --build-arg (VITE_BASE_PATH defaults to ./)
```

## WHERE TO LOOK

| Task | Location | Notes |
|------|----------|-------|
| Add/change a route | `src/App.jsx` | one flat route table, kebab-case paths |
| Landing page / conference cards | `src/components/Landing/` | `Landing.jsx` groups by status; `ConferenceCard.jsx` is the whole-card anchor |
| Which conference is active | `src/utils/conferenceSlug.js` | module singleton; `getConferenceSlug()` (null on landing), `isLandingPage()`, `conferenceUrl(slug)` |
| Any backend HTTP call | `src/utils/api.js` | buildApiUrl / buildMediaUrl / fetchWithAuth, used by many files; only `/api/auth/*` and `/api/conferences/` pass through unscoped (`GLOBAL_API_PREFIXES`) |
| Public site section | `src/components/<Name>/` | Home, Hero, Program, Registration, Abstracts, Venue, Hiking, Accommodation... |
| Registration form rules / required-data list | `src/utils/submissionForm.js`, `src/utils/registrationRequirements.js`, `src/utils/registrationWindow.js` | shared validation (name/email/affiliation/title/abstract, date rules only while collected), the derived "Required registration data" list, and the registration/submission-edit window logic (effective deadline, window status) |
| Admin feature | `src/components/Admin*`, `Edit*` | AdminPanel (shows `Conference: <title> (<slug>)` cue), AdminLoginModal, ProtectedRoute, EditProgram, EditProgramInfo (program page text at `/admin-panel/edit-program/info`, opened by Edit Program's Edit Page Text button), EditParticipants (publish/unpublish/reject/restore workflow), EditSubmissionModal, EditWebInfo + section editors |
| Admin login / OAuth callback | `src/components/AdminLoginModal/`, `src/components/OAuthCallback/` | modal renders only the methods `/api/auth/config/` reports; the callback page exchanges the code and lives OUTSIDE HashRouter (path route `/oauth/callback`) |
| Shared primitives | `src/components/ui/` | Modal, Loader, Separator, Title, HomeCard, AbstractCard, ParticipantsCard |
| Custom hooks | `src/components/hooks/` | useConferenceInfo, useLockBodyScroll, useConferenceExists, useUnsavedChangesGuard (beforeunload + hashchange guard for dirty forms) |
| Styling | `<Name>/<Name>.module.css` | colocated CSS Module per component |

## CONVENTIONS

- Component colocation: `Name/Name.jsx + Name.module.css`. Sub-components reuse the parent module (Program/Talk.jsx uses Program.module.css; Landing/ConferenceCard.jsx uses Landing.module.css). Bare-file exception: `ui/ScrollToTop.jsx`.
- CSS Modules only; class names 100% camelCase. No new global CSS.
- Routing: HashRouter, kebab-case paths; admin routes under `/admin-panel/*`, each wrapped in `<ProtectedRoute>`. Navigate via `useNavigate()` (react-router-dom v7).
- Landing vs conference: `App.jsx` renders `<Landing/>` (no router, no Header/Footer) when `isLandingPage()` is true; the router shell renders only inside a conference. A conference is selected by the PATH (`/<slug>/`), never the hash. A slug matching no real conference also renders `<Landing/>`, with a static not-found banner naming the slug — `App.jsx` gates the shell on `useConferenceExists` (tri-state unknown/exists/absent; checks the allowlisted `/api/conferences/` list, fails open to the conference shell on any fetch error so a backend hiccup cannot blank the site). Do not remove that guard: without it every scoped call 404s and component fallbacks fake a ghost conference.
- Conference slug singleton: `utils/conferenceSlug.js` parses `window.location.pathname` once at startup via `initConferenceSlug()` (called in main.jsx beside `applyBaseUrlToFetch`). It must NOT use react-router hooks (`useLocation` is hash-based and never sees the `/<slug>/` prefix) and must not become React Context (project has none).
- API scoping: `buildApiUrl` inserts `/api/<slug>` into every `/api/...` path except the `GLOBAL_API_PREFIXES` allowlist (`/api/auth/`, `/api/conferences/`). On the landing page (slug null) non-allowlisted paths pass through unscoped — landing code must only call allowlisted paths.
- Dirty flag scoping: `utils/programRefresh.js` keys the flag per conference (`program_needs_refresh_<slug>`); `EditProgram.jsx` reads it via `isProgramDirty()`, never a raw `localStorage.getItem`.
- State: local useState/useEffect only. No Redux/Context/zustand anywhere; do not introduce one.
- Auth: JWTs live in HttpOnly `conference-jwt-access` / `conference-jwt-refresh` cookies; the SPA never reads or stores them and never sends an Authorization header. `fetchWithAuth` always sends `credentials: "include"`, sends `X-CSRFToken` from the non-HttpOnly `csrftoken` cookie for unsafe methods, and refreshes on 401 through the refresh cookie. Tokens are global across conferences; AUTHORIZATION is per conference. `/api/auth/user/` reports `is_superuser` and `managed_conferences` (conference slugs), and `utils/access.js` (`canManageConference`) decides whether the current conference is manageable. The login modal (AdminLoginModal) fetches `/api/auth/config/` first and renders only the enabled methods — the GitLab button (redirect via `/api/auth/gitlab/authorize/?next=<slug>`) and the password form (shown directly when GitLab sign-in is disabled; inside the Special account section when both methods are enabled). The Special account section is open by default and the inputs carry stable `name`/`id` attributes so browser password managers can detect them; do not default the `<details>` back to closed. The footer probes `/api/auth/user/` and requires access to the current conference before sending the user to the admin panel; otherwise it opens the login modal. Logout (AdminPanel) POSTs `/api/auth/logout/` with cookies only (the backend blacklists the refresh cookie, clears both JWT cookies and flushes the Django session); do not add a token body.
- OAuth callback: `OAuthCallback` is a bare PATH route (`/<root>/oauth/callback`), rendered by App.jsx via `isOAuthCallbackPath()` BEFORE the slug/conference logic; it exchanges the single-use code at `/api/auth/gitlab/` with `credentials: "include"` (exchange latched once — React StrictMode double-mounts effects), receives only the user/next response (cookies are set by the browser), and follows only root-relative `next` values (`safeNext` rejects absolute, protocol-relative (`//`), and backslash-containing values — open-redirect guard). NEVER make it a HashRouter fragment.
- All API/media URLs through buildApiUrl/buildMediaUrl/fetchWithAuth. Never a literal URL in a component.
- Landing cards are plain `<a href={conferenceUrl(slug)}>` elements — full navigation. NEVER a react-router `<Link>` for cross-conference navigation (HashRouter would hash-prefix the href).
- `EditWebInfoHome` edits web content AND conference logistics (title, dates, location, short description, badge title, card/hero photos): logistics live on the `Conference` row (the endpoint keeps the `conference-info` name) and are PATCHed as multipart FormData (photo files appended only when selected; `year` is derived and never sent). The same editor manages the unified People list (one record per person, role checkboxes for Organiser / Organising Committee) via `/api/people/`; people saves go out as JSON with an explicit `roles` array (an empty list clears the roles — multipart FormData cannot express that, so a selected photo follows as a separate multipart PATCH), and the public Organisers / Organising Committee sections both read `?role=organizer|committee` off the same endpoint (whose public GET deliberately omits the admin-only `user`/`user_username` fields).
- Registration data requirements are DERIVED, never free-text: `utils/registrationRequirements.js` turns conference-info into the public "Required registration data" list (name/email/affiliation always; participation type only when >1 allowed type; contribution wording per allowed talk/poster combination; dates only when `registration_collect_dates`), consumed by both the Registration page and the `EditWebInfoRegistration` live preview — one helper, two surfaces. `registration_collect_dates` off: RegistrationForm/Tracking hide the date fields, omit them from payloads, and prefill nothing; displays show derived stays as "Full conference (range)" from `stay_dates_derived`, collapse equal dates to one date, and show the equal-date repair banner while the conference collects dates. `EditWebInfoHome` must keep excluding registration-owned fields (fee note, opening/deadline/edit-deadline, the three allow flags, `registration_collect_dates`) from its PATCH so the two editors cannot overwrite each other. The abstract carries a hint (policy-required for the final contribution, addable later until the effective submission-edit deadline; contact-organizers wording once closed), never a required asterisk.
- Env via `VITE_BACKEND_API_BASE_URL` and `VITE_BASE_PATH` (Vite env, inlined at build via `import.meta.env`; the Dockerfile ARGs export them, defaulting to empty/relative so the image is universal). At runtime these are only FALLBACKS: the container entrypoint (`docker-entrypoint.d/20-app-config.sh`) writes `public/app-config.js` from the `BASE_PATH`/`API_BASE` env vars, and `utils/appConfig.js` reads it first (`getDeployedBasePath`, API base). `process.env` does not exist in app code — only `vite.config.mjs` (Node context) reads it for `base`.
- Tooling: Biome handles both format and lint (`biome.json` here; runs over `src/`, JS/JSX and CSS Modules — CSS linting is on). `npm run lint` is a 0-errors gate (info-level diagnostics do not fail the command; keep them at zero too); `npm run format:check` the format gate. Biome and Vite are independent — no bundler-internal linter needs disabling.
- Lint debt (known, accepted): `noLabelWithoutControl` and `useButtonType` are off — labels are not always programmatically associated with controls, and `<button>`s may lack an explicit `type`. Re-enable either only after fixing the underlying markup.
- react-router-dom: imported as `react-router-dom` throughout `src/`. Upstream removes this package in RR v8 (the code moves to `react-router`); an import rewrite will be needed when upgrading past v7.

## ANTI-PATTERNS (THIS APP)

Root AGENTS.md already bans BrowserRouter/`window.location.href`, hardcoded URLs, dual-prefix refactors, unscoped endpoints, and typo renames — those bind here. Frontend-specific extras:

- `utils/conferenceSlug.js` must keep parsing `window.location.pathname` directly. React-router hooks never see the path prefix (hash-based router); a Context-based slug would violate the no-Context rule. Also do not break the undefined-pathname tolerance (`api.test.js` mocks location without one).
- The OAuth callback is a PATH route matched by `isOAuthCallbackPath()` before the slug singleton runs — never treat `oauth` as a conference slug, never move the route into HashRouter, and never let `initConferenceSlug()` capture `/oauth/callback` as a slug (App.jsx checks the callback first; keep that order).
- The AdminLoginModal password form renders only while `/api/auth/config/` reports `password_login_enabled` — never assume the endpoint exists; the backend may not register `/api/auth/login/`.
- NEVER read or store JWTs in the SPA. Do not add `Authorization` headers or localStorage token handling back; auth is HttpOnly cookies via `credentials: "include"`. `ProtectedRoute` probes `/api/auth/user/` instead of checking a client token, then requires `is_superuser` or a conference-manager grant for the current slug — an authenticated non-manager gets a no-access notice, not the admin UI.
- NEVER gate admin routes on "is authenticated" alone: authentication is not authorization. Use `canManageConference` (`utils/access.js`) with the pathname slug.
- Do not touch the `GLOBAL_API_PREFIXES` allowlist in `api.js` casually: a blanket slug prefix would 404 `/api/auth/*` and kill login/refresh; dropping the scoping breaks every conference endpoint.
- Pass the bare `/api/...` path to `fetchWithAuth`, never a `buildApiUrl(...)` result: `fetchWithAuth` builds the URL itself. Dev's base is an absolute origin, so rebuilding is a no-op there, but a production path-prefix base (`apiBase: "/conference"`) used to produce `/<base>/<base>/api/...`, which the SPA server answers with 405 for PATCH (this broke tracking-link saves; `buildApiUrl` now short-circuits already-built `/api/` URLs and `api.test.js` pins it).
- Landing cards must stay plain anchors (see conventions); a `<Link>` would produce `/#/wsc2026/`-style URLs that the slug parser ignores.
- `reloadAppAtHomePage` (api.js) pokes `window.location.hash` precisely because of HashRouter — do not "modernize" it.
- Symptom of a broken prefix guard: `http://hosthttp://host/api/...` — check `startsWith('http')` guards in configuredFetch.js/api.js first.
- `buildMediaUrl` strips the configured API base path (derived from `API_BASE_URL`, e.g. `conference/`) from backend media paths before joining (api.js) — the backend builds them from `MEDIA_URL`, so they already carry `RELATIVE_URL_ROOT` and would otherwise double the prefix. Never hardcode a deployment name there; the prefix changes with `BASE_PATH`/`API_BASE`.
- `isRefreshing`/`failedQueue` module-level singletons in api.js are a deliberate 401 refresh queue; naive cleanup breaks admin sessions mid-edit.
- Tests run via `CI=true npm test` (Vitest) across the Vitest suites, including `conferenceSlug.test.js`, `api.test.js` (cookie refresh + allowlist scoping), `programRefresh.test.js` (slug key), `registrationRequirements.test.js` (derived list per allowed-type/dates combination), `submissionForm.test.js` (validation with dates on/off), `Landing.test.jsx` (grouping + not-found banner), `Header.test.jsx` (nav emptiness gating), `Registration.test.jsx` / `RegistrationForm.test.jsx` / `SubmissionFields.test.jsx` (derived list render, payload omission when dates off, abstract hint states), `Tracking.test.jsx` (derived stay display, repair banner, payload omission), `EditSubmissionModal.test.jsx`, `EditParticipants.test.jsx` / `ParticipantsInfo.test.jsx` (Full conference / Same day stays), `EditWebInfoRegistration.test.jsx` (dates checkbox + live preview), `AdminPanel.test.jsx` (conference cue + cookie logout), `AdminLoginModal.test.jsx` (config-driven method rendering), `OAuthCallback.test.jsx` (code exchange + safe next), `ProtectedRoute.test.jsx` (JWT auth probe + capability gating), `EditWebInfoHome.test.jsx` (logistics + FormData PATCH, year never sent, photos only when selected, registration-owned fields excluded, People role-checkboxes → repeated `roles` FormData), `OrganisingCommittee.test.jsx` (role-filter fetch + payload tolerance), `HomeCard.test.jsx` (mailto link presence/absence), and `Venue.test.jsx` / `EditWebInfoVenue.test.jsx` (venue photo render + multipart upload). Mocking pattern: vi.mock on `utils/api` (fetchWithAuth) + globalThis.fetch; localStorage/location mocked inline; jsdom environment + jest-dom matchers wired in vite.config.mjs test.setupFiles. Tests keep using `src/testUtils/reactRouterDomStub.jsx` via the vitest `react-router-dom` test alias (not real router rendering) — extend the stub when a test needs more router surface. When a test needs a form submit on an uncontrolled form, dispatch `fireEvent.submit`, not a button click — jsdom blocks native HTML5 validation before React's custom validators run. Tests that depend on the slug re-init the module (`initConferenceSlug()`) after setting `window.location.pathname`.
