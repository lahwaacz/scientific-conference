# Deployment Guide for the Conference Management System

This document describes how the conference management system is deployed. It covers the container images, their runtime configuration, and the requirements the reverse proxy in front of them must fulfill. Administrative workflows are described separately in [admin_guide.md](./admin_guide.md).

## Container Images

The system consists of two deployables, coupled only through the REST API: the Django backend and the React frontend, both built as container images.

The frontend image is universal: it contains no deployment-specific values and works under any base path. It is configured at startup with the `BASE_PATH` environment variable (the URL prefix it is served under, for example `/conference`); the optional `API_BASE` variable overrides where API requests are sent and defaults to the same origin under the base path. The image entrypoint writes these values into `app-config.js`, which the app reads before its build-time values. The bundled nginx serves the app, its assets and the media volumes at any path depth, so the same image works at the root or under any other prefix without a rebuild. `BASE_PATH` and `API_BASE` are restricted to URL path/origin characters: the entrypoint exits instead of writing `app-config.js` if either value contains quotes, backslashes, angle brackets, whitespace or control characters.

The backend image runs gunicorn (WSGI) and expects its URL prefix through the `RELATIVE_URL_ROOT` environment variable (for example `conference/`); every route, the static URL, the media URL and the cookie paths are derived from it. It never serves static or media files itself. At startup it collects the static files of Django and its apps into `DJANGO_STATIC_ROOT` (for example `/data/static`), and media uploads go to `DJANGO_MEDIA_ROOT` (for example `/data/media`) — both volumes are served externally by the frontend container, the static files under the `back-static/` prefix (set `DJANGO_STATIC_URL` to `<root>/back-static/`).

The backend container runs as a non-root user (uid and gid 1000). Every volume it writes to — `DJANGO_STATIC_ROOT`, `DJANGO_MEDIA_ROOT` and the SQLite database at `DJANGO_DB_PATH` — must be writable by that user (for a host bind mount, `chown 1000:1000` the directory).

The backend also requires `DJANGO_SECRET_KEY` — the key that signs sessions and JWTs — in its environment, for example from a Kubernetes Secret. The image contains no default value: if the variable is missing, the container exits at startup instead of signing tokens with a publicly known key. `DJANGO_DEBUG` defaults to `False` and should only be enabled for debugging.

## Admin Login Configuration

Administrators sign in to the conference admin panel and to the Django administration with their university GitLab account. Username and password sign-in exists as a fallback and can be switched off per deployment. The backend selects the offered methods at startup from these environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `AUTH_PASSWORD_LOGIN_ENABLED` | `True` | Registers `/api/auth/login/` and shows the password forms in the SPA and on the Django administration sign-in page. Set to `False` to remove password sign-in everywhere. |
| `AUTH_GITLAB_LOGIN_ENABLED` | `True` | Enables the GitLab sign-in routes. Only takes effect when `GITLAB_CLIENT_ID` and `GITLAB_CLIENT_SECRET` are set; set to `False` to force GitLab off even when credentials are present. |
| `GITLAB_URL` | `https://gitlab.fjfi.cvut.cz` | The GitLab instance used for sign-in. |
| `GITLAB_CLIENT_ID` | (empty) | Client ID of the OAuth application registered in GitLab. |
| `GITLAB_CLIENT_SECRET` | (empty) | Client secret of the OAuth application; store it in the backend secret store next to `DJANGO_SECRET_KEY`. |
| `GITLAB_OAUTH_CALLBACK_URL` | (empty) | The SPA OAuth callback URL, for example `https://mmg-webapps.fjfi.cvut.cz/conference/oauth/callback`. Required when GitLab sign-in is enabled. |

At least one login method must be enabled: with both disabled the backend refuses to start, so a misconfigured deployment fails fast instead of locking every administrator out. Disabling a method is authoritative end to end: with `AUTH_PASSWORD_LOGIN_ENABLED=False` the allauth password backend is blocked too (the Django administration login form cannot authenticate with a password), and with `AUTH_GITLAB_LOGIN_ENABLED=False` the allauth GitLab provider routes return 404 even if credentials remain configured.

### GitLab Application Registration

Register one OAuth application in the university GitLab (`GITLAB_URL`, by default `https://gitlab.fjfi.cvut.cz`):

- Scope: `read_user` — the only scope the backend requests.
- Type: confidential client — the client secret never leaves the backend.
- Redirect URIs, exactly these (one per line; no wildcards, no trailing-slash mismatch):

