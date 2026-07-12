"""
Load browser cookies from Netscape or Playwright/Camofox JSON export files.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PLAYWRIGHT_COOKIE_FIELDS = frozenset(
    {"name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite"}
)


def load_cookies_from_file(path: str | Path) -> List[Dict[str, Any]]:
    """Load cookies from a JSON or Netscape cookie file."""
    cookie_path = Path(path).expanduser()
    if not cookie_path.is_file():
        raise FileNotFoundError(f"Cookie file not found: {cookie_path}")

    text = cookie_path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return []

    if text.startswith("{") or text.startswith("["):
        return _parse_json_cookies(text, cookie_path)

    return _parse_netscape_cookies(text)


def _parse_json_cookies(text: str, source: Path) -> List[Dict[str, Any]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON cookie file {source}: {exc}") from exc

    if isinstance(data, list):
        return normalize_playwright_cookies(data, source=str(source))

    if isinstance(data, dict):
        if isinstance(data.get("cookies"), list):
            return normalize_playwright_cookies(data["cookies"], source=str(source))
        if all(key in data for key in ("name", "value", "domain")):
            return normalize_playwright_cookies([data], source=str(source))

    raise ValueError(
        f"Unsupported JSON cookie format in {source}; "
        'expected a list or {{"cookies": [...]}}'
    )


def _parse_netscape_cookies(text: str) -> List[Dict[str, Any]]:
    cookies: List[Dict[str, Any]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split("\t")
        if len(parts) < 7:
            continue
        domain, _include_subdomains, path, secure, expiry, name, value = parts[:7]
        cookie: Dict[str, Any] = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": path or "/",
            "secure": secure.upper() == "TRUE",
            "httpOnly": False,
            "sameSite": "Lax",
        }
        if expiry.isdigit():
            cookie["expires"] = int(expiry)
        cookies.append(cookie)
    return normalize_playwright_cookies(cookies, source="netscape")


def normalize_playwright_cookies(
    cookies: List[Any], *, source: str = "unknown"
) -> List[Dict[str, Any]]:
    """Normalize cookie dicts to Camofox/Playwright import format."""
    normalized: List[Dict[str, Any]] = []
    for index, raw in enumerate(cookies):
        if not isinstance(raw, dict):
            logger.debug("Skipping non-object cookie at index %s in %s", index, source)
            continue

        name = raw.get("name") or raw.get("Name")
        value = raw.get("value") or raw.get("Value")
        domain = raw.get("domain") or raw.get("Domain") or raw.get("host")
        if not name or value is None or not domain:
            logger.debug(
                "Skipping cookie missing name/value/domain at index %s in %s",
                index,
                source,
            )
            continue

        cookie: Dict[str, Any] = {
            "name": str(name),
            "value": str(value),
            "domain": str(domain),
        }
        path = raw.get("path") or raw.get("Path") or "/"
        cookie["path"] = str(path)

        expires = raw.get("expires", raw.get("expirationDate"))
        if expires is not None:
            try:
                cookie["expires"] = int(expires)
            except (TypeError, ValueError):
                pass

        http_only = raw.get("httpOnly", raw.get("HttpOnly"))
        if http_only is not None:
            cookie["httpOnly"] = bool(http_only)

        secure = raw.get("secure", raw.get("Secure"))
        if secure is not None:
            cookie["secure"] = bool(secure)

        same_site = raw.get("sameSite") or raw.get("SameSite")
        if same_site is not None:
            cookie["sameSite"] = str(same_site)

        normalized.append(cookie)

    return normalized[:500]


def save_cookies_to_file(path: str | Path, cookies: List[Dict[str, Any]]) -> Path:
    """Write normalized Playwright cookies to JSON for Camofox import."""
    cookie_path = Path(path).expanduser()
    cookie_path.parent.mkdir(parents=True, exist_ok=True)
    normalized = normalize_playwright_cookies(cookies, source=str(cookie_path))
    cookie_path.write_text(
        json.dumps(normalized, indent=2),
        encoding="utf-8",
    )
    return cookie_path


def resolve_camofox_cookie_path(platform_key: Optional[str]) -> Optional[Path]:
    """Resolve cookie file path for a platform from settings and env overrides."""
    from app.core.config import settings

    if platform_key:
        per_platform = settings.camofox_cookie_file_for(platform_key)
        if per_platform:
            return Path(per_platform).expanduser()

    if settings.camofox_cookie_file:
        return Path(settings.camofox_cookie_file).expanduser()

    if platform_key and settings.camofox_cookie_dir:
        candidate = (
            Path(settings.camofox_cookie_dir).expanduser() / f"{platform_key}.json"
        )
        if candidate.is_file():
            return candidate

    return None
