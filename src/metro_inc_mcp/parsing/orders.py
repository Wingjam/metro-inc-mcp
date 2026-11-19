"""Online order history: the order list ("Mes commandes en ligne") and one order's details page.

Order list (`/mon-compte/mes-commandes`, `/en/my-account/my-orders`), one `div.oh-order` per order:
`h2` 'Samedi 14 novembre 2026', `.order--info__header` 'Cueillette - <span>Super C Victoriaville</span>
<span class="nowrap"> - 81,68 $</span>', `.order-numb` 'Commande no 09364128', `.order-status` 'Complété', and
links to `<orders>/details/<number>`. With no order, `.list-empty-label` loses its `hide` class.

Details page (`<orders>/details/<number>`): header blocks `.service__choice.order-status` / `.choice--pickup` /
`.choice--timeslot`, then one `div.product-card--checkout` per line with `data-ordered-qty` (ordered), `data-qty`
(picked: units, `0` when the store had none, or the real weight in `data-unit-name` 'g' for products sold by
weight), `.pc--first-line[data-main-price]` (ordered price, dot decimal), `.pc--subtotal[data-subtotal-price]`
(charged), `.pc--replacement-product` ('Produit non disponible' / 'Unavailable product'). A weighted product
ordered 3 times has 3 lines, one per tray. Totals: `var checkoutCartSummary` with `inOrderDetails: true`.
Verified on Super C 2026-11-14 (one pickup order).
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from selectolax.lexbor import LexborHTMLParser, LexborNode

from ..errors import SiteChanged
from ..models import CartItem, Order, OrderLine, OrderSummary
from .cart import parse_summary, summary_totals
from .prices import clean_text, parse_amount

_DETAILS_NUMBER = re.compile(r"/details/(\d+)")


def _text(node: LexborNode | None, selector: str | None = None) -> str | None:
    if node is not None and selector:
        node = node.css_first(selector)
    return clean_text(node.text(separator=" ")) if node is not None else None


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None


def _decimal(value: str | None) -> Decimal | None:
    try:
        return Decimal(value) if value not in (None, "") else None
    except InvalidOperation:
        return None


def parse_order_list(html: str) -> list[OrderSummary]:
    tree = LexborHTMLParser(html)
    orders = []
    for node in tree.css(".oh-order"):
        link = node.css_first("a[href*='/details/']")
        m = _DETAILS_NUMBER.search(link.attributes.get("href") or "") if link else None
        number = m.group(1) if m else re.sub(r"\D", "", _text(node, ".order-numb") or "")
        if not number:
            raise SiteChanged("order number in the order list")
        header = node.css_first(".order--info__header")
        service = None
        if header is not None:
            # The service is the header's own text before the store span: 'Cueillette\xa0- '
            own = clean_text(header.text(deep=False).replace("\xa0", " "))
            service = clean_text((own or "").strip(" -")) or None
        spans = header.css("span") if header is not None else []
        store = next((_text(s) for s in spans if "nowrap" not in (s.attributes.get("class") or "")), None)
        total = header.css_first("span.nowrap") if header is not None else None
        orders.append(OrderSummary(
            order_number=number,
            date=_text(node, "h2"),
            service=service,
            store_name=store,
            total=parse_amount(_text(total)),
            status=_text(node, ".order-status"),
        ))
    return orders


def _size(card: LexborNode) -> str | None:
    """First `.pc--small-info` that is not the substitution note (that one also has class `pt-4`), else the
    approximate weight of produce sold by weight (`.pi--unit`: '300 g env.')."""
    for node in card.css(".pc--small-info"):
        if "pt-4" not in (node.attributes.get("class") or "").split() and _text(node):
            return _text(node)
    return _text(card, ".pi--unit")


def parse_order_line(card: LexborNode, language: str = "fr") -> OrderLine:
    a = card.attributes
    weighted = a.get("data-is-weighted") == "true"
    picked = _int(a.get("data-qty"))
    price_node = card.css_first(".pc--first-line[data-main-price]") or card.css_first("[data-main-price]")
    subtotal_node = card.css_first(".pc--subtotal[data-subtotal-price]")
    unit = clean_text(a.get("data-unit-name"))
    return OrderLine(
        code=a.get("data-product-code") or "",
        name=_text(card, ".pc--title") or clean_text(a.get("data-product-name")) or "",
        brand=clean_text(a.get("data-product-brand")),
        size=_size(card),
        quantity=_int(a.get("data-ordered-qty")) or 0,
        price=_decimal(price_node.attributes.get("data-main-price")) if price_node else None,
        line_total=(_decimal(subtotal_node.attributes.get("data-subtotal-price")) if subtotal_node
                    else parse_amount(_text(card, ".pc--subtotal"))),
        available=picked != 0,
        is_weighted=weighted,
        weight=f"{picked} {unit}" if weighted and picked and unit else None,
        note=_text(card, ".pc--replacement-product"),
        category=clean_text(a.get("data-product-category-en" if language == "en" else "data-product-category")
                            or a.get("data-product-category")),
    )


def _service_text(tree: LexborHTMLParser, selector: str) -> str | None:
    """'.info__text' of a header block; for the status block only the date ('Commandé le : <date>')."""
    node = tree.css_first(f".service__summary {selector} .info__text")
    return _text(node, ".d-inline-block") or _text(node) if node is not None else None


def parse_order_details(html: str, order_number: str, language: str) -> Order:
    tree = LexborHTMLParser(html)
    lines, seen = [], set()
    for card in tree.css(".product-card--checkout[data-ordered-qty]"):
        entry = card.attributes.get("data-cart-entry")
        if entry is not None and entry in seen:
            continue
        seen.add(entry)
        lines.append(parse_order_line(card, language))
    if tree.css_first(".service__summary") is None and not lines:
        raise SiteChanged("order details (.service__summary and product cards)")

    status = tree.css_first(".service__summary .order-status .info__title span")
    pickup = tree.css_first(".service__summary .choice--pickup, .service__summary .choice--delivery")
    store_text = pickup.css_first(".info__text") if pickup else None
    store_name = _text(store_text, ".text__main") if store_text else None
    address = None
    if store_text is not None:
        rest = [_text(s) for s in store_text.iter()
                if s.tag == "span" and "text__main" not in (s.attributes.get("class") or "")]
        address = clean_text(" ".join(r for r in rest if r)) or None

    quantities: dict[str, int] = {}
    for line in lines:
        quantities[line.code] = quantities.get(line.code, 0) + line.quantity
    price_lines, subtotal, total = summary_totals(parse_summary(html, required=bool(lines)))
    return Order(
        order_number=order_number,
        language=language,
        status=_text(status),
        ordered_on=_service_text(tree, ".order-status"),
        service=_text(pickup, ".info__title") if pickup else None,
        store_name=store_name,
        store_address=address,
        timeslot=_service_text(tree, ".choice--timeslot"),
        lines=lines,
        subtotal=subtotal,
        total=total,
        price_lines=price_lines,
        reorder_items=[CartItem(product_code=code, quantity=min(q, 99)) for code, q in quantities.items() if q > 0],
    )
