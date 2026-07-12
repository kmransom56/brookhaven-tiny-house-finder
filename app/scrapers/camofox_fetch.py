"""
Async Camofox REST client for browser-backed page fetching.

Uses the local Camofox server (Camoufox/Firefox anti-detection browser) REST API
to navigate and extract HTML, falling back to httpx when unavailable.
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from dataclasses import dataclass
from typing import Dict, Optional

import httpx

from app.core.config import settings
from app.scrapers.cookie_loader import (
    load_cookies_from_file,
    resolve_camofox_cookie_path,
)

logger = logging.getLogger(__name__)

CONSUMER_PORTAL_KEYS = frozenset(
    {
        "realtor",
        "zillow_brookhaven",
        "zillow_dekalb",
        "loopnet",
        "loopnet_commercial",
        "crexi",
        "trulia",
        "homes_com",
    }
)

_BLOCKED_PATTERNS = (
    re.compile(r"your request could not be processed", re.I),
    re.compile(r"access to this page has been denied", re.I),
    re.compile(r"press\s*&\s*hold", re.I),
    re.compile(r"captcha", re.I),
    re.compile(r"verify you are human", re.I),
)


@dataclass
class CamofoxPageResponse:
    """Minimal response object compatible with httpx.Response consumers."""

    text: str
    status_code: int
    url: str

    @property
    def content(self) -> bytes:
        return self.text.encode("utf-8", errors="replace")


class CamofoxFetchClient:
    """Thin async wrapper around the Camofox browser automation REST API."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: Optional[str] = None,
        timeout: float = 60.0,
        wait_ms: int = 8000,
        user_id: Optional[str] = None,
        session_key: str = "tiny-house-scraper",
        platform_key: Optional[str] = None,
        cookie_file: Optional[str] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.wait_ms = wait_ms
        self.platform_key = platform_key
        self.user_id = user_id or f"tiny-house-{platform_key or uuid.uuid4().hex[:10]}"
        self.session_key = session_key
        self.cookie_file = cookie_file
        self._tab_id: Optional[str] = None
        self._cookies_imported = False
        self._headers: Dict[str, str] = {}
        if api_key:
            self._headers["Authorization"] = f"Bearer {api_key}"

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{self.base_url}/health", headers=self._headers
                )
                if resp.status_code != 200:
                    return False
                data = resp.json()
                return bool(data.get("ok"))
        except Exception as exc:
            logger.debug("Camofox health check failed: %s", exc)
            return False

    async def fetch_html(self, url: str) -> Optional[CamofoxPageResponse]:
        """Navigate to URL via Camofox and return page HTML."""
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            await self._ensure_cookies(client)
            tab_id = await self._ensure_tab(client, url)
            await self._wait_for_page(client, tab_id)
            html, final_url = await self._extract_html(client, tab_id)
            if not html:
                return None
            if self._looks_blocked(html):
                logger.warning(
                    "Camofox page appears blocked for %s (final url: %s)",
                    url,
                    final_url,
                )
            return CamofoxPageResponse(text=html, status_code=200, url=final_url)

    async def close(self) -> None:
        if not self._tab_id:
            return
        tab_id = self._tab_id
        self._tab_id = None
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.request(
                    "DELETE",
                    f"{self.base_url}/tabs/{tab_id}",
                    json={"userId": self.user_id},
                    headers=self._headers,
                )
        except Exception as exc:
            logger.debug("Camofox tab cleanup failed: %s", exc)

    async def _ensure_cookies(self, client: httpx.AsyncClient) -> None:
        if self._cookies_imported:
            return

        cookie_path = resolve_camofox_cookie_path(self.platform_key)
        path_override = self.cookie_file or (str(cookie_path) if cookie_path else None)
        if not path_override:
            self._cookies_imported = True
            return

        try:
            cookies = load_cookies_from_file(path_override)
        except (OSError, ValueError) as exc:
            logger.warning(
                "Failed to load cookies for %s from %s: %s",
                self.platform_key or self.user_id,
                path_override,
                exc,
            )
            self._cookies_imported = True
            return

        if not cookies:
            logger.info(
                "Cookie file %s is empty for %s",
                path_override,
                self.platform_key or self.user_id,
            )
            self._cookies_imported = True
            return

        try:
            resp = await client.post(
                f"{self.base_url}/sessions/{self.user_id}/cookies",
                json={"cookies": cookies},
                headers=self._headers,
            )
            resp.raise_for_status()
            data = resp.json()
            logger.info(
                "Imported %s cookies for Camofox user %s (%s) from %s",
                data.get("count", len(cookies)),
                self.user_id,
                self.platform_key or "unknown",
                path_override,
            )
        except Exception as exc:
            logger.warning(
                "Camofox cookie import failed for %s: %s",
                self.platform_key or self.user_id,
                exc,
            )
        finally:
            self._cookies_imported = True

    async def _ensure_tab(self, client: httpx.AsyncClient, url: str) -> str:
        if self._tab_id:
            resp = await client.post(
                f"{self.base_url}/tabs/{self._tab_id}/navigate",
                json={"userId": self.user_id, "url": url},
                headers=self._headers,
            )
            if resp.status_code == 404:
                self._tab_id = None
                return await self._ensure_tab(client, url)
            resp.raise_for_status()
            return self._tab_id

        resp = await client.post(
            f"{self.base_url}/tabs",
            json={
                "userId": self.user_id,
                "sessionKey": self.session_key,
                "url": url,
            },
            headers=self._headers,
        )
        resp.raise_for_status()
        data = resp.json()
        tab_id = data.get("tabId")
        if not tab_id:
            raise RuntimeError(f"Camofox tab create missing tabId: {data}")
        self._tab_id = tab_id
        return tab_id

    async def _wait_for_page(self, client: httpx.AsyncClient, tab_id: str) -> None:
        try:
            resp = await client.post(
                f"{self.base_url}/tabs/{tab_id}/wait",
                json={
                    "userId": self.user_id,
                    "timeout": self.wait_ms,
                    "waitForNetwork": True,
                },
                headers=self._headers,
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.debug("Camofox wait skipped for tab %s: %s", tab_id, exc)

    async def _extract_html(
        self, client: httpx.AsyncClient, tab_id: str
    ) -> tuple[str, str]:
        expression = (
            "({ html: document.documentElement.outerHTML, "
            "url: window.location.href })"
        )
        resp = await client.post(
            f"{self.base_url}/tabs/{tab_id}/evaluate",
            json={"userId": self.user_id, "expression": expression},
            headers=self._headers,
        )
        resp.raise_for_status()
        data = resp.json()
        result = data.get("result") or {}
        if isinstance(result, dict):
            return str(result.get("html") or ""), str(result.get("url") or "")
        return str(result), ""

    @staticmethod
    def _looks_blocked(html: str) -> bool:
        sample = (html or "")[:4000]
        return any(pattern.search(sample) for pattern in _BLOCKED_PATTERNS)


def should_use_camofox() -> bool:
    return bool(settings.camofox_enabled and settings.camofox_url)


def should_use_camofox_for_platform(platform_key: Optional[str]) -> bool:
    if not should_use_camofox():
        return False
    if not platform_key:
        return True
    return platform_key in CONSUMER_PORTAL_KEYS


def resolve_camofox_user_id(platform_key: Optional[str]) -> str:
    """Stable Camofox userId per platform for persistent browser contexts."""
    if settings.camofox_user_id:
        base = settings.camofox_user_id
        if platform_key:
            return f"{base}-{platform_key.replace('-', '_')}"
        return base
    if platform_key:
        return f"tiny-house-{platform_key}"
    return f"tiny-house-{uuid.uuid4().hex[:10]}"


def proxy_credentials_configured() -> bool:
    """Return True when residential proxy env vars are present on this host."""
    proxy_url = (
        settings.scraper_proxy_url or os.getenv("SCRAPER_PROXY_URL") or ""
    ).strip()
    if proxy_url:
        return True
    keys = (
        "PROXY_USERNAME",
        "PROXY_PASSWORD",
        "PROXY_BACKCONNECT_HOST",
        "PROXY_HOST",
        "RESIDENTIAL_PROXY_URL",
    )
    return any(os.getenv(key, "").strip() for key in keys)


def log_camofox_setup_hints(platform_key: Optional[str] = None) -> None:
    """Log one-time hints when cookies are missing for consumer portals."""
    if not should_use_camofox_for_platform(platform_key):
        return
    cookie_path = resolve_camofox_cookie_path(platform_key)
    if not cookie_path or not cookie_path.is_file():
        logger.info(
            "No cookie file for %s — run: ./scripts/camofox-login-helper.sh %s "
            "(see docs/COOKIE_EXPORT.md — free home-IP path).",
            platform_key or "consumer portals",
            platform_key or "realtor",
        )
    elif cookie_path.is_file():
        try:
            from app.scrapers.cookie_loader import load_cookies_from_file

            loaded = load_cookies_from_file(str(cookie_path))
            if len(loaded) < 5:
                logger.warning(
                    "Cookie file %s has only %s cookies — consumer portals usually "
                    "need a full logged-in session. Re-run: "
                    "./scripts/camofox-login-helper.sh %s",
                    cookie_path,
                    len(loaded),
                    platform_key or "realtor",
                )
        except (OSError, ValueError):
            pass
    if not proxy_credentials_configured():
        logger.debug(
            "No paid proxy configured — OK when Camofox runs locally on a home "
            "connection (see ./scripts/verify-camofox-ip.sh)."
        )


def create_camofox_client(platform_key: Optional[str] = None) -> CamofoxFetchClient:
    user_id = resolve_camofox_user_id(platform_key)
    session_key = f"scraper-{platform_key}" if platform_key else "tiny-house-scraper"
    log_camofox_setup_hints(platform_key)
    return CamofoxFetchClient(
        base_url=settings.camofox_url,
        api_key=settings.camofox_api_key,
        timeout=float(settings.camofox_timeout),
        wait_ms=settings.camofox_wait_ms,
        user_id=user_id,
        session_key=session_key,
        platform_key=platform_key,
    )
