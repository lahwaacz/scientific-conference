#!/usr/bin/env bash
# Capture full-page screenshots of the landing page and all public frontend
# routes of the seeded conference for visual regression comparison. Output is
# gitignored; re-run to regenerate.
#
# Usage: bash scripts/capture-screenshots.sh
#        bash scripts/capture-screenshots.sh --backend-port 8001
#        bash scripts/capture-screenshots.sh --backend-port 8001 --frontend-port 3742
#        bash scripts/capture-screenshots.sh --help
#
# Reproducibility contract:
#   - backend: throwaway SQLite DB (mktemp), freshly migrated + loaddata the
#     demo fixtures -- never the local dev db.sqlite3
#   - frontend: production build against that backend, served statically
#   - built with VITE_BASE_PATH=/ so asset URLs are absolute at the root
#     and resolve at any page depth under python3 -m http.server
#   - build/wsc2026/index.html SPA-fallback shim: python http.server has
#     no SPA fallback, so the shim serves the app at /wsc2026/ (assets
#     still resolve because the base is /)
#   - browser: system chromium via @playwright/cli, 1440x900, reduced motion
#   - same tree + same fixture == comparable pixels
#
# URL anatomy: the landing capture is the root path "/"; conference captures
# run under /<slug>/#<hash-route> (slug-scoped app; default wsc2026, except
# registration which uses an upcoming slug), and the backend readiness check
# uses the scoped API /api/wsc2026/conference-info/.
#
# Known nondeterminism: venue.png embeds an external Google Maps iframe
# whose tiles vary run-to-run; every other capture is byte-stable.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
FRONTEND="$ROOT/frontend"
OUT="$ROOT/screenshots"
usage() {
  echo "usage: $0 [--backend-port N] [--frontend-port N]"
}

die() {
  echo "ERROR: $*" >&2
  exit 1
}

