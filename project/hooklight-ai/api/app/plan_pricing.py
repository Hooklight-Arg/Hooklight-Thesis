"""Commercial estimates in USD, using the configured Pro size tiers."""

from decimal import Decimal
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
