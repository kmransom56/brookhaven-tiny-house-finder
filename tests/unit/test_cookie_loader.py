"""Tests for cookie file loading."""

import json
from pathlib import Path

from app.scrapers.cookie_loader import (
    load_cookies_from_file,
    normalize_playwright_cookies,
    resolve_camofox_cookie_path,
)


def test_normalize_playwright_cookies():
    raw = [{"name": "sid", "value": "abc", "domain": ".realtor.com"}]
    result = normalize_playwright_cookies(raw)
    assert result == [
        {
            "name": "sid",
            "value": "abc",
            "domain": ".realtor.com",
            "path": "/",
        }
    ]


def test_load_json_cookie_file(tmp_path: Path):
    cookie_file = tmp_path / "realtor.json"
    cookie_file.write_text(
        json.dumps(
            [
                {
                    "name": "session",
                    "value": "1",
                    "domain": ".realtor.com",
                    "path": "/",
                    "secure": True,
                }
            ]
        ),
        encoding="utf-8",
    )
    cookies = load_cookies_from_file(cookie_file)
    assert len(cookies) == 1
    assert cookies[0]["name"] == "session"


def test_load_netscape_cookie_file(tmp_path: Path):
    cookie_file = tmp_path / "realtor.txt"
    cookie_file.write_text(
        "# Netscape HTTP Cookie File\n"
        ".realtor.com\tTRUE\t/\tTRUE\t1893456000\tsid\tvalue123\n",
        encoding="utf-8",
    )
    cookies = load_cookies_from_file(cookie_file)
    assert cookies[0]["name"] == "sid"
    assert cookies[0]["value"] == "value123"


def test_resolve_camofox_cookie_path_from_dir(monkeypatch, tmp_path: Path):
    from app.core.config import settings

    cookie_dir = tmp_path / "cookies"
    cookie_dir.mkdir()
    (cookie_dir / "realtor.json").write_text("[]", encoding="utf-8")
    monkeypatch.setattr(settings, "camofox_cookie_dir", str(cookie_dir))
    monkeypatch.setattr(settings, "camofox_cookie_file", None)
    resolved = resolve_camofox_cookie_path("realtor")
    assert resolved == cookie_dir / "realtor.json"
