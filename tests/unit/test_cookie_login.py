"""Tests for Playwright portal login helpers."""

from app.scrapers.cookie_loader import save_cookies_to_file
from app.scrapers.portal_login import (
    get_portal_login_target,
    login_session_ready,
    filter_cookies_for_target,
)


def test_login_session_ready_with_enough_cookies():
    target = get_portal_login_target("realtor")
    cookies = [
        {"name": f"c{i}", "value": "v", "domain": ".realtor.com", "path": "/"}
        for i in range(5)
    ]
    assert login_session_ready(
        current_url="https://www.realtor.com/realestateandhomes-search/Brookhaven_GA",
        page_text="<html>listings</html>",
        cookies=cookies,
        target=target,
    )


def test_login_session_ready_rejects_login_url():
    target = get_portal_login_target("zillow_brookhaven")
    cookies = [
        {"name": f"c{i}", "value": "v", "domain": ".zillow.com", "path": "/"}
        for i in range(6)
    ]
    assert not login_session_ready(
        current_url="https://www.zillow.com/user/acct/login/",
        page_text="<html>login</html>",
        cookies=cookies,
        target=target,
    )


def test_filter_cookies_for_target():
    target = get_portal_login_target("realtor")
    cookies = [
        {"name": "a", "value": "1", "domain": "www.realtor.com"},
        {"name": "b", "value": "2", "domain": ".example.com"},
    ]
    filtered = filter_cookies_for_target(cookies, target)
    assert len(filtered) == 1
    assert filtered[0]["name"] == "a"


def test_save_cookies_to_file(tmp_path):
    path = tmp_path / "realtor.json"
    save_cookies_to_file(
        path, [{"name": "sid", "value": "x", "domain": ".realtor.com"}]
    )
    assert path.is_file()
    assert '"sid"' in path.read_text(encoding="utf-8")