```
https://mmg-webapps.fjfi.cvut.cz/conference/oauth/callback
https://mmg-webapps.fjfi.cvut.cz/conference/api/auth/allauth/gitlab/login/callback/
http://localhost:3000/oauth/callback
http://localhost:8000/api/auth/allauth/gitlab/login/callback/
```

The first URI of each pair serves the conference admin panel sign-in: it must equal `GITLAB_OAUTH_CALLBACK_URL`, because the backend sends it to GitLab as the redirect URI and GitLab rejects mismatches. The second URI serves the Django administration sign-in page (the allauth callback). The `localhost` entries are for local development. Copy the application's client ID and secret into the backend environment; the secret belongs in the backend secret store.

### How the Sign-In Works

Two administrative interfaces exist, and one GitLab sign-in opens both:

- The conference admin panel (the React application) authenticates with HttpOnly JWT cookies issued by the backend.
- The Django administration (used for creating conferences and similar tasks) authenticates with a browser session.

The admin panel flow: the login window asks the backend which methods are enabled (`GET /api/auth/config/`). For GitLab it fetches the authorization URL from `GET /api/auth/gitlab/authorize/?next=<slug>`, redirects the browser to GitLab, and GitLab redirects back to `<root>/oauth/callback` with an authorization code and state in the query string. The SPA exchanges the code at `POST /api/auth/gitlab/` and receives the user and the address of the conference admin panel; the response sets HttpOnly `conference-jwt-access` and `conference-jwt-refresh` cookies instead of returning tokens. The authorize response also sets a 10-minute HttpOnly nonce cookie; the code exchange verifies and consumes it, tying the sign-in to the browser that started it. The exchange also creates a Django session, so the Django administration at `<root>admin/` works in the same browser without signing in again. Conversely, signing in through the Django administration issues the same JWT cookies, so the website admin panel recognizes that session. Opening the Django administration directly redirects anonymous visitors to its own sign-in page, which offers the same methods.

Password sign-in (`POST /api/auth/login/`) sets the same HttpOnly cookies. When it is disabled, the route is not registered at all and both sign-in forms hide it.

Logout from the admin panel calls `POST /api/auth/logout/` with cookies only: the request must carry a valid access cookie, the backend reads and blacklists the refresh cookie, clears both JWT cookies and flushes the Django session. Logout from the Django administration clears and blacklists the JWT cookies too, so either sign-out ends both sessions. The SPA has no tokens to clear. The JWT cookies are HttpOnly and SameSite=Lax, scoped to the deployment subpath, and are Secure whenever `DJANGO_DEBUG` is false; the SPA sends them with `credentials: "include"`. Cookie-authenticated unsafe requests must also send `X-CSRFToken`, which the SPA reads from the non-HttpOnly `csrftoken` cookie. Keep SameSite at `Lax` or `Strict`; do not set it to `None` without adding explicit CSRF tokens.

No application-level login throttle is configured. Rate-limit both `/api/auth/...` sign-in paths and `<root>admin/` at the reverse proxy or WAF, keyed on the real client address. Refresh-token rotation writes rows to the blacklist table, so schedule `python manage.py flushexpiredtokens` periodically (for example daily).

### Authorizing Administrators

Sign-in only proves identity. Conference access is granted per conference through `ConferenceManagers` rows: a superuser adds the user account to a conference under **Conference managers** in the Django administration. That row allows the person to manage that one conference; it grants nothing on another conference. Superusers administer every conference. GitLab groups or projects are never consulted, and accounts are never connected by matching e-mail addresses.

`is_staff` no longer grants access to any conference. It remains only the Django-administration entry flag, and the Django administration itself is superuser-only for conference data; administrators work in the conference admin panel. A first GitLab sign-in creates a user account with no manager grants.

Non-superusers must hold no Django model permissions. In particular, `auth.change_user` would let a staff user promote themselves to superuser; conference managers do not need any Django-administration permission because they work in the conference admin panel.

An existing user whose first GitLab sign-in created a separate new account can be linked back with the management command, run in the backend container:

```bash
uv run python manage.py link_gitlab_account <gitlab-username> <local-username> [--delete-orphan]
```

The command reassigns the GitLab social account to the local user and never modifies `is_staff` or conference manager grants. `--delete-orphan` additionally deletes the account created by the first GitLab sign-in, unless a `Person` or a participant submission still references it (the command keeps the account and prints a warning in that case). The same reassignment can be done by hand in the Django administration under **Social accounts**.

### Upgrading to Per-Conference Authorization

The per-conference access model (migration `0039`) replaces the global `is_staff` rule with superusers plus `ConferenceManagers` rows. There is no automatic backfill: non-superuser staff lose conference access at deploy until a superuser grants conference-manager rows.

