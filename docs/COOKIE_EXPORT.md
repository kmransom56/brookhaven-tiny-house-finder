# Manual Cookie Export for Consumer Portals

Realtor.com, Zillow, LoopNet, Crexi, Trulia, and Homes.com often block headless
scrapers unless the browser session carries cookies from a logged-in or
human-verified visit. This project imports cookies into Camofox before scraping.

## Free approach (no paid proxy)

**You cannot replicate Decodo’s global residential IP pool for free.** What you
*can* do on a home machine is the same thing paid proxies solve for datacenter
scrapers: egress from a **residential ISP IP** plus a **human-verified session**.

### Why local Camofox already uses a residential IP

When Camofox runs on your home PC (`localhost:9377`) and `camofox.service` has
**no** `PROXY_*` environment variables, browser traffic exits through your home
internet connection — Comcast, AT&T, Google Fiber, etc. That is a residential
IP. Paid services like Decodo matter when:

- Scraping from a **VPS/datacenter** (AWS, Hetzner, etc.) where IPs are flagged
- You need **IP rotation at scale** (many concurrent sessions, geo spread)
- Your home IP gets **rate-limited or burned** after heavy automated use

For single-user, low-volume scraping from home, **home IP + cookies + slow
requests** is the free equivalent.

Verify egress:

```bash
./scripts/verify-camofox-ip.sh
```

Expected: `Host curl IP` and `Camofox browser IP` are identical.

### Free workflow (recommended) — Camofox login helper

1. **Camofox local, no proxy** — do not set `PROXY_*` on `camofox.service`.
2. **Verify home IP egress:**

   ```bash
   ./scripts/verify-camofox-ip.sh
   ```

3. **One interactive login per portal** — opens a Camofox tab (view via noVNC):

   ```bash
   ./scripts/camofox-login-helper.py realtor
   ./scripts/camofox-login-helper.py zillow_brookhaven
   ```

   Shell wrapper (same behavior):

   ```bash
   ./scripts/camofox-login-helper.sh realtor
   ```

   Realtor + Zillow together:

   ```bash
   ./scripts/export-all-cookies.sh
   ```

   All consumer portals:

   ```bash
   ./scripts/camofox-login-helper.py --all
   ```

   List supported keys:

   ```bash
   ./scripts/camofox-login-helper.py --list
   ```

4. **What you do interactively:**
   - Script opens Camofox to the portal search URL (`platform_registry` URLs).
   - Open noVNC: `http://localhost:6080/vnc.html?autoconnect=true` if needed.
   - Complete CAPTCHA / sign in / browse to a listings page in the Camofox window.
   - Press **Enter** in the terminal when done.
   - Script closes the Camofox session (persistence plugin writes
     `~/.camofox/profiles/<hash>/storage-state.json`), exports cookies to
     `~/.camofox/cookies/{platform}.json`, and validates count + domains.

   Re-export from an existing profile without opening a new tab:

   ```bash
   ./scripts/camofox-login-helper.py --export-only realtor
   ```

5. **Cookies persist** at `~/.camofox/cookies/{platform}.json` and are imported
   into Camofox sessions automatically on scrape (`POST /sessions/:userId/cookies`).
6. **Re-run the helper** when cookies expire or you see bot walls.
7. **Scrape slowly** — consumer portals use 8s delays, burst=1, and sequential
   platform order by default (`CONSUMER_PORTAL_REQUEST_DELAY=8.0` in `.env`).
8. **Prefer low-bot sources** when consumer portals fail:
   - `dekalb_tax_sale`, `dekalb_surplus_property` (government distressed)
   - Brookhaven/DeKalb ArcGIS enrichment (no bot wall)
   - `landsearch`, `land_com`, `landandfarm` (lighter protection than Zillow)

### What does NOT work well for free

