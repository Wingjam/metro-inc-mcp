"""Purchase history of the logged-in account: products bought online, the online order list, one order.

- Purchased products: the "Mes achats rapides" grid (`SitePaths.purchases`, search tile markup) with
  `customFilter=:quickshop:My Purchases`. Without the filter the page mixes in "Mes essentiels" and the personal
  flyer (on Metro it showed a product the user never bought, 2026-11-14). Pages: `<purchases>-page-N`.
  Only online orders count: in-store purchases do not show up.
- Orders: `SitePaths.orders` (first page, 20 orders) and `<orders>/details/<number>`. An unknown order number
  answers HTTP 500 ("Erreur Serveur").
"""

from __future__ import annotations

import re

from .auth import AuthManager
from .client import GroceryClient
from .config import Language
from .errors import GroceryError, UpstreamError
from .models import Order, OrderList, PurchasedProducts
from .parsing.orders import parse_order_details, parse_order_list
from .parsing.products import parse_search_page

PURCHASES_FILTER = {"sortOrder": "relevance", "customFilter": ":quickshop:My Purchases"}
_ORDER_NUMBER = re.compile(r"^\d{1,20}$")


class OrderNotFound(GroceryError):
    def __init__(self, number: str) -> None:
        super().__init__(f"Order {number} was not found on this account. Call list_orders for the order numbers.")


class HistoryService:
    def __init__(self, client: GroceryClient, auth: AuthManager) -> None:
        self.client = client
        self.auth = auth

    async def purchased_products(self, page: int = 1, language: Language | None = None) -> PurchasedProducts:
        lang = self.client.settings.resolve_language(language)
        base = self.client.settings.paths(lang).purchases
        path = base if page <= 1 else f"{base}-page-{page}"
        html = await self.auth.get_account_page(path, params=PURCHASES_FILTER)
        total, products = parse_search_page(html, self.client.base_url)
        return PurchasedProducts(language=lang, page=max(page, 1), total=total, products=products)

    async def list_orders(self, language: Language | None = None) -> OrderList:
        lang = self.client.settings.resolve_language(language)
        html = await self.auth.get_account_page(self.client.settings.paths(lang).orders)
        return OrderList(language=lang, orders=parse_order_list(html))

    async def view_order(self, order_number: str, language: Language | None = None) -> Order:
        number = order_number.strip()
        if not _ORDER_NUMBER.match(number):
            raise OrderNotFound(order_number)
        lang = self.client.settings.resolve_language(language)
        try:
            html = await self.auth.get_account_page(f"{self.client.settings.paths(lang).orders}/details/{number}")
        except UpstreamError as e:
            if e.status in (404, 500):
                raise OrderNotFound(number) from e
            raise
        return parse_order_details(html, number, lang)