1. Before deploying, verify that at least one superuser account exists (`python manage.py shell -c "from django.contrib.auth import get_user_model; print(get_user_model().objects.filter(is_superuser=True).count())"`).
2. Run `python manage.py migrate` before starting the new backend. Old code ignores the new table; new code queries it on every scoped request.
3. Deploy the backend, then the frontend. The frontend reads `managed_conferences` from `/api/auth/user/`; deploying it after the backend avoids the missing-field window.
4. Sign in as a superuser and create the **Conference managers** for the existing administrators.
5. Verify that each administrator can open the admin panel of their conference and is refused on the others.

Rollback reverses the order: deploy the previous code first, then roll back the migration (the rollback drops the grant rows).

### Rollout Order

Password sign-in remains usable for testing and demo deployments and as a break-glass path. When moving a deployment to GitLab-only sign-in:

1. Deploy with both methods enabled (`AUTH_PASSWORD_LOGIN_ENABLED=True`, GitLab credentials set, `GITLAB_OAUTH_CALLBACK_URL` configured).
2. Have every administrator sign in with GitLab once, and promote or link their accounts (see **Authorizing Administrators**).
3. Verify each administrator can reach both the admin panel and the Django administration through GitLab.
4. Set `AUTH_PASSWORD_LOGIN_ENABLED=False` and restart the backend. The password route, the SPA password form, and the Django administration password form disappear.

If GitLab becomes unavailable, re-enable the variable and restart the backend to restore password sign-in; the passwords of existing local accounts keep working.

## Email and Notification Delivery

Participant confirmation e-mails — the message a participant receives after submitting through the public registration form, the confirmation sent after they edit their submission through the tracking link, and the publication confirmation — are written to a `Notification` row in the database. Every message is recorded on that row (status, attempts, next attempt time, last error), so nothing is lost when the mail server or the drain process is unavailable.

Delivery runs in one of two modes, selected with `NOTIFICATIONS_DELIVERY`:

- `outbox` (the production default, and the default whenever `DJANGO_DEBUG=False`) — the web process only writes the row; a long-running drain process sends it. This adds no mail latency to the request, and retries and the backlog live in the database.
- `inline` (the development default) — the row is written and the send is attempted after the database transaction commits, inside the request. This is convenient for local development and end-to-end tests because no drain process is needed, but it adds SMTP latency to the response and does not retry failed sends; failures stay `retrying` until a drain runs.

Neither mode needs Redis or a broker. The `outbox` mode needs one extra long-running process (the drain); `inline` needs none.

Conference managers can also send manual plain-text batches and resend pending or failed messages from the admin panel's Notification Centre; both use the same `Notification` outbox and follow `NOTIFICATIONS_DELIVERY`. These are bulk mail surfaces: no application-level throttle is configured (same convention as sign-in), so cover the manual-send and resend endpoints under `/api/<slug>/admin/notifications/` with reverse-proxy or WAF rate limiting. The `inline` mode sends a manual batch synchronously after commit, inside the request, which is convenient for development and small volumes but holds the request for every SMTP send; production deployments should use `outbox` with the drain process. No additional environment variables are needed.

### Long-Running Drain

Run the **same backend image** as a second, long-lived process; do not build a second image. Override the image entrypoint (`--entrypoint python`): the default entrypoint runs `collectstatic` and `migrate`, which belong to the web container.

```sh
docker run -d --restart unless-stopped \
  --env-file /srv/conference/backend.env \
  -v /srv/conference/data:/data \
  --entrypoint python ghcr.io/<org>/scientific-conference-backend:latest \
  manage.py send_pending_notifications --loop --interval 60 \
  --limit 500 --max-seconds 50
```

The process drains due rows, sleeps `interval` seconds, and repeats. `--max-seconds` stops a batch before the next send once its budget is spent (a single send can still outlast it), and `--limit` bounds a batch by count. Stopping it with SIGTERM or Ctrl-C is safe: unclaimed queued rows remain `pending` or `retrying`, and a row caught in `sending` is reclaimed after its two-minute lease.

On Kubernetes, the same command as a Deployment (no Service and no port):

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: conference-drain
spec:
  replicas: 1
  strategy:
    type: Recreate
  selector:
    matchLabels: { app: conference-drain }
  template:
    metadata:
      labels: { app: conference-drain }
    spec:
      terminationGracePeriodSeconds: 30
      containers:
        - name: drain
          image: ghcr.io/<org>/scientific-conference-backend:latest
          command: ["python", "manage.py", "send_pending_notifications",
                    "--loop", "--interval", "60", "--limit", "500",
                    "--max-seconds", "50"]
          env:
            - name: DJANGO_DB_PATH
              value: /data/db.sqlite3
          envFrom: [{ secretRef: { name: conference-backend-env } }]
          volumeMounts:
            - name: data
              mountPath: /data
      volumes:
        - name: data
          persistentVolumeClaim:
            claimName: conference-data
