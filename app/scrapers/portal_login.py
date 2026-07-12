"""
Portal login targets for Playwright cookie harvesting.

Interactive login is the default: the operator completes sign-in and any CAPTCHA
in a headed browser; cookies are saved for Camofox import.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Pattern

from app.scrapers.camofox_fetch import CONSUMER_PORTAL_KEYS

_BLOCKED_PATTERNS = (
    re.compile(r"press\s*&\s*hold", re.I),
    re.compile(r"verify you are human", re.I),
    re.compile(r"captcha", re.I),
    re.compile(r"access to this page has been denied", re.I),
)


@dataclass(frozen=True)
class PortalLoginTarget:
    platform_key: str
    display_name: str
    login_url: str
    cookie_domains: FrozenSet[str]
    min_domain_cookies: int = 4
    success_url_patterns: tuple[Pattern[str], ...] = field(default_factory=tuple)
    post_login_url: Optional[str] = None

    def matches_domain(self, domain: str) -> bool:
        host = (domain or "").lstrip(".").lower()
        for target in self.cookie_domains:
            normalized = target.lstrip(".").lower()
            if host == normalized or host.endswith(f".{normalized}"):
                return True
        return False


PORTAL_LOGIN_TARGETS: Dict[str, PortalLoginTarget] = {
    "realtor": PortalLoginTarget(
        platform_key="realtor",
        display_name="Realtor.com",
        login_url="https://www.realtor.com/myaccount",
        cookie_domains=frozenset({"realtor.com", ".realtor.com", "www.realtor.com"}),
        min_domain_cookies=4,
        post_login_url=(
            "https://www.realtor.com/realestateandhomes-search/"
            "Brookhaven_GA/type-land"
        ),
        success_url_patterns=(
            re.compile(r"realtor\.com/(myaccount|realestateandhomes-search)", re.I),
        ),
    ),
    "zillow_brookhaven": PortalLoginTarget(
        platform_key="zillow_brookhaven",
        display_name="Zillow (Brookhaven)",
        login_url="https://www.zillow.com/user/acct/login/",
        cookie_domains=frozenset({"zillow.com", ".zillow.com", "www.zillow.com"}),
        min_domain_cookies=5,
        post_login_url="https://www.zillow.com/brookhaven-ga/land/",
        success_url_patterns=(
            re.compile(
                r"zillow\.com/(brookhaven|homedetails|homes|user/account)", re.I
            ),
        ),
    ),
    "zillow_dekalb": PortalLoginTarget(
        platform_key="zillow_dekalb",
        display_name="Zillow (DeKalb)",
        login_url="https://www.zillow.com/user/acct/login/",
        cookie_domains=frozenset({"zillow.com", ".zillow.com", "www.zillow.com"}),
        min_domain_cookies=5,
        post_login_url="https://www.zillow.com/dekalb-county-ga/land/",
        success_url_patterns=(
            re.compile(r"zillow\.com/(dekalb|homedetails|homes|user/account)", re.I),
        ),
    ),
    "loopnet": PortalLoginTarget(
        platform_key="loopnet",
        display_name="LoopNet",
        login_url="https://www.loopnet.com/cre/login",
        cookie_domains=frozenset({"loopnet.com", ".loopnet.com", "www.loopnet.com"}),
        min_domain_cookies=3,
        post_login_url=(
            "https://www.loopnet.com/search/commercial-real-estate/"
            "brookhaven-ga/for-sale/land/"
        ),
        success_url_patterns=(re.compile(r"loopnet\.com/(search|profile|cre)", re.I),),
    ),
    "loopnet_commercial": PortalLoginTarget(
        platform_key="loopnet_commercial",
        display_name="LoopNet Commercial",
        login_url="https://www.loopnet.com/cre/login",
        cookie_domains=frozenset({"loopnet.com", ".loopnet.com", "www.loopnet.com"}),
        min_domain_cookies=3,
        post_login_url=(
            "https://www.loopnet.com/search/commercial-real-estate/"
            "dekalb-county-ga/for-sale/land/"
        ),
        success_url_patterns=(re.compile(r"loopnet\.com/(search|profile|cre)", re.I),),
    ),
    "crexi": PortalLoginTarget(
        platform_key="crexi",
        display_name="Crexi",
        login_url="https://www.crexi.com/profile/sign-in",
        cookie_domains=frozenset({"crexi.com", ".crexi.com", "www.crexi.com"}),
        min_domain_cookies=3,
        post_login_url="https://www.crexi.com/properties?location=Brookhaven%2C%20GA",
        success_url_patterns=(
            re.compile(r"crexi\.com/(properties|profile|search)", re.I),
        ),
    ),
    "trulia": PortalLoginTarget(
        platform_key="trulia",
        display_name="Trulia",
        login_url="https://www.trulia.com/login/",
        cookie_domains=frozenset(
            {"trulia.com", ".trulia.com", "www.trulia.com", "zillow.com", ".zillow.com"}
        ),
        min_domain_cookies=4,
        post_login_url="https://www.trulia.com/for_sale/Brookhaven,GA/land_type/",
        success_url_patterns=(
            re.compile(r"trulia\.com/(for_sale|my_trulia|login)", re.I),
        ),
    ),
    "homes_com": PortalLoginTarget(
        platform_key="homes_com",
        display_name="Homes.com",
        login_url="https://www.homes.com/login/",
        cookie_domains=frozenset({"homes.com", ".homes.com", "www.homes.com"}),
        min_domain_cookies=3,
        post_login_url="https://www.homes.com/brookhaven-ga/land-for-sale/",
        success_url_patterns=(
            re.compile(r"homes\.com/(brookhaven|account|land)", re.I),
        ),
    ),
}


def get_portal_login_target(platform_key: str) -> PortalLoginTarget:
    target = PORTAL_LOGIN_TARGETS.get(platform_key)
    if target is None:
        supported = ", ".join(sorted(PORTAL_LOGIN_TARGETS))
        raise ValueError(
            f"Unknown portal '{platform_key}'. Supported portals: {supported}"
        )
    return target


def list_login_platform_keys() -> List[str]:
    return sorted(PORTAL_LOGIN_TARGETS)


def consumer_portal_keys_for_login() -> List[str]:
    return [key for key in list_login_platform_keys() if key in CONSUMER_PORTAL_KEYS]


def filter_cookies_for_target(
    cookies: List[dict], target: PortalLoginTarget
) -> List[dict]:
    return [
        cookie for cookie in cookies if target.matches_domain(cookie.get("domain", ""))
    ]


def login_page_looks_blocked(page_text: str) -> bool:
    sample = (page_text or "")[:6000]
    return any(pattern.search(sample) for pattern in _BLOCKED_PATTERNS)


def login_session_ready(
    *,
    current_url: str,
    page_text: str,
    cookies: List[dict],
    target: PortalLoginTarget,
) -> bool:
    if login_page_looks_blocked(page_text):
        return False

    domain_cookies = filter_cookies_for_target(cookies, target)
    if len(domain_cookies) < target.min_domain_cookies:
        return False

    url = current_url or ""
    if (
        "/login" in url.lower()
        or "/sign-in" in url.lower()
        or "/acct/login" in url.lower()
    ):
        return False

    if target.success_url_patterns:
        return any(pattern.search(url) for pattern in target.success_url_patterns)

    return True
