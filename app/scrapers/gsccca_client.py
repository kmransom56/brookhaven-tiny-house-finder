"""
GSCCCA Premium PT-61 address search client (enrichment only).

Uses a cookie session against search.gsccca.org / apps.gsccca.org.
Requires a Premium subscription — not a listing feed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag

from app.core.config import settings

logger = logging.getLogger(__name__)

SEARCH_BASE = "https://search.gsccca.org"
APPS_BASE = "https://apps.gsccca.org"
ADDRESS_SEARCH_PATH = "/PT61Premium/AddressSearch.aspx"
LOGIN_URL = f"{APPS_BASE}/login.asp"
ADDRESS_SEARCH_URL = f"{SEARCH_BASE}{ADDRESS_SEARCH_PATH}"
DEKALB_COUNTY_ID = "44"
CAPTCHA_REQUIRED_MESSAGE = (
    "GSCCCA blocks automated password login (Google reCAPTCHA). "
    "Log in once in your own browser, then save cookies with "
    "`python cli.py test gsccca --capture-session` or import them manually."
)
SESSION_MISSING_MESSAGE = (
    "No GSCCCA session cookies found. After any account lockout clears, "
    "log in at https://search.gsccca.org in a normal browser, then run "
    "`python cli.py test gsccca --capture-session` once."
)
LOCKOUT_MESSAGE = (
    "GSCCCA account appears locked from too many login attempts. "
    "Stop all automated login tries, wait 30–60 minutes (or call "
    "GSCCCA help 1-800-304-5174 / help@gsccca.org), then log in manually "
    "in Chrome/Firefox before re-capturing cookies."
)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

DIRECTIONAL_SUFFIXES = frozenset({"N", "S", "E", "W", "NE", "NW", "SE", "SW"})

CONSIDERATION_PATTERN = re.compile(r"[\$,\d]+")


@dataclass
class PT61Transfer:
    """One PT-61 transfer row from a premium address search."""

    sale_date: Optional[str] = None
    consideration: Optional[int] = None
    property_address: Optional[str] = None
    buyer: Optional[str] = None
    seller: Optional[str] = None
    document_number: Optional[str] = None
    county: Optional[str] = None
    raw_cells: List[str] = field(default_factory=list)


@dataclass
class GSCCCASearchResult:
    transfers: List[PT61Transfer] = field(default_factory=list)
    search_address: str = ""
    result_count: int = 0
    access_denied: bool = False
    login_required: bool = False
    error: Optional[str] = None


class GSCCCAClientError(Exception):
    """Raised when GSCCCA session or search fails."""


class GSCCCACaptchaRequiredError(GSCCCAClientError):
    """Login blocked by Google reCAPTCHA — capture a browser session first."""


def resolve_cookie_file() -> Path:
    return Path(settings.gsccca_cookie_file)


def load_saved_cookies() -> List[Dict[str, Any]]:
    path = resolve_cookie_file()
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not read GSCCCA cookie file %s: %s", path, exc)
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict) and item.get("name")]
    return []


def save_cookies(cookies: List[Dict[str, Any]]) -> Path:
    path = resolve_cookie_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cookies, indent=2), encoding="utf-8")
    return path


def _apply_cookies(client: httpx.AsyncClient, cookies: List[Dict[str, Any]]) -> None:
    for cookie in cookies:
        name = cookie.get("name")
        value = cookie.get("value")
        if not name or value is None:
            continue
        client.cookies.set(
            name,
            value,
            domain=cookie.get("domain"),
            path=cookie.get("path") or "/",
        )


async def capture_gsccca_session_via_browser(
    *,
    timeout_seconds: int = 300,
    cookie_file: Optional[Path] = None,
) -> Path:
    """
    Open a browser for manual login + reCAPTCHA, then persist cookies for httpx reuse.
    """
    from playwright.async_api import async_playwright

    target = cookie_file or resolve_cookie_file()
    target.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto(ADDRESS_SEARCH_URL, wait_until="domcontentloaded")

        print(
            "Browser opened. Log in manually (one reCAPTCHA only), complete "
            f"Premium login, and wait for PT-61 Address Search (up to {timeout_seconds}s). "
            "Do not run this command again until the page loads."
        )
        await page.wait_for_function(
            """
            () => {
              const onAddressSearch = location.href.toLowerCase().includes('addresssearch');
              const loginField = document.querySelector('input[name="txtUserID"]');
              const accessDenied = document.body.innerText.toLowerCase()
                .includes('access required');
              return onAddressSearch && !loginField && !accessDenied;
            }
            """,
            timeout=timeout_seconds * 1000,
        )
        cookies = await context.cookies()
        save_cookies(cookies)
        await browser.close()

    return target


class GSCCCAClient:
    """Authenticated GSCCCA Premium PT-61 address search."""

    def __init__(
        self,
        username: Optional[str] = None,
        password: Optional[str] = None,
        timeout: Optional[int] = None,
    ):
        self.username = (username or settings.gsccca_username or "").strip()
        self.password = (password or settings.gsccca_password or "").strip()
        self.timeout = timeout or settings.http_timeout
        self._client: Optional[httpx.AsyncClient] = None
        self._logged_in = False

    @property
    def configured(self) -> bool:
        """True only when a saved browser session exists (never password-only)."""
        return self.has_saved_session

    @property
    def has_saved_session(self) -> bool:
        return bool(load_saved_cookies())

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                headers=BROWSER_HEADERS,
                timeout=self.timeout,
                follow_redirects=True,
            )
            saved = load_saved_cookies()
            if saved:
                _apply_cookies(self._client, saved)
        return self._client

    async def _verify_session(self) -> bool:
        client = await self._get_client()
        response = await client.get(ADDRESS_SEARCH_URL)
        html = response.text
        if _page_account_locked(html):
            raise GSCCCAClientError(LOCKOUT_MESSAGE)
        if _page_access_denied(html):
            raise GSCCCAClientError(
                "GSCCCA account lacks Premium Search access (PT-61 Address Search)"
            )
        if _page_requires_login(html):
            return False
        return True

    async def ensure_session(self) -> bool:
        """Validate saved cookies only — never POST username/password."""
        if not self.has_saved_session:
            raise GSCCCAClientError(SESSION_MISSING_MESSAGE)
        if self._logged_in:
            return True
        if await self._verify_session():
            self._logged_in = True
            return True
        raise GSCCCAClientError(
            "GSCCCA session expired. Log in manually in a browser, then re-capture cookies."
        )

    async def login(self, *, force: bool = False) -> bool:
        """Backward-compatible alias — cookie session only, no password login."""
        return await self.ensure_session()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        self._logged_in = False

    async def search_pt61_by_address(
        self,
        address: str,
        *,
        county_id: str = DEKALB_COUNTY_ID,
        exact: bool = False,
    ) -> GSCCCASearchResult:
        if not self.configured:
            return GSCCCASearchResult(
                search_address=address,
                error=SESSION_MISSING_MESSAGE,
            )

        await self.ensure_session()
        client = await self._get_client()

        form_url = ADDRESS_SEARCH_URL
        form_response = await client.get(form_url)
        form_html = form_response.text

        if _page_account_locked(form_html):
            return GSCCCASearchResult(
                search_address=address,
                error=LOCKOUT_MESSAGE,
            )

        if _page_requires_login(form_html):
            return GSCCCASearchResult(
                search_address=address,
                login_required=True,
                error="GSCCCA session expired — re-capture cookies in a browser",
            )

        if _page_access_denied(form_html):
            return GSCCCASearchResult(
                search_address=address,
                access_denied=True,
                error="Premium PT-61 address search not enabled on this account",
            )

        soup = BeautifulSoup(form_html, "html.parser")
        form = _find_address_search_form(soup)
        if form is None:
            return GSCCCASearchResult(
                search_address=address,
                error="Could not locate PT-61 address search form",
            )

        parts = parse_address_for_pt61(address)
        payload = _build_form_payload(form, parts, county_id=county_id, exact=exact)
        action = form.get("action") or ADDRESS_SEARCH_PATH
        post_url = urljoin(form_url, action)

        if settings.gsccca_request_delay > 0:
            await asyncio.sleep(settings.gsccca_request_delay)

        search_response = await client.post(post_url, data=payload)
        transfers = parse_pt61_results_html(search_response.text)
        return GSCCCASearchResult(
            transfers=transfers,
            search_address=address,
            result_count=len(transfers),
        )

    async def test_connection(self) -> Dict[str, Any]:
        if not self.configured:
            return {
                "ok": False,
                "error": "session_missing",
                "detail": SESSION_MISSING_MESSAGE,
            }
        try:
            await self.ensure_session()
            return {
                "ok": True,
                "premium_address_search": True,
                "cookie_file": str(resolve_cookie_file()),
            }
        except GSCCCAClientError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            logger.exception("GSCCCA connection test failed")
            return {"ok": False, "error": str(exc)}


def parse_address_for_pt61(address: str) -> Dict[str, str]:
    """
    Split a mailing address into PT-61 property search fields.

    GSCCCA recommends county + street number + street name for property hits
    (omit city/state/zip — those filter buyer/seller addresses instead).
    """
    cleaned = re.sub(r"\s+", " ", (address or "").strip())
    street_line = cleaned.split(",")[0].strip()
    match = re.match(
        r"^(\d+(?:-[A-Za-z0-9]+)?)\s+(.+)$",
        street_line,
        flags=re.IGNORECASE,
    )
    if not match:
        return {"street_name": street_line[:80]}

    number_raw, remainder = match.group(1), match.group(2)
    street_number = re.match(r"^(\d+)", number_raw)
    number = street_number.group(1) if street_number else number_raw

    tokens = remainder.split()
    direction = ""
    if tokens and tokens[-1].upper() in DIRECTIONAL_SUFFIXES:
        direction = tokens[-1].upper()
        tokens = tokens[:-1]

    street_name = " ".join(tokens)
    return {
        "street_number": number,
        "street_name": street_name,
        "direction": direction,
    }


def _page_account_locked(html: str) -> bool:
    lowered = (html or "").lower()
    return any(
        phrase in lowered
        for phrase in (
            "too many",
            "locked out",
            "lock out",
            "temporarily disabled",
            "multiple failed",
            "excessive login",
        )
    )


def _extract_login_hidden_fields(html: str) -> Dict[str, str]:
    soup = BeautifulSoup(html or "", "html.parser")
    form = soup.find("form", {"name": "frmLogin"}) or soup.find("form")
    payload: Dict[str, str] = {}
    if not form:
        return payload
    for element in form.find_all("input", type="hidden"):
        name = element.get("name")
        if name:
            payload[name] = element.get("value") or ""
    return payload


def _page_requires_captcha(html: str) -> bool:
    lowered = (html or "").lower()
    return "captcha is required" in lowered or (
        "recaptcha" in lowered and "showcaptcha" in lowered and "txtuserid" in lowered
    )


def _page_requires_login(html: str) -> bool:
    lowered = (html or "").lower()
    return 'name="txtuserid"' in lowered or "frmLogin" in html


def _page_access_denied(html: str) -> bool:
    lowered = (html or "").lower()
    return "accessrequired" in lowered or "access required" in lowered


def _find_address_search_form(soup: BeautifulSoup) -> Optional[Tag]:
    for form in soup.find_all("form"):
        names = " ".join(
            (inp.get("name") or inp.get("id") or "").lower()
            for inp in form.find_all(["input", "select"])
        )
        if "street" in names or "address" in names:
            return form
    return soup.find("form", id="form1") or soup.find("form")


def _build_form_payload(
    form: Tag,
    parts: Dict[str, str],
    *,
    county_id: str,
    exact: bool,
) -> Dict[str, str]:
    payload: Dict[str, str] = {}
    field_map = _discover_field_map(form)

    for hidden in form.find_all("input", {"type": "hidden"}):
        name = hidden.get("name")
        if name:
            payload[name] = hidden.get("value") or ""

    if field_map.get("street_number") and parts.get("street_number"):
        payload[field_map["street_number"]] = parts["street_number"]
    if field_map.get("street_name") and parts.get("street_name"):
        payload[field_map["street_name"]] = parts["street_name"]
    if field_map.get("direction") and parts.get("direction"):
        payload[field_map["direction"]] = parts["direction"]
    if field_map.get("county"):
        payload[field_map["county"]] = county_id

    exact_field = field_map.get("exact")
    if exact_field:
        payload[exact_field] = "on" if exact else ""

    submit_name = field_map.get("submit")
    if submit_name:
        payload[submit_name] = field_map.get("submit_value", "Search")

    if not any(
        key in payload
        for key in (
            field_map.get("street_name"),
            field_map.get("street_number"),
        )
        if key
    ):
        fallback = parts.get("street_name") or parts.get("street_number") or ""
        text_field = field_map.get("address_text")
        if text_field and fallback:
            payload[text_field] = fallback

    return payload


def _discover_field_map(form: Tag) -> Dict[str, str]:
    mapping: Dict[str, str] = {}

    for element in form.find_all(["input", "select", "textarea"]):
        name = element.get("name")
        if not name:
            continue
        token = name.lower().replace("$", "")
        element_id = (element.get("id") or "").lower()

        if element.get("type") in {"submit", "button"}:
            value = element.get("value") or ""
            if "search" in token or "search" in value.lower():
                mapping["submit"] = name
                mapping["submit_value"] = value or "Search"
            continue

        if element.get("type") == "checkbox" and "exact" in token:
            mapping["exact"] = name
            continue

        if "streetnumber" in token or "strnumber" in token or "txtstrno" in token:
            mapping["street_number"] = name
        elif "streetname" in token or "txtstreet" in token:
            mapping["street_name"] = name
        elif "direction" in token or "strdir" in token:
            mapping["direction"] = name
        elif "county" in token or name == "intCountyID":
            mapping["county"] = name
        elif "address" in token and element.get("type") in {None, "text"}:
            mapping.setdefault("address_text", name)
        elif "address" in element_id and element.get("type") in {None, "text"}:
            mapping.setdefault("address_text", name)

    if "submit" not in mapping:
        for element in form.find_all("input", {"type": "submit"}):
            name = element.get("name")
            if name:
                mapping["submit"] = name
                mapping["submit_value"] = element.get("value") or "Search"
                break

    return mapping


def parse_pt61_results_html(html: str) -> List[PT61Transfer]:
    soup = BeautifulSoup(html or "", "html.parser")
    transfers: List[PT61Transfer] = []

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if len(rows) < 2:
            continue
        header_cells = [
            cell.get_text(" ", strip=True).lower()
            for cell in rows[0].find_all(["th", "td"])
        ]
        if not header_cells:
            continue
        if not any(
            keyword in " ".join(header_cells)
            for keyword in ("consideration", "sale", "buyer", "seller", "address")
        ):
            continue

        for row in rows[1:]:
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all("td")]
            if len(cells) < 3:
                continue
            transfer = _row_to_transfer(cells, header_cells)
            if transfer:
                transfers.append(transfer)

    return transfers


def _row_to_transfer(cells: List[str], headers: List[str]) -> Optional[PT61Transfer]:
    if not any(cells):
        return None

    data = {headers[i]: cells[i] for i in range(min(len(headers), len(cells)))}
    joined = " ".join(cells).lower()
    if "no records" in joined or "no results" in joined:
        return None

    def pick(*keywords: str) -> Optional[str]:
        for key, value in data.items():
            if any(word in key for word in keywords):
                return value or None
        return None

    consideration_raw = pick("consideration", "value", "amount", "price")
    consideration = (
        _parse_consideration(consideration_raw) if consideration_raw else None
    )
    if consideration is None:
        for cell in cells:
            consideration = _parse_consideration(cell)
            if consideration is not None:
                break

    return PT61Transfer(
        sale_date=pick("sale", "date", "filed"),
        consideration=consideration,
        property_address=pick("property", "address", "location"),
        buyer=pick("buyer", "grantee"),
        seller=pick("seller", "grantor"),
        document_number=pick("document", "instrument", "doc"),
        county=pick("county"),
        raw_cells=cells,
    )


def _parse_consideration(value: str) -> Optional[int]:
    if not value:
        return None
    match = CONSIDERATION_PATTERN.search(value.replace(" ", ""))
    if not match:
        return None
    clean = match.group(0).replace("$", "").replace(",", "")
    try:
        return int(float(clean))
    except ValueError:
        return None


def latest_transfer_price(transfers: List[PT61Transfer]) -> Optional[int]:
    """Best-effort sale price from the newest transfer with a consideration."""
    priced = [t for t in transfers if t.consideration]
    if not priced:
        return None
    return priced[0].consideration


_gsccca_client: Optional[GSCCCAClient] = None


def get_gsccca_client() -> GSCCCAClient:
    global _gsccca_client
    if _gsccca_client is None:
        _gsccca_client = GSCCCAClient()
    return _gsccca_client