| Approach | Why skip it |
|----------|-------------|
| **Tor exit nodes** | Known datacenter/Tor ASNs; blocked by Realtor, Zillow, Akamai |
| **Public free proxy lists** | Dead, malicious, datacenter IPs, CAPTCHA loops |
| **VPN to “residential” without login** | Still need session cookies; IP alone is insufficient |
| **Headless without cookies** | Fails Kasada/PerimeterX even on home IP |

### When you might still want a paid proxy

- Running the scraper on a **remote server** 24/7
- **Many parallel** consumer-portal sessions
- Home IP already **blocked** after prior automation

Document provider URL in `.env` for reference only; configure `PROXY_*` on the
Camofox server unit, not in this app per-request.

---

## Playwright automated login (alternative)

Use the interactive Playwright flow to sign in once and save cookies automatically.
This launches a separate Chromium window (not Camofox noVNC).

### Quick start (Playwright CLI)

```bash
cd /home/keith/brookhaven-tiny-house-finder
python cli.py cookies login --platform realtor
python cli.py cookies login --platform list
```

### Prerequisites

```bash
cd /home/keith/brookhaven-tiny-house-finder
source .venv/bin/activate
uv pip install playwright
playwright install chromium
```

- Camofox running locally (`http://localhost:9377`, `camofox.service`)
- `CAMOFOX_ENABLED=true` in the project `.env`
- A graphical session (headed browser) for CAPTCHA completion

### Harvest cookies for one portal

```bash
python cli.py cookies login --platform realtor
```

Supported `--platform` values: `realtor`, `zillow_brookhaven`, `zillow_dekalb`,
`loopnet`, `loopnet_commercial`, `crexi`, `trulia`, `homes_com`.

List all keys:

```bash
python cli.py cookies login --platform list
```

Harvest every consumer portal in sequence:

```bash
python cli.py cookies login --all
```

Options:

- `--timeout 600` — wait longer for manual login/CAPTCHA (default 300s)
- `--headless` — not recommended for bot-protected sites
- `--no-camofox` — only write JSON files, skip Camofox session import

Cookies are written to `CAMOFOX_COOKIE_DIR/{platform}.json` (default
`~/.camofox/cookies/`) and pushed to the matching Camofox session when enabled.

### Optional credential auto-fill

Set per-portal env vars before running login (operator still submits CAPTCHA/forms):

```env
PORTAL_LOGIN_EMAIL_REALTOR=you@example.com
PORTAL_LOGIN_PASSWORD_REALTOR=your-password
PORTAL_LOGIN_EMAIL_ZILLOW_BROOKHAVEN=you@example.com
PORTAL_LOGIN_PASSWORD_ZILLOW_BROOKHAVEN=your-password
```

Playwright reuses a persistent profile under `~/.camofox/profiles/{platform}/`.

Verify cookie files load:

```bash
python - <<'PY'
from app.scrapers.cookie_loader import load_cookies_from_file, resolve_camofox_cookie_path
for key in ("realtor", "zillow_brookhaven"):
    path = resolve_camofox_cookie_path(key)
    if path and path.is_file():
        cookies = load_cookies_from_file(path)
        print(f"{key}: {len(cookies)} cookies from {path}")
    else:
        print(f"{key}: no cookie file")
PY
```

## Manual browser export (fallback)

If Playwright login is unavailable, export cookies manually:

## Prerequisites