BACKEND_PORT=8000
FRONTEND_PORT=3741
# registration.png must show the open form: the demo conference wsc2026 has
# ended (its page renders the "closed" notice), so capture an upcoming
# conference whose registration window is open.
REGISTRATION_SLUG=sscp2027
while [[ $# -gt 0 ]]; do
  case "$1" in
    --backend-port)
      [[ $# -ge 2 && "$2" =~ ^[0-9]+$ ]] || die "--backend-port needs a numeric value"
      BACKEND_PORT="$2"; shift 2 ;;
    --frontend-port)
      [[ $# -ge 2 && "$2" =~ ^[0-9]+$ ]] || die "--frontend-port needs a numeric value"
      FRONTEND_PORT="$2"; shift 2 ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      usage >&2; die "unknown argument: $1" ;;
  esac
done
PWCLI="npx -y @playwright/cli@0.1.22"

# --- pre-flight: the ports must be free, or the captures would silently run
# against a foreign server (seen in the wild: an orphan dev server without
# this script's CORS env poisoned the whole baseline with spinners).
port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
port_open "$BACKEND_PORT" && die "port $BACKEND_PORT is already in use (pass --backend-port to override)"
port_open "$FRONTEND_PORT" && die "port $FRONTEND_PORT is already in use (pass --frontend-port to override)"

# --- throwaway database: never touch the local dev db.sqlite3. A stale dev
# DB seeded before the Organizer/OrganizingCommittee -> Person refactor made
# migrate fold those old rows into Person and loaddata append a second copy,
# doubling every person. A fresh temp DB per run keeps captures reproducible.
DB_FILE="$(mktemp "${TMPDIR:-/tmp}/conference-screens-XXXXXX.sqlite3")"
export DJANGO_DB_PATH="$DB_FILE"

# --- background servers get their own process groups so cleanup kills the
# whole tree (uv spawns python; a bare `kill $PID` only hits the subshell).
set -m
cleanup() {
  [[ -n "${BACKEND_PID:-}" ]] && kill -- "-$BACKEND_PID" 2>/dev/null || true
  [[ -n "${FRONTEND_PID:-}" ]] && kill -- "-$FRONTEND_PID" 2>/dev/null || true
  $PWCLI kill-all >/dev/null 2>&1 || true
  [[ -n "${DB_FILE:-}" ]] && rm -f "$DB_FILE" || true
  [[ -n "${COOKIE_JAR:-}" ]] && rm -f "$COOKIE_JAR" || true
  [[ -n "${STATE_FILE:-}" ]] && rm -f "$STATE_FILE" || true
}
trap cleanup EXIT

# --- backend: migrate + seed + runserver ------------------------------------
(cd "$BACKEND" && uv run python manage.py migrate --run-syncdb --noinput)
(cd "$BACKEND" && uv run python manage.py loaddata conferences.json participants.json program.json)

# --- demo sponsors: the fixtures predate the Sponsors feature, so seed two
# text-only rows to exercise the homepage section and the admin editor.
(cd "$BACKEND" && uv run python manage.py shell -c \
  "from core.models import Conference, Sponsor; \
   c = Conference.objects.get(slug='wsc2026'); \
   Sponsor.objects.get_or_create(conference=c, name='CTU FNSPE', defaults={'url': 'https://www.cvut.cz', 'order': 0}); \
   Sponsor.objects.get_or_create(conference=c, name='Conference Partner', defaults={'order': 1})")

# --- demo tracking token: the fixtures seed wsc2026 submissions and the
# token is auto-generated, so resolve it from the DB to capture the public
# tracking page below. tail strips Django 5.2's shell auto-import notice
# ("N objects imported automatically"), which is printed on stdout. Fail
# loudly if the seeding yielded nothing usable.
TRACKING_TOKEN=$(cd "$BACKEND" && uv run python manage.py shell -c \
  "from core.models import ParticipantSubmission; \
   print(ParticipantSubmission.objects.filter(conference__slug='wsc2026').order_by('pk').first().tracking_token)" \
  | tail -n 1)
[[ -n "$TRACKING_TOKEN" ]] || die "no tracking token resolved from seeded wsc2026 submissions"
(cd "$BACKEND" && DJANGO_ALLOWED_HOSTS=localhost \
  DJANGO_CSRF_TRUSTED_ORIGINS="http://localhost:$FRONTEND_PORT" \
  uv run python manage.py runserver "$BACKEND_PORT" \
    >/dev/null 2>&1) &
BACKEND_PID=$!

# --- frontend: production build + static serve ------------------------------
(cd "$FRONTEND" && \
  VITE_BACKEND_API_BASE_URL="http://localhost:$BACKEND_PORT" \
  VITE_BASE_PATH=/ \
  npm run build >/dev/null)
# python http.server has no SPA fallback; shim every slug the script visits
# (assets resolve because base is /).
for slug in wsc2026 "$REGISTRATION_SLUG"; do
  mkdir -p "$FRONTEND/build/$slug"
  cp "$FRONTEND/build/index.html" "$FRONTEND/build/$slug/index.html"
done
python3 -m http.server "$FRONTEND_PORT" -d "$FRONTEND/build" \
  >/dev/null 2>&1 &
FRONTEND_PID=$!
set +m

# --- wait for both servers ---------------------------------------------------
# The liveness checks matter: a server that dies (bad port, failed bind)
# must abort the run instead of letting the readiness curl hit some other
# process that happens to listen there.
for _ in $(seq 1 60); do
  backend_up=false; frontend_up=false
  curl -sf "http://localhost:$BACKEND_PORT/api/wsc2026/conference-info/" \
    >/dev/null 2>&1 && backend_up=true
  curl -sf "http://localhost:$FRONTEND_PORT/" >/dev/null 2>&1 \
    && frontend_up=true
  $backend_up && $frontend_up && break
  kill -0 "$BACKEND_PID" 2>/dev/null || die "backend server exited before becoming ready"
  kill -0 "$FRONTEND_PID" 2>/dev/null || die "frontend server exited before becoming ready"
  sleep 1
done
$backend_up || die "backend on :$BACKEND_PORT never became ready"
$frontend_up || die "frontend on :$FRONTEND_PORT never became ready"

# --- CORS contract: the browser on :$FRONTEND_PORT must be allowed to read
# the API, or every in-page fetch silently fails and all captures degrade
# to spinners and fallbacks (byte-stable, but wrong).
curl -si "http://localhost:$BACKEND_PORT/api/conferences/" \
  -H "Origin: http://localhost:$FRONTEND_PORT" \
  | grep -qi "^access-control-allow-origin:" \
  || die "backend does not send CORS headers for http://localhost:$FRONTEND_PORT"

# --- captures ----------------------------------------------------------------
mkdir -p "$OUT"
$PWCLI open "http://localhost:$FRONTEND_PORT/" >/dev/null
$PWCLI resize 1440 900 >/dev/null
$PWCLI set-reduced-motion reduce >/dev/null

capture() { # $1 = label, $2 = hash route, $3 = slug (default wsc2026)
  local slug="${3:-wsc2026}"
  $PWCLI goto "http://localhost:$FRONTEND_PORT/$slug/#$2" >/dev/null
  sleep 2 # let data fetches settle
  $PWCLI screenshot --full-page --filename "$OUT/$1.png" >/dev/null
  echo "captured $1"
}

# Landing page: plain root path, no hash (the landing ignores hashes).
$PWCLI goto "http://localhost:$FRONTEND_PORT/" >/dev/null
sleep 2 # let data fetches settle
$PWCLI screenshot --full-page --filename "$OUT/landing.png" >/dev/null
echo "captured landing"

capture home      /
capture program   /program
capture abstracts /abstracts
capture participants /participants
capture registration /registration "$REGISTRATION_SLUG"
capture venue     /venue
capture accommodation /accommodation
capture hiking    /hiking
capture track     "/track/$TRACKING_TOKEN"

# --- admin captures (deterministic dev superuser, HttpOnly JWT cookies) ------
ADMIN_USER=screenshots
ADMIN_PASS=screenshots
(cd "$BACKEND" && uv run python manage.py shell -c \
  "from django.contrib.auth import get_user_model; from core.models import Conference, Notification, ParticipantSubmission; U=get_user_model(); \
   u=U.objects.filter(username='$ADMIN_USER').first() or U(username='$ADMIN_USER'); \
   u.is_staff=True; u.is_superuser=True; u.set_password('$ADMIN_PASS'); u.save(); \
   c=Conference.objects.get(slug='wsc2026'); s=ParticipantSubmission.objects.filter(conference=c).order_by('pk').first(); \
   Notification.objects.get_or_create(dedupe_key='screenshots-notification-detail', defaults={'conference': c, 'kind': 'manual', 'audience': 'participant', 'submission': s, 'recipient': s.email, 'subject': 'Details modal readability check', 'body': 'Dear participant,' + chr(10) + chr(10) + 'This is a representative plain-text notification body for visual regression.' + chr(10) + chr(10) + 'It has multiple paragraphs so the wider details dialog can be checked for comfortable line length and readability on desktop and mobile.', 'created_by': u})")

# Login never echoes tokens: it sets the HttpOnly conference-jwt-access and
# conference-jwt-refresh cookies (the SPA never reads or stores them). Capture
# those cookies from a curl jar and hand them to the browser as Playwright
# storage state so the SPA's credentialed API calls authenticate.
COOKIE_JAR=$(mktemp "${TMPDIR:-/tmp}/conference-cookies-XXXXXX.txt")
STATE_FILE=$(mktemp "${TMPDIR:-/tmp}/conference-state-XXXXXX.json")
chmod 600 "$COOKIE_JAR" "$STATE_FILE"
curl -sf -c "$COOKIE_JAR" -X POST "http://localhost:$BACKEND_PORT/api/auth/login/" \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"$ADMIN_USER\",\"password\":\"$ADMIN_PASS\"}" >/dev/null \
  || die "admin login failed (is password login enabled?)"

if ! python3 - "$COOKIE_JAR" "$STATE_FILE" <<'PY'
import json
import sys

jar_path, state_path = sys.argv[1], sys.argv[2]
cookies = []
with open(jar_path, encoding="utf-8") as jar:
    for raw in jar:
        line = raw.rstrip("\n")
        http_only = line.startswith("#HttpOnly_")
        if http_only:
            line = line[len("#HttpOnly_") :]
        elif not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 7:
            continue
        domain, _include_subdomains, path, secure, expires, name, value = fields
        expires = int(expires)
        cookies.append(
            {
                "name": name,
                "value": value,
                "domain": domain,
                "path": path,
                "expires": expires if expires > 0 else -1,
                "httpOnly": http_only,
                "secure": secure.upper() == "TRUE",
                "sameSite": "Lax",
            }
        )

names = {cookie["name"] for cookie in cookies}
if not {"conference-jwt-access", "conference-jwt-refresh"} <= names:
    sys.exit(1)
with open(state_path, "w", encoding="utf-8") as state:
    json.dump({"cookies": cookies, "origins": []}, state)
PY
then
  die "admin login did not set the conference JWT cookies"
fi

$PWCLI state-load "$STATE_FILE" >/dev/null

capture admin-panel            /admin-panel
capture admin-participants     /admin-panel/participants-info
capture admin-edit-participants /admin-panel/edit-participants
capture admin-notifications    /admin-panel/notifications

# Open the seeded Notification details modal at desktop and mobile widths.
$PWCLI goto "http://localhost:$FRONTEND_PORT/wsc2026/#/admin-panel/notifications" >/dev/null
$PWCLI run-code 'async (page) => { await page.getByRole("tab", { name: "History" }).click(); await page.getByRole("button", { name: "Details" }).first().click(); await page.getByTestId("notification-body").waitFor(); }' >/dev/null
sleep 1
$PWCLI screenshot --filename "$OUT/admin-notification-detail.png" >/dev/null
echo "captured admin-notification-detail"
$PWCLI resize 390 844 >/dev/null
sleep 1
$PWCLI screenshot --filename "$OUT/admin-notification-detail-mobile.png" >/dev/null
echo "captured admin-notification-detail-mobile"
$PWCLI resize 1440 900 >/dev/null

capture admin-edit-program     /admin-panel/edit-program
capture admin-program-info     /admin-panel/edit-program/info
capture admin-web-info         /admin-panel/edit-web-info
capture admin-web-info-home    /admin-panel/edit-web-info/home
capture admin-web-info-registration /admin-panel/edit-web-info/registration
capture admin-web-info-sponsors /admin-panel/edit-web-info/sponsors
capture admin-web-info-venue  /admin-panel/edit-web-info/venue
capture admin-web-info-accommodation /admin-panel/edit-web-info/accommodation
capture admin-web-info-hiking  /admin-panel/edit-web-info/hiking
capture admin-web-info-footer  /admin-panel/edit-web-info/footer

# --- identical-PNG guard: landing must differ from every other capture ------
# Catches the failure mode where the slug path or shim is broken and every
# capture silently renders the landing page instead.
for png in "$OUT"/*.png; do
  label="$(basename "$png" .png)"
  if [ "$label" = "landing" ]; then
    continue
  fi
  if cmp -s "$OUT/landing.png" "$png"; then
    echo "ERROR: $label.png is byte-identical to landing.png" >&2
    exit 1
  fi
done

# --- admin-session guard: an unauthenticated /admin-panel redirects to the
# conference home, so failed cookie injection makes every admin capture a
# byte-identical duplicate of home.png.
for png in "$OUT"/admin-*.png; do
  if cmp -s "$OUT/home.png" "$png"; then
    echo "ERROR: $(basename "$png") is identical to home.png (admin login failed)" >&2
    exit 1
  fi
done

$PWCLI kill-all >/dev/null 2>&1 || true
echo "done: $OUT"
