"""Unit tests for GSCCCA PT-61 address parsing and result extraction."""

from __future__ import annotations

from app.scrapers.gsccca_client import (
    latest_transfer_price,
    parse_address_for_pt61,
    parse_pt61_results_html,
)


def test_parse_address_for_pt61_splits_direction():
    parts = parse_address_for_pt61("1206 Windsor Pkwy NE, Brookhaven, GA 30319")
    assert parts["street_number"] == "1206"
    assert "Windsor" in parts["street_name"]
    assert parts["direction"] == "NE"


def test_parse_address_for_pt61_street_name_only_fallback():
    parts = parse_address_for_pt61("Windsor Parkway")
    assert parts["street_name"] == "Windsor Parkway"
    assert "street_number" not in parts


def test_parse_pt61_results_html_extracts_consideration():
    html = """
    <table>
      <tr>
        <th>Sale Date</th><th>Property Address</th><th>Consideration</th>
        <th>Seller</th><th>Buyer</th>
      </tr>
      <tr>
        <td>01/15/2024</td><td>1206 WINDSOR PKWY NE</td><td>$385,000</td>
        <td>SMITH LLC</td><td>JONES FAMILY TRUST</td>
      </tr>
    </table>
    """
    transfers = parse_pt61_results_html(html)
    assert len(transfers) == 1
    assert transfers[0].consideration == 385000
    assert transfers[0].sale_date == "01/15/2024"
    assert "WINDSOR" in (transfers[0].property_address or "")


def test_latest_transfer_price_picks_first_priced_row():
    from app.scrapers.gsccca_client import PT61Transfer

    transfers = [
        PT61Transfer(consideration=400000),
        PT61Transfer(consideration=200000),
    ]
    assert latest_transfer_price(transfers) == 400000
