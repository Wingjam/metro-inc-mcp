"""Order history parsers (synthetic fixtures with the markup of the Super C order pages) and history paths."""

from decimal import Decimal

import pytest

from metro_inc_mcp.config import BANNERS
from metro_inc_mcp.models import CartItem
from metro_inc_mcp.parsing.orders import parse_order_details, parse_order_list


@pytest.mark.parametrize(("lang", "day", "service", "total_status"), [
    ("fr", "Mardi 3 novembre 2026", "Cueillette", "Complété"),
    ("en", "Tuesday November 3, 2026", "Pickup", "Complete"),
])
def test_parse_order_list(page, lang, day, service, total_status):
    [order] = parse_order_list(page(f"orders-{lang}.html"))
    assert (order.order_number, order.date, order.service, order.store_name, order.total, order.status) == (
        "01234567", day, service, "Super C Drummondville", Decimal("32.45"), total_status)


def test_empty_order_list():
    html = '<div class="list-empty-label pb-1"><span>Vous n\'avez pas d\'historique</span></div><div class="oh-orders"></div>'
    assert parse_order_list(html) == []


def test_parse_order_details_fr(page):
    order = parse_order_details(page("order-fr.html"), "01234567", "fr")
    assert (order.status, order.ordered_on, order.service, order.store_name, order.timeslot) == (
        "Complété", "Lundi 2 novembre 2026", "Cueillette en magasin", "Super C Drummondville", "Mardi 3 nov., 13h - 14h")
    assert order.store_address == "565, Boul. Saint-Joseph, Drummondville, J2C 2B4"
    assert (order.subtotal, order.total) == (Decimal("32.45"), Decimal("32.45"))
    assert [p.description for p in order.price_lines] == ["Sous-total", "Frais d'assemblage +tx"]
    assert sum(line.line_total for line in order.lines) == order.subtotal

    beef1, beef2, milk, butter, banana = order.lines
    # A product sold by weight ordered twice has one line per tray, each with its real weight and price.
    assert (beef1.code, beef1.quantity, beef1.is_weighted, beef1.weight, beef1.price, beef1.line_total) == (
        "201758", 1, True, "1210 g", Decimal("9.90"), Decimal("11.98"))
    assert (beef2.weight, beef2.line_total, beef1.size) == ("980 g", Decimal("9.70"),
                                                            "Une barquette contient en moyenne 1000 g")
    assert (milk.brand, milk.size, milk.available, milk.note, milk.category) == (
        "Québon", "4 L", True, None, "Produits laitiers et œufs")
    # Not in stock at pickup: not charged, ordered price kept.
    assert (butter.quantity, butter.available, butter.price, butter.line_total, butter.note) == (
        2, False, Decimal("6.19"), Decimal(0), "Produit non disponible")
    assert (banana.size, banana.weight, banana.quantity) == ("720 g env.", "780 g", 6)
    assert order.reorder_items == [CartItem(product_code="201758", quantity=2),
                                   CartItem(product_code="055872026016", quantity=1),
                                   CartItem(product_code="059749894784", quantity=2),
                                   CartItem(product_code="4011", quantity=6)]


def test_parse_order_details_en(page):
    order = parse_order_details(page("order-en.html"), "01234567", "en")
    assert (order.status, order.ordered_on, order.service, order.timeslot) == (
        "Complete", "Monday November 2, 2026", "Pick up in store", "Tuesday Nov. 3, 1PM - 2PM")
    assert [line.name for line in order.lines[2:4]] == ["2% Milk", "Salted Butter"]
    assert order.lines[0].category == "Meat & Poultry"
    assert order.lines[3].note == "Unavailable product"
    assert order.total == Decimal("32.45")


@pytest.mark.parametrize(("banner", "lang", "purchases", "orders"), [
    # From each site's account menu and language switch (2026-11-14).
    ("superc", "fr", "/mes-achats", "/mon-compte/mes-commandes"),
    ("superc", "en", "/en/my-purchases", "/en/my-account/my-orders"),
    ("metro", "fr", "/epicerie-en-ligne/mes-achats", "/mon-compte/mes-commandes"),
    ("metro", "en", "/en/online-grocery/my-purchases", "/en/my-account/my-orders"),
    ("foodbasics", "en", "/my-purchases", "/my-account/my-orders"),
    ("jeancoutu", "fr", "/magasiner/mes-achats", "/magasiner/mon-compte/mes-commandes"),
    ("jeancoutu", "en", "/en/shop/my-purchases", "/en/shop/my-account/my-orders"),
])
def test_history_paths(banner, lang, purchases, orders):
    paths = BANNERS[banner].paths[lang]
    assert (paths.purchases, paths.orders) == (purchases, orders)
