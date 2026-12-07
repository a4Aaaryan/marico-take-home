"""Authoritative transactional language templates; no generated prices or totals."""
from app.contracts import Cart


def summary_text(cart: Cart,language: str) -> str:
    def price(paise):
        return f"INR {paise//100}.{paise%100:02d}"
    if language=='Hindi':
        lines=[f"{line.product_name} {line.pack_size} के {line.quantity} बिक्री पैक, प्रति पैक {price(line.unit_price_paise)}, कुल {price(line.line_total_paise)}" for line in cart.lines]
        return '; '.join(lines)+f"। ऑर्डर का कुल मूल्य {price(cart.total_paise)} है। क्या मैं यह ऑर्डर दर्ज कर दूँ?"
    parts=[f"{line.quantity} sellable units of {line.product_name}, {line.pack_size}, at {price(line.unit_price_paise)} each, line total {price(line.line_total_paise)}" for line in cart.lines]
    return '; '.join(parts)+f". Total {price(cart.total_paise)}. Shall I capture this order?"
