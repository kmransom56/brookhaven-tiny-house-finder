#!/usr/bin/env python3
"""
Interactive Camofox login + cookie export for consumer listing portals.

Opens a Camofox browser tab (visible via noVNC when VNC plugin is enabled),
waits for the operator to complete login/CAPTCHA, then exports cookies from the
Camofox persistence profile to ~/.camofox/cookies/{platform}.json.

No paid proxy required when Camofox runs locally on a home connection.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.scrapers.camofox_fetch import resolve_camofox_user_id  # noqa: E402
from app.scrapers.cookie_loader import (  # noqa: E402
    load_cookies_from_file,
    normalize_playwright_cookies,
    save_cookies_to_file,
)

DEFAULT_CAMOFOX_URL = "http://localhost:9377"
DEFAULT_COOKIE_DIR = Path.home() / ".camofox" / "cookies"
DEFAULT_PROFILE_DIR = Path.home() / ".camofox" / "profiles"
DEFAULT_NOVNC_URL = "http://localhost:6080/vnc.html?autoconnect=true"

CONSUMER_PLATFORMS: Tuple[str, ...] = (
    "realtor",
    "zillow_brookhaven",
    "zillow_dekalb",
    "loopnet",
    "crexi",
    "trulia",
    "homes_com",
)


@dataclass(frozen=True)
class PortalLoginConfig:
    key: str
    name: str
    url: str
    expected_domains: Tuple[str, ...]
    min_cookies: int = 3


PORTAL_CONFIGS: Dict[str, PortalLoginConfig] = {
    "realtor": PortalLoginConfig(
        key="realtor",
        name="Realtor.com",
        url=(
            "https://www.realtor.com/realestateandhomes-search/"
            "Brookhaven_GA/type-land/pg-1"
        ),
        expected_domains=(".realtor.com", "www.realtor.com", ".www.realtor.com"),
        min_cookies=5,
    ),
    "zillow_brookhaven": PortalLoginConfig(
        key="zillow_brookhaven",
        name="Zillow Brookhaven",
        url="https://www.zillow.com/brookhaven-ga/land/",
        expected_domains=(".zillow.com", "www.zillow.com"),
        min_cookies=5,
    ),
    "zillow_dekalb": PortalLoginConfig(
        key="zillow_dekalb",
        name="Zillow DeKalb County",
        url="https://www.zillow.com/dekalb-county-ga/land/",
        expected_domains=(".zillow.com", "www.zillow.com"),
        min_cookies=5,
    ),
    "loopnet": PortalLoginConfig(
        key="loopnet",
        name="LoopNet",
        url=(
            "https://www.loopnet.com/search/commercial-real-estate/"
            "brookhaven-ga/for-sale/land/"
        ),
        expected_domains=(".loopnet.com", "www.loopnet.com"),
        min_cookies=3,
    ),
    "crexi": PortalLoginConfig(
        key="crexi",
        name="Crexi",
        url="https://www.crexi.com/properties/georgia/land",
        expected_domains=(".crexi.com", "www.crexi.com"),
        min_cookies=3,
    ),
    "trulia": PortalLoginConfig(
        key="trulia",
        name="Trulia",
        url="https://www.trulia.com/for_sale/Brookhaven,GA/land_type/",
        expected_domains=(".trulia.com", "www.trulia.com"),
        min_cookies=3,
    ),
    "homes_com": PortalLoginConfig(
        key="homes_com",
        name="Homes.com",
        url="https://www.homes.com/brookhaven-ga/land-for-sale/",
        expected_domains=(".homes.com", "www.homes.com"),
        min_cookies=3,
    ),
}


@dataclass
class ExportResult:
    platform_key: str
    cookie_path: Path
    cookie_count: int
    domains: List[str]
    user_id: str
    storage_state_path: Path
    validation_ok: bool
    validation_messages: List[str]


def resolve_cookie_dir() -> Path:
    env_dir = os.getenv("CAMOFOX_COOKIE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    try:
        from app.core.config import settings

        if settings.camofox_cookie_dir:
            return Path(settings.camofox_cookie_dir).expanduser()
    except Exception:
        pass
    return DEFAULT_COOKIE_DIR


def resolve_profile_dir() -> Path:
    env_dir = os.getenv("CAMOFOX_PROFILE_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    return DEFAULT_PROFILE_DIR


def resolve_camofox_url() -> str:
    env_url = os.getenv("CAMOFOX_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    try:
        from app.core.config import settings

        if settings.camofox_url:
            return settings.camofox_url.rstrip("/")
    except Exception:
        pass
    return DEFAULT_CAMOFOX_URL


def resolve_api_key() -> Optional[str]:
    env_key = os.getenv("CAMOFOX_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        from app.core.config import settings

        return settings.camofox_api_key
    except Exception:
        return None


def auth_headers(api_key: Optional[str]) -> Dict[str, str]:
    if not api_key:
        return {}
    return {"Authorization": f"Bearer {api_key}"}


def profile_hash_for_user(user_id: str) -> str:
    return hashlib.sha256(str(user_id).encode()).hexdigest()[:32]


def storage_state_path_for_user(profile_dir: Path, user_id: str) -> Path:
    return profile_dir / profile_hash_for_user(user_id) / "storage-state.json"


def domain_matches_expected(domain: str, expected: Sequence[str]) -> bool:
    normalized = domain.lower().lstrip(".")
    for pattern in expected:
        pat = pattern.lower().lstrip(".")
        if domain.lower() == pattern.lower():
            return True
        if normalized.endswith(pat) or domain.lower().endswith("." + pat):
            return True
    return False


def filter_cookies_for_platform(
    cookies: List[Dict[str, Any]], config: PortalLoginConfig
) -> List[Dict[str, Any]]:
    filtered: List[Dict[str, Any]] = []
    for cookie in cookies:
        domain = str(cookie.get("domain") or "")
        if domain_matches_expected(domain, config.expected_domains):
            filtered.append(cookie)
    return filtered


def validate_exported_cookies(
    cookies: List[Dict[str, Any]], config: PortalLoginConfig
) -> Tuple[bool, List[str]]:
    messages: List[str] = []
    ok = True

    if not cookies:
        messages.append("No cookies exported — complete login/CAPTCHA and retry.")
        return False, messages

    domains = sorted({str(c.get("domain", "")) for c in cookies if c.get("domain")})
    messages.append(f"Cookie count: {len(cookies)}")
    messages.append(f"Domains: {', '.join(domains)}")

    if len(cookies) < config.min_cookies:
        ok = False
        messages.append(
            f"Only {len(cookies)} cookies (expected >= {config.min_cookies} "
            f"for {config.name}). Session may be incomplete."
        )

    matched = any(
        domain_matches_expected(str(c.get("domain", "")), config.expected_domains)
        for c in cookies
    )
    if not matched:
        ok = False
        messages.append(
            f"No cookies matched expected domains {config.expected_domains}."
        )

    return ok, messages


def load_cookies_from_storage_state(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("cookies") if isinstance(data, dict) else []
    if not isinstance(raw, list):
        return []
    return normalize_playwright_cookies(raw, source=str(path))


class CamofoxLoginHelper:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: Optional[str],
        cookie_dir: Path,
        profile_dir: Path,
        novnc_url: str,
        timeout: float = 90.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.cookie_dir = cookie_dir
        self.profile_dir = profile_dir
        self.novnc_url = novnc_url
        self.timeout = timeout
        self._headers = auth_headers(api_key)

    async def check_health(self) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{self.base_url}/health", headers=self._headers)
            resp.raise_for_status()
            data = resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"Camofox health check failed: {data}")

    async def open_tab(self, user_id: str, url: str) -> str:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                f"{self.base_url}/tabs",
                json={
                    "userId": user_id,
                    "sessionKey": f"login-{user_id}",
                    "url": url,
                },
                headers=self._headers,
            )
            resp.raise_for_status()
            tab_id = resp.json().get("tabId")
            if not tab_id:
                raise RuntimeError(f"Camofox tab create missing tabId: {resp.text}")
            await client.post(
                f"{self.base_url}/tabs/{tab_id}/wait",
                json={
                    "userId": user_id,
                    "timeout": 30000,
                    "waitForNetwork": True,
                },
                headers=self._headers,
            )
            return tab_id

    async def close_session(self, user_id: str) -> None:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.request(
                "DELETE",
                f"{self.base_url}/sessions/{user_id}",
                headers=self._headers,
            )
            if resp.status_code not in (200, 404):
                resp.raise_for_status()

    async def export_platform_cookies(
        self, config: PortalLoginConfig, *, skip_open: bool = False
    ) -> ExportResult:
        user_id = resolve_camofox_user_id(config.key)
        storage_path = storage_state_path_for_user(self.profile_dir, user_id)
        cookie_path = self.cookie_dir / f"{config.key}.json"
        tab_id: Optional[str] = None

        print(f"\n{'=' * 60}")
        print(f"Platform: {config.name} ({config.key})")
        print(f"Camofox userId: {user_id}")
        print(f"Target URL: {config.url}")
        print(f"Cookie file: {cookie_path}")
        print(f"{'=' * 60}\n")

        if not skip_open:
            tab_id = await self.open_tab(user_id, config.url)
            print("Camofox tab opened.")
            print(f"\nView the browser (noVNC): {self.novnc_url}")
            print("\nIn the Camofox browser window:")
            print("  1. Complete any CAPTCHA / 'verify you are human' prompt")
            print("  2. Sign in if the portal offers an account (optional but helps)")
            print("  3. Browse to a search results page with listings visible")
            print("  4. Return here and press Enter when done\n")
            try:
                input("Press Enter when login/CAPTCHA is complete... ")
            except EOFError:
                print("Non-interactive stdin — waiting 5s then exporting...")
                await asyncio.sleep(5)

        if tab_id:
            await self.close_session(user_id)
            await asyncio.sleep(0.5)

        cookies = load_cookies_from_storage_state(storage_path)
        if not cookies:
            await asyncio.sleep(1.0)
            cookies = load_cookies_from_storage_state(storage_path)

        platform_cookies = filter_cookies_for_platform(cookies, config)
        if not platform_cookies and cookies:
            platform_cookies = cookies

        save_cookies_to_file(cookie_path, platform_cookies)
        validation_ok, validation_messages = validate_exported_cookies(
            platform_cookies, config
        )
        domains = sorted(
            {str(c.get("domain", "")) for c in platform_cookies if c.get("domain")}
        )

        return ExportResult(
            platform_key=config.key,
            cookie_path=cookie_path,
            cookie_count=len(platform_cookies),
            domains=domains,
            user_id=user_id,
            storage_state_path=storage_path,
            validation_ok=validation_ok,
            validation_messages=validation_messages,
        )


def print_instructions(config: PortalLoginConfig, novnc_url: str) -> None:
    print("\n=== Camofox login helper (free home-IP path) ===")
    print(f"Portal: {config.name}")
    print(f"noVNC:  {novnc_url}")
    print("\nTraffic egresses from your home IP — no paid proxy required.")
    print("Ensure camofox.service has no PROXY_* overrides (see verify-camofox-ip.sh).")


def print_result(result: ExportResult) -> None:
    status = "OK" if result.validation_ok else "WARN"
    print(f"\n[{status}] {result.platform_key}")
    for line in result.validation_messages:
        print(f"  {line}")
    print(f"  Saved: {result.cookie_path}")
    print(f"  Storage: {result.storage_state_path}")

    try:
        loaded = load_cookies_from_file(result.cookie_path)
        print(f"  cookie_loader verify: {len(loaded)} cookies readable")
    except (OSError, ValueError) as exc:
        print(f"  cookie_loader verify FAILED: {exc}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Interactive Camofox login and cookie export for listing portals."
    )
    parser.add_argument(
        "platform",
        nargs="?",
        default="realtor",
        help="Portal key or 'list' (default: realtor)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Export cookies for all consumer portals sequentially",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List supported platform keys",
    )
    parser.add_argument(
        "--cookie-dir",
        type=Path,
        default=None,
        help="Override cookie output directory",
    )
    parser.add_argument(
        "--profile-dir",
        type=Path,
        default=None,
        help="Override Camofox profile directory",
    )
    parser.add_argument(
        "--camofox-url",
        default=None,
        help=f"Camofox REST URL (default: {DEFAULT_CAMOFOX_URL})",
    )
    parser.add_argument(
        "--novnc-url",
        default=os.getenv("CAMOFOX_NOVNC_URL", DEFAULT_NOVNC_URL),
        help="noVNC URL to view Camofox browser",
    )
    parser.add_argument(
        "--export-only",
        action="store_true",
        help="Skip opening tab; export from existing Camofox profile only",
    )
    return parser


async def run(args: argparse.Namespace) -> int:
    if args.list or args.platform == "list":
        print("Supported platforms:")
        for key in CONSUMER_PLATFORMS:
            cfg = PORTAL_CONFIGS[key]
            print(f"  {key:20} {cfg.name}")
        return 0

    cookie_dir = (args.cookie_dir or resolve_cookie_dir()).expanduser()
    profile_dir = (args.profile_dir or resolve_profile_dir()).expanduser()
    base_url = (args.camofox_url or resolve_camofox_url()).rstrip("/")
    api_key = resolve_api_key()

    cookie_dir.mkdir(parents=True, exist_ok=True)

    helper = CamofoxLoginHelper(
        base_url=base_url,
        api_key=api_key,
        cookie_dir=cookie_dir,
        profile_dir=profile_dir,
        novnc_url=args.novnc_url,
    )

    try:
        await helper.check_health()
    except Exception as exc:
        print(f"Camofox not reachable at {base_url}: {exc}", file=sys.stderr)
        print("Start camofox.service and retry.", file=sys.stderr)
        return 1

    if args.all:
        results: List[ExportResult] = []
        for key in CONSUMER_PLATFORMS:
            config = PORTAL_CONFIGS[key]
            print_instructions(config, args.novnc_url)
            result = await helper.export_platform_cookies(
                config, skip_open=args.export_only
            )
            print_result(result)
            results.append(result)
        failed = [r for r in results if not r.validation_ok]
        print(f"\nDone: {len(results) - len(failed)}/{len(results)} platforms OK")
        return 1 if failed else 0

    platform_key = args.platform
    if platform_key not in PORTAL_CONFIGS:
        print(
            f"Unknown platform: {platform_key}. Use --list for supported keys.",
            file=sys.stderr,
        )
        return 1

    config = PORTAL_CONFIGS[platform_key]
    print_instructions(config, args.novnc_url)
    result = await helper.export_platform_cookies(config, skip_open=args.export_only)
    print_result(result)
    return 0 if result.validation_ok else 1


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
