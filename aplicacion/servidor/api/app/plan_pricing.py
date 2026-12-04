"""Commercial estimates in USD, using the configured Pro size tiers."""

from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from pydantic import BaseModel


class ProQuote(BaseModel):
    plan_code: Literal['pro']
    currency: Literal['USD'] = 'USD'
    personas: int
    min_personas: int
    max_personas: int | None
    base_usd: Decimal
    adicional_por_persona: Decimal
    umbral_adicional: int | None
    price_usd: Decimal


def quote_pro(connection, personas: int) -> ProQuote | None:
    if type(personas) is not int or personas < 1:
        raise ValueError('Ingresá una cantidad entera positiva de personas.')

    tier = connection.execute('''
        SELECT plan_code, min_personas, max_personas, base_usd, adicional_por_persona, umbral_adicional,
            base_usd + adicional_por_persona * greatest(%(size)s - umbral_adicional, 0) AS price_usd
        FROM entitlement_plan_price_tiers
        WHERE plan_code='pro' AND min_personas <= %(size)s
          AND (max_personas IS NULL OR max_personas >= %(size)s)
    ''', {'size': personas}).fetchone()
    return ProQuote(personas=personas, **tier) if tier else None


COMPANY_PRODUCTS = {'verify': 'Verify', 'guard': 'Guard', 'academy': 'Academy', 'simulation': 'Simulator'}


def pro_savings(pro_price, product_prices):
    """Compare the same monthly team scope, keeping decimal currency arithmetic."""
    if pro_price is None or any(price is None for price in product_prices):
        return None
    total = sum(product_prices, Decimal(0))
    difference = total - pro_price
    return dict(standalone_total_usd=total, savings_usd=difference,
                savings_percent=((difference / total * 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                                 if total else None))


def quote_company(connection, personas):
    quote = quote_pro(connection, personas)
    if quote is None:
        return None
    contact = quote.max_personas is None
    prices = {} if contact else {row['product_code']: row['price_usd'] for row in connection.execute('''
        SELECT product_code,price_usd FROM entitlement_company_product_prices
        WHERE plan_code='pro' AND min_personas=%s''', (quote.min_personas,)).fetchall()}
    # An incomplete catalog must never be presented as a free or cheaper offer.
    if not contact and set(prices) != set(COMPANY_PRODUCTS):
        return None
    label = (f'más de {quote.min_personas - 1} empleados' if contact else f'hasta {quote.max_personas} empleados' if quote.min_personas == 1
             else f'{quote.min_personas}–{quote.max_personas} empleados')
    offers = [dict(code=code, name=name, price_usd=prices.get(code),
                   contact_topic='simulator' if code == 'simulation' else code)
              for code, name in COMPANY_PRODUCTS.items()]
    price = None if contact else quote.price_usd
    return dict(currency='USD', personas=personas, min_personas=quote.min_personas,
                max_personas=quote.max_personas, team_label=label, contact_required=contact,
                pro_price_usd=price, products=offers,
                comparison=pro_savings(price, [offer['price_usd'] for offer in offers]))
