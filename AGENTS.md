# AGENTS.md

## Cursor Cloud specific instructions

### Overview

This is a Python/FastAPI application: **Brookhaven Tiny House Lot Finder / Bungalow Court Analyzer**. It finds, scores, and analyzes real estate lots for tiny house construction in Brookhaven, GA. Uses SQLite (embedded, no separate DB process), ArcGIS integration, VA loan rules engine, and web scraping.

### Running the application

```bash
source .venv/bin/activate
uvicorn main:app --host 0.0.0.0 --port 8000 --log-level info
```

Do **not** use `python main.py` in dev — it enables `--reload` which triggers an infinite loop from the log file being written to the project directory. Use `uvicorn` directly without `--reload`.

- Frontend dashboard: `http://localhost:8000`
- Swagger API docs: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/api/v1/health`

### Running tests

```bash
source .venv/bin/activate
pytest tests/ --no-cov --timeout=60
```

One test file has a pre-existing issue and will error during collection:
- `tests/validation/test_security_fixes.py` — uses Pydantic v1 `field`/`config` parameters incompatible with Pydantic v2

As of the CI lint/test fixes in PR #17, these are resolved:
- `tests/validation/test_security_validation.py` had a Python syntax error (unterminated string literal) — fixed
- `tests/unit/test_web_scraping.py` tested the removed Realtor/Zillow scrapers (see below) — deleted
- `tests/integration/test_docker_integration.py` had an unrelated syntax error, and `test_api_endpoints.py` imported
  `conftest` helpers with a bad import path (`from conftest import ...` instead of `from tests.conftest import ...`) — both fixed

To run tests that reliably pass:
```bash
pytest tests/unit/test_arcgis_client.py tests/unit/test_rules_engine.py tests/unit/test_va_loan_calculations.py tests/integration/test_database_connectivity.py tests/integration/test_system_integration.py tests/scenarios/ --no-cov --timeout=60
```

### Lint checks

Per the root README/user rules, run in order: `black`, `flake8`, `py_compile`. See the root-level AGENTS.md user rules for exact commands. Existing code has pre-existing formatting issues.

### Listing data sources

- **RentCast** (free Developer plan, 50 API calls/month): set `RENTCAST_API_KEY` in `.env`. Default is **land-only** (`RENTCAST_PROPERTY_TYPES=Land`).
- Government feeds: DeKalb tax sale, county surplus property.
- **GSCCCA** (`gsccca.org`): enrichment only — PT-61 transfer history. **Never** automate password login (reCAPTCHA + lockout risk). Log in manually in a browser, then `python cli.py test gsccca --capture-session` once to save `.gsccca/session.json`. If locked out, wait 30–60 min before retrying.
- Public land portals: LandSearch, LandWatch, Land.com, Land And Farm, ByOwner.
- Kasada-blocked consumer portals (Realtor, Zillow, LoopNet, Crexi, Camofox) are **removed** — do not re-add without a licensed data path.

CLI smoke tests:
```bash
python cli.py test rentcast              # 1 API call, land listings
python cli.py test gsccca --capture-session   # one-time browser login (reCAPTCHA)
python cli.py test gsccca --address "1206 Windsor Pkwy NE, Brookhaven, GA"
python cli.py test scraping --platform rentcast
```

### Key gotchas

- **numpy/lxml/shapely versions**: The pinned versions in `requirements.txt` (`numpy==1.25.2`, `lxml==4.9.3`, `shapely==2.0.2`) are incompatible with Python 3.12. The venv installs compatible newer versions instead.
- **DATABASE_URL**: The `.env.example` uses `sqlite:///` but the app requires `sqlite+aiosqlite:///` for async support. The `.env` has been corrected.
- **SQLite limitations**: aiosqlite only executes one SQL statement at a time (no multi-statement batches). Connection pooling params (`pool_size`, `max_overflow`) are not supported for SQLite engines.
- **Pydantic v2**: The codebase was written for Pydantic v1 but runs with v2. Validators use `@field_validator` / `@model_validator` (fixed). Some deprecation warnings remain.

# >>> open-second-brain managed >>>
## Open Second Brain

This project shares an Obsidian-compatible vault with an active
observing-memory layer. At session start, read the current
preferences:

    /media/keith/NVMe/Siphon-Neural-Vault/Brain/active.md

Record taste signals via `brain_feedback` (MCP) or
`o2b brain feedback` (CLI). After producing a durable artifact, call
`brain_apply_evidence` with `result: applied | violated | outdated`
for any preference whose `scope` matches.

Do not run `o2b brain dream` from this runtime. The vault has a
primary dream-running agent declared in `<vault>/Brain/_brain.yaml`
(key `primary_agent`).
# <<< open-second-brain managed <<<
