"""
Playwright-driven interactive login for consumer listing portals.

Opens a headed browser, waits for the operator to finish sign-in (and CAPTCHA),
then writes Playwright-compatible cookies for Camofox import.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx

from app.core.config import settings
from app.scrapers.cookie_loader import (
    normalize_playwright_cookies,
    resolve_camofox_cookie_path,
    save_cookies_to_file,
)
from app.scrapers.portal_login import (
    PortalLoginTarget,
    consumer_portal_keys_for_login,
    get_portal_login_target,
    login_session_ready,
)

logger = logging.getLogger(__name__)


@dataclass
class CookieLoginResult:
    platform_key: str
    cookie_path: Path
    cookie_count: int
    current_url: str
    imported_to_camofox: bool


def resolve_cookie_output_path(platform_key: str) -> Path:
    """Destination JSON path for harvested cookies."""
    resolved = resolve_camofox_cookie_path(platform_key)
    if resolved is not None:
        return resolved

    cookie_dir = settings.camofox_cookie_dir
    if cookie_dir:
        return Path(cookie_dir).expanduser() / f"{platform_key}.json"

    default_dir = Path.home() / ".camofox" / "cookies"
    return default_dir / f"{platform_key}.json"


def _credential_env_keys(platform_key: str) -> tuple[str, str]:
    suffix = platform_key.upper().replace("-", "_")
    return (
        f"PORTAL_LOGIN_EMAIL_{suffix}",
        f"PORTAL_LOGIN_PASSWORD_{suffix}",
    )


def _load_optional_credentials(
    platform_key: str,
) -> tuple[Optional[str], Optional[str]]:
    email_key, password_key = _credential_env_keys(platform_key)
    email = os.getenv(email_key, "").strip() or None
    password = os.getenv(password_key, "").strip() or None
    return email, password


def _playwright_proxy_settings() -> Optional[Dict[str, str]]:
    proxy_url = (
        settings.scraper_proxy_url or os.getenv("SCRAPER_PROXY_URL") or ""
    ).strip()
    if not proxy_url:
        return None
    parsed = urlparse(proxy_url)
    if not parsed.hostname:
        return None
    proxy: Dict[str, str] = {
        "server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"
    }
    if parsed.username:
        proxy["username"] = parsed.username
    if parsed.password:
        proxy["password"] = parsed.password
    return proxy


async def _try_auto_fill_login(page, target: PortalLoginTarget) -> bool:
    """Best-effort credential fill when PORTAL_LOGIN_EMAIL_* env vars are set."""
    email, password = _load_optional_credentials(target.platform_key)
    if not email or not password:
        return False

    email_selectors = (
        'input[type="email"]',
        'input[name="email"]',
        'input[id*="email" i]',
        'input[autocomplete="username"]',
    )
    password_selectors = (
        'input[type="password"]',
        'input[name="password"]',
        'input[id*="password" i]',
        'input[autocomplete="current-password"]',
    )

    filled_email = False
    for selector in email_selectors:
        locator = page.locator(selector).first
        if await locator.count() == 0:
            continue
        try:
            await locator.fill(email, timeout=3000)
            filled_email = True
            break
        except Exception:
            continue

    filled_password = False
    for selector in password_selectors:
        locator = page.locator(selector).first
        if await locator.count() == 0:
            continue
        try:
            await locator.fill(password, timeout=3000)
            filled_password = True
            break
        except Exception:
            continue

    if filled_email and filled_password:
        logger.info(
            "Filled credentials for %s from env — submit the form manually if needed",
            target.platform_key,
        )
        return True
    return False


async def _import_cookies_to_camofox(
    platform_key: str, cookies: List[Dict[str, Any]]
) -> bool:
    if not settings.camofox_enabled or not settings.camofox_url:
        return False

    from app.scrapers.camofox_fetch import resolve_camofox_user_id

    user_id = resolve_camofox_user_id(platform_key)
    headers: Dict[str, str] = {}
    if settings.camofox_api_key:
        headers["Authorization"] = f"Bearer {settings.camofox_api_key}"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{settings.camofox_url.rstrip('/')}/sessions/{user_id}/cookies",
                json={"cookies": cookies},
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
            logger.info(
                "Imported %s cookies into Camofox session %s",
                data.get("count", len(cookies)),
                user_id,
            )
            return True
    except Exception as exc:
        logger.warning("Camofox cookie import failed for %s: %s", platform_key, exc)
        return False


async def _goto_with_retry(
    page,
    url: str,
    *,
    attempts: int = 3,
    timeout_ms: int = 60000,
) -> None:
    last_error: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            return
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Navigation attempt %s/%s failed for %s: %s",
                attempt,
                attempts,
                url,
                exc,
            )
            if attempt < attempts:
                await asyncio.sleep(2 * attempt)
    if last_error is not None:
        raise last_error


async def harvest_portal_cookies(
    platform_key: str,
    *,
    headed: bool = True,
    timeout_sec: int = 300,
    poll_interval_sec: float = 2.0,
    push_to_camofox: bool = True,
    navigate_post_login: bool = True,
) -> CookieLoginResult:
    """
    Launch Playwright, wait for interactive login, and save cookies.

    The operator must complete sign-in and any bot checks in the browser window.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: uv pip install playwright && "
            "playwright install chromium"
        ) from exc

    target = get_portal_login_target(platform_key)
    output_path = resolve_cookie_output_path(platform_key)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    profile_dir = Path.home() / ".camofox" / "profiles" / platform_key
    profile_dir.mkdir(parents=True, exist_ok=True)

    proxy = _playwright_proxy_settings()

    async with async_playwright() as playwright:
        launch_kwargs: Dict[str, Any] = {
            "headless": not headed,
            "locale": "en-US",
        }
        if proxy:
            launch_kwargs["proxy"] = proxy

        browser = await playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            channel="chromium",
            viewport={"width": 1366, "height": 900},
            **launch_kwargs,
        )
        try:
            page = browser.pages[0] if browser.pages else await browser.new_page()
            await _goto_with_retry(page, target.login_url)
            await _try_auto_fill_login(page, target)

            print(
                f"\n[{target.display_name}] Complete sign-in in the browser window.\n"
                f"Login URL: {target.login_url}\n"
                f"Waiting up to {timeout_sec}s for a verified session...\n"
            )

            deadline = time.monotonic() + timeout_sec
            ready = False
            current_url = page.url
            page_text = ""

            while time.monotonic() < deadline:
                current_url = page.url
                try:
                    page_text = await page.content()
                except Exception:
                    page_text = ""

                raw_cookies = await browser.cookies()
                cookies = normalize_playwright_cookies(raw_cookies, source="playwright")
                if login_session_ready(
                    current_url=current_url,
                    page_text=page_text,
                    cookies=cookies,
                    target=target,
                ):
                    ready = True
                    break

                await asyncio.sleep(poll_interval_sec)

            if not ready:
                raise TimeoutError(
                    f"Timed out waiting for login on {target.display_name}. "
                    "Complete CAPTCHA/sign-in in the browser and retry."
                )

            if navigate_post_login and target.post_login_url:
                await _goto_with_retry(page, target.post_login_url)
                await asyncio.sleep(3)
                current_url = page.url

            raw_cookies = await browser.cookies()
            cookies = normalize_playwright_cookies(raw_cookies, source="playwright")
            save_cookies_to_file(output_path, cookies)

            imported = False
            if push_to_camofox:
                imported = await _import_cookies_to_camofox(platform_key, cookies)

            return CookieLoginResult(
                platform_key=platform_key,
                cookie_path=output_path,
                cookie_count=len(cookies),
                current_url=current_url,
                imported_to_camofox=imported,
            )
        finally:
            await browser.close()


async def harvest_all_portal_cookies(
    platform_keys: Optional[List[str]] = None,
    **kwargs: Any,
) -> List[CookieLoginResult]:
    keys = platform_keys or consumer_portal_keys_for_login()
    results: List[CookieLoginResult] = []
    for platform_key in keys:
        print(f"\n=== {platform_key} ===")
        result = await harvest_portal_cookies(platform_key, **kwargs)
        results.append(result)
        print(
            f"Saved {result.cookie_count} cookies to {result.cookie_path} "
            f"(camofox={'yes' if result.imported_to_camofox else 'no'})"
        )
    return results
