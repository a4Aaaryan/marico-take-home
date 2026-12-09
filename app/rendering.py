"""Authoritative transactional language templates; no generated prices or totals."""
from app.contracts import Cart
from app.localization import message,money


def summary_text(cart: Cart,language: str) -> str:
    parts=[message(language,'review_line',quantity=line.quantity,product=line.product_name,
        pack=line.pack_size,unit_price=money(line.unit_price_paise),line_total=money(line.line_total_paise))
        for line in cart.lines]
    return '; '.join(parts)+'. '+message(language,'review_total',total=money(cart.total_paise))