- Camofox running locally (`http://localhost:9377`, `camofox.service`)
- `CAMOFOX_ENABLED=true` in the project `.env`
- Residential proxy **not required** when Camofox runs on your home machine (see
  [Free approach](#free-approach-no-paid-proxy))

## Export Cookies From Your Browser

1. Log in to the target site in a normal browser (Chrome/Firefox).
2. Complete any CAPTCHA or “verify you are human” prompts once.
3. Export cookies using one of these methods:

### Option A: Browser extension (recommended)

Install **Get cookies.txt LOCALLY** (Chrome/Firefox) or **Cookie-Editor**.

- Export as **Netscape** `.txt` or **JSON** (Playwright-compatible array).
- Save to e.g. `~/.camofox/cookies/realtor.json` or `realtor.txt`.

### Option B: Playwright / Camofox format JSON

Save a file containing either:

```json
[
  {
    "name": "session_id",
    "value": "...",
    "domain": ".realtor.com",
    "path": "/",
    "secure": true,
    "httpOnly": true,
    "sameSite": "Lax"
  }
]
```

or:

```json
{ "cookies": [ ... ] }
```

Each cookie must include `name`, `value`, and `domain`.

## Configure the Scraper

Global cookie file (all platforms):

```env
CAMOFOX_COOKIE_FILE=/home/you/.camofox/cookies/default.json
```

Per-platform override:

```env
CAMOFOX_COOKIE_FILE_REALTOR=/home/you/.camofox/cookies/realtor.json
CAMOFOX_COOKIE_FILE_ZILLOW_BROOKHAVEN=/home/you/.camofox/cookies/zillow.json
CAMOFOX_COOKIE_FILE_LOOPNET=/home/you/.camofox/cookies/loopnet.json
```

Or place files in a directory:

```env
CAMOFOX_COOKIE_DIR=/home/you/.camofox/cookies
# expects realtor.json, zillow_brookhaven.json, etc.
```

Consumer portal pacing (free home-IP mode defaults):

```env
CONSUMER_PORTAL_REQUEST_DELAY=8.0
CONSUMER_PORTAL_BURST_LIMIT=1
CONSUMER_PORTAL_SEQUENTIAL_SCRAPE=true
```

Persistent Camofox profiles (one browser context per platform):

```env
# Optional shared profile; otherwise each platform uses tiny-house-{platform_key}
# CAMOFOX_USER_ID=tiny-house-scraper
```

## Optional: Residential Proxy (Camofox Server)

Only needed for datacenter/VPS deployment or large-scale IP rotation — **not**
required when Camofox runs on your home PC with verified matching egress IP.

Proxy credentials are **not** passed from this app on each request. Configure them
on the Camofox systemd unit or environment:

```ini
# /etc/systemd/system/camofox.service.d/proxy.conf
[Service]
Environment=PROXY_STRATEGY=backconnect
Environment=PROXY_PROVIDER=decodo
Environment=PROXY_BACKCONNECT_HOST=gate.decodo.com
Environment=PROXY_BACKCONNECT_PORT=7000
Environment=PROXY_USERNAME=your_username
Environment=PROXY_PASSWORD=your_password
Environment=PROXY_COUNTRY=us
Environment=PROXY_STATE=georgia
```

Then:

```bash
sudo systemctl daemon-reload
sudo systemctl restart camofox.service
```

Document your provider URL in the project `.env` for reference:

```env
SCRAPER_PROXY_URL=http://user:pass@gate.example.com:7000
```

## Verify

Check IP egress:

```bash
./scripts/verify-camofox-ip.sh
```

Check scrape with cookies:

```bash
cd /home/keith/brookhaven-tiny-house-finder
source .venv/bin/activate
python - <<'PY'
import asyncio
from app.scrapers.portal_scrapers import build_adapter_for_platform
from app.scrapers.platform_registry import get_listing_platform

async def run(platform_key):
    config = get_listing_platform(platform_key)
    adapter = build_adapter_for_platform(config)
    count = 0
    async for _ in adapter.scrape_normalized({"max_pages": 1}):
        count += 1
    print(f"{platform_key}: {count} listings")
    if hasattr(adapter, "cleanup"):
        await adapter.cleanup()

asyncio.run(run("realtor"))
PY
```

If you still see CAPTCHA or “access denied” pages:

1. Re-run `./scripts/camofox-login-helper.sh <platform>` — partial cookie files
   (e.g. only 2 Kasada tokens) are not enough; you need a full logged-in session.
2. Confirm `./scripts/verify-camofox-ip.sh` shows home IP (proxy not required).
3. Scrape one consumer portal at a time with default slow pacing.