```

Mount the same SQLite volume the web Deployment uses at `DJANGO_DB_PATH` (shown as `/data`); without it the process opens a container-local database and never sees the web process's rows. WAL needs local storage, so keep this pod on the web pod's node (`nodeAffinity`, or a `hostPath` volume) rather than mounting a network filesystem. Run one replica: the claim keeps one owner per active lease, but a send that outlives its two-minute lease can be retried (delivery is at-least-once), and a single SQLite volume — plus `Recreate` on rollout — is the practical constraint.

A single pass remains available for debugging: `python manage.py send_pending_notifications` without `--loop`.

### SQLite Concurrency

The SQLite database file at `DJANGO_DB_PATH` must be on a local volume shared by the web container and the drain run. The backend enables WAL journaling and a 20-second busy timeout on every connection, so the web process and the drain can write at the same time. WAL is not reliable on some network filesystems, so keep the database file on local storage.

### Environment Variables

Django 6.1 configures mail through the `MAILERS` setting; the deployment only ever sets environment variables, never Django settings. `EMAIL_BACKEND` is not a Django setting here — it no longer exists once `MAILERS` is configured. `MAIL_BACKEND` is the environment variable that overrides the backend path.

| Variable | Default | Meaning |
|---|---|---|
| `NOTIFICATIONS_DELIVERY` | `inline` when `DJANGO_DEBUG=True`, otherwise `outbox` | Delivery mode: `outbox` (long-running drain) or `inline` (send inside the request). Only these two values are accepted; anything else stops the backend at startup. |
| `MAIL_BACKEND` | `django.core.mail.backends.console.EmailBackend` when `DJANGO_DEBUG=True`, otherwise `django.core.mail.backends.smtp.EmailBackend` | Mail backend path override. |
| `EMAIL_HOST` | `localhost` | SMTP server hostname. |
| `EMAIL_PORT` | `25` | SMTP server port. |
| `EMAIL_HOST_USER` | (empty) | SMTP username; passed to the backend only when set. |
| `EMAIL_HOST_PASSWORD` | (empty) | SMTP password; passed to the backend only when set. |
| `EMAIL_USE_TLS` | `False` | Enable STARTTLS for the SMTP connection. There is no implicit-SSL mode; use the STARTTLS port (typically 25 or 587), not 465. |
| `EMAIL_TIMEOUT` | `10` | SMTP timeout in seconds. |
| `DEFAULT_FROM_EMAIL` | `noreply@conference.local` | Sender address of every outgoing message. |
| `PUBLIC_BASE_URL` | `http://localhost:3000/` | Public SPA root **including** the deployment subpath (for example `https://mmg-webapps.fjfi.cvut.cz/conference/`); used to build the tracking link inside e-mails. |

In production, set `PUBLIC_BASE_URL` to the public SPA root **including** the deployment subpath — `https://mmg-webapps.fjfi.cvut.cz/conference/` in the reference deployment — or the tracking links inside e-mails point at the wrong address.

The backend image ships the `certifi` CA bundle and exports `SSL_CERT_FILE=/app/certifi.pem`; SMTP STARTTLS therefore verifies public certificate chains without a system `ca-certificates` package. To trust a private SMTP CA, override `SSL_CERT_FILE` with a readable PEM that contains the private root together with the public roots (concatenate it with the certifi bundle, or include both), mount it into **both** the web and drain containers, and keep the same value in their environments. `EMAIL_USE_TLS` means STARTTLS only; there is no implicit-SSL setting, so point it at the STARTTLS port (typically 25 or 587) rather than the implicit-TLS port 465.

### Operations

If the drain process is down or the mail server is unavailable, submissions keep working: the web process still writes `Notification` rows, which stay `pending`. After fixing the problem, drain the backlog from the backend container:

```bash
python manage.py send_pending_notifications
```

The command accepts `--dry-run` (report what is due without sending), `--limit` (default `500`), `--max-seconds` (default `50`), and the long-running flags `--loop` and `--interval` (default `60`). It sends only rows that are `pending` or `retrying` and due; `sent`, `skipped`, and terminal `failed` rows are never touched automatically. Rows left in `sending` when a process dies are recovered by the lease: after two minutes the next pass returns them to `retrying`. It is safe to run repeatedly.

Each message gets three attempts in its initial delivery cycle. A failed attempt schedules the next one after 60 seconds, then 120 seconds; the third failure is terminal `failed` and waits for a manual resend from the conference admin panel's Notification Centre or the Django administration, which grants one further attempt (see the admin guide). A quick health check is the History tab of the Notification Centre in the conference admin panel (managers and superusers) or the Django administration's Notifications page (superusers only).

A message can be delivered twice if the process dies after the mail server accepted it but before the `sent` state was stored: the lease lets the next pass send it again. Delivery is at-least-once, not exactly-once.

### Rollback

Stopping the drain loses nothing: unsent rows remain in SQLite and are sent by the next start. Rolling back the image requires restoring the pre-migration database backup, as with any migration, because `Notification` arrived with a migration.

### The Publish E-mail

The publish e-mail (`core/signals.py`) is a `Notification` row (`kind=submission_published`, participant only) created when a submission transitions to `approved`; no organizer copy is created. It follows `NOTIFICATIONS_DELIVERY` and the same retry and resend rules as the other notifications, and every transition to `approved` creates a new row (including re-publication after an edit). Publishing no longer depends on the mail server: an SMTP outage leaves the row `pending` or `retrying` instead of failing the publish action.

## Upgrades and Backups

The backend entrypoint applies `manage.py migrate` every time the container starts. A new image therefore upgrades the database automatically, and an older image started against an already-upgraded database can fail: migrations may remove tables or columns that the old code still queries.

Always back up the SQLite database before deploying an image that contains new migrations. With the container stopped, copy the file at `DJANGO_DB_PATH`; a consistent copy can also be taken while it runs with `sqlite3 <db> ".backup <copy>"`. Migration `0031` merges the conference configuration into the `Conference` row and is irreversible — its reverse migration raises an error by design. Rolling back to an older image therefore means restoring the backup, not reversing the migration.

The GitLab sign-in adds the django-allauth and `django.contrib.sites` tables. Their migrations are additive (new tables only), run automatically at container start like every other migration, and do not touch existing conference data. Back up the database before deploying the image that introduces them, as with any image carrying new migrations; rolling back means restoring that backup (or the previous image) as usual.

## Reverse Proxy Requirements

For the per-conference addresses to work, the reverse proxy in front of the deployment must serve the frontend entry page for every path under the application root that is not a real file. Requests to `api/`, `admin/`, and `media/` under the root must keep being routed to the backend as they are today. Every other path, especially `<root>/<slug>/`, must return the frontend `index.html`, which then opens the conference named in the address.

Example nginx rule for a subpath deployment:

```nginx
location /conference/ {
    try_files $uri /conference/index.html;
}
```

Existing files (styles, scripts, images) are found first; everything else falls back to the entry page. Backend locations such as `location /conference/api/` are longer prefixes and keep precedence automatically. Without this fallback, the landing page keeps working, but every conference address such as `<root>/wsc2026/` returns an error instead of the conference website.

### GitLab Sign-In Routes

The GitLab sign-in adds one path that must reach the frontend: `<root>/oauth/callback`. GitLab redirects there with the authorization code and state in the query string (`GET <root>/oauth/callback?code=…&state=…`). The proxy must:

- serve the frontend `index.html` for this path (the SPA reads the query parameters and exchanges the code),
- pass the query string through unchanged, and
- not rewrite the path in any way (no trailing-slash redirect, no hostname canonicalization), because the redirect URI is registered in GitLab exactly and a mismatch makes GitLab reject the sign-in.

With the `try_files` rule above this works out of the box, as long as no other rule captures `oauth/` first. `/conference/api/auth/...` keeps routing to the backend through the existing `api/` rule.

The proxy must preserve the `Host` header and pass the original protocol in `X-Forwarded-Proto`. Set `DJANGO_USE_HTTPS=True` in production: the backend then trusts `X-Forwarded-Proto`, marks its cookies secure, and the sign-in pages generate HTTPS redirect URLs. `DJANGO_ALLOWED_HOSTS` must include the deployment host (`mmg-webapps.fjfi.cvut.cz`), and `DJANGO_CSRF_TRUSTED_ORIGINS` must include the site origin (`https://mmg-webapps.fjfi.cvut.cz`), or the Django administration sign-in form rejects the sign-in.

## Deployment

The application is deployed at `https://mmg-webapps.fjfi.cvut.cz/conference/`: the root shows the landing page, and each conference is available at its own address under the root, for example `https://mmg-webapps.fjfi.cvut.cz/conference/wsc2026/`. The legacy `/conference-demo/` prefix permanently redirects to `/conference/`.
