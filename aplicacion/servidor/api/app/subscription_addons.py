"""Monthly packs granted by entitlements; contact requests grant no access."""

from decimal import Decimal
import json
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

PackCount = Annotated[int, Field(strict=True, ge=1, le=100)]

class AddonSelection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    addons: dict[str, PackCount] = Field(default_factory=dict, max_length=2)
    base_plan: str = 'free'
    audience: Literal['person', 'company'] | None = None
    personas: int = Field(default=10, strict=True, ge=1, le=1_000_000)

    @classmethod
    def validate_selection(cls, connection, selected):
        products = connection.execute('SELECT * FROM entitlement_addon_products WHERE active ORDER BY code').fetchall()
        by_code = {p['code']: p for p in products}
        if any(code not in by_code or type(count) is not int or not 1 <= count <= 100
               for code, count in selected.items()):
            raise HTTPException(422, 'Elegí add-ons activos y cantidades enteras de 1 a 100.')
        return by_code


def recommend(connection, selected, base_plan='free', audience=None, personas=10):
    catalog = AddonSelection.validate_selection(connection, selected)
    total = sum((catalog[code]['price_usd'] * count for code, count in selected.items()), Decimal(0))
    plans = connection.execute('''SELECT p.*,array_agg(pp.product_code) AS products
        FROM entitlement_plans p JOIN entitlement_plan_products pp ON pp.plan_code=p.code
        GROUP BY p.code ORDER BY p.price_usd NULLS LAST''').fetchall()
    base = next((p for p in plans if p['code'] == base_plan), None)
    if base is None:
        raise HTTPException(422, 'El plan base no existe.')
    audience = audience or base['audience']
    if audience == 'company':
        from .plan_pricing import quote_pro
        quote = quote_pro(connection, personas)
        plans = [{**p, 'price_usd': quote.price_usd} if p['code'] == 'pro' and quote else p for p in plans]
    wanted = {catalog[code]['product_code'] for code in selected}
    candidates = [p for p in plans if wanted and p['audience'] == audience and p['code'] != base_plan
                  and p['price_usd'] is not None and p['price_usd'] > ((base['price_usd'] or 0) if audience == base['audience'] else 0)
                  and wanted <= set(p['products'])
                  and all(p[product + '_limit'] is None for product in wanted)]
    plan = candidates[0] if candidates and total >= candidates[0]['price_usd'] else None
    return {'total_usd': total, 'recommended_plan': None if plan is None else
            {'code': plan['code'], 'name': plan['name'], 'price_usd': plan['price_usd']}}


def active_packs(connection, subscriber_id, product):
    if subscriber_id is None:
        return []
    return connection.execute('''SELECT p.*,p.quota-count(u.usage_id)::integer AS remaining
        FROM hooklight_addon_periods(%s) p
        LEFT JOIN entitlement_addon_usage u ON u.addon_id=p.id AND u.period_start=p.period_start
        WHERE p.product_code=%s
        GROUP BY p.id,p.product_code,p.quota,p.period_start,p.period_end
        ORDER BY p.period_end,p.id''', (subscriber_id, product)).fetchall()


def balances(base_remaining, packs, base_renewal=None):
    remaining = sum(max(0, p['remaining']) for p in packs)
    return dict(base_remaining=base_remaining, addon_remaining=remaining,
                addon_limit=sum(p['quota'] for p in packs),
                next_renewal_at=min([p['period_end'] for p in packs] +
                                    ([base_renewal] if base_renewal else []), default=None))


def allocate(connection, product, usage_id, base_remaining, packs):
    if base_remaining is None or base_remaining > 0:
        return
    pack = next((p for p in packs if p['remaining'] > 0), None)
    if pack is None:
        raise HTTPException(409, 'La cuota cambió. Volvé a consultar el saldo.')
    connection.execute('''INSERT INTO entitlement_addon_usage(product_code,usage_id,addon_id,period_start)
        VALUES(%s,%s,%s,%s)''', (product, usage_id, pack['id'], pack['period_start']))


def register_routes(router, database, admin, authority, lock_catalog, audit):
    @router.get('/v1/plans/addons')
    def catalog():
        with database() as c:
            c.read_only = True
            return c.execute('SELECT * FROM entitlement_addon_products WHERE active ORDER BY code').fetchall()

    @router.post('/v1/plans/addons/recommendation')
    def recommendation(payload: AddonSelection):
        with database() as c:
            c.read_only = True
            return recommend(c, payload.addons, payload.base_plan, payload.audience, payload.personas)

    @router.get('/v1/plans/addons/recommendation')
    def recommendation_read(selection: str = Query(default='{}', max_length=4096), base_plan: str = 'free',
                            audience: Literal['person', 'company'] | None = None,
                            personas: int = Query(default=10, ge=1, le=1_000_000)):
        try:
            selected = json.loads(selection)
            if not isinstance(selected, dict) or len(selected) > 2:
                raise ValueError()
        except (ValueError, TypeError):
            raise HTTPException(422, 'La selección de add-ons no es válida.') from None
        with database() as c:
            c.read_only = True
            return recommend(c, selected, base_plan, audience, personas)

    class Grant(BaseModel):
        model_config = ConfigDict(extra='forbid')
        addon_code: str
        quantity: int = Field(default=1, strict=True, ge=1, le=100)
        reason: str = Field(min_length=3, max_length=300)

    @router.post('/v1/administration/entitlements/subscribers/{sid}/addons', status_code=201)
    def grant(sid: UUID, payload: Grant, principal=Depends(admin)):
        with database() as c:
            authority(c, principal)
            lock_catalog(c)
            subscriber = c.execute('SELECT * FROM entitlement_subscribers WHERE id=%s FOR UPDATE', (sid,)).fetchone()
            if not subscriber or not subscriber['active'] or not subscriber['plan_code']:
                raise HTTPException(409, 'El suscriptor debe tener un plan activo.')
            product = AddonSelection.validate_selection(c, {payload.addon_code: payload.quantity})[payload.addon_code]
            row = c.execute('''INSERT INTO entitlement_subscriber_addons
                (id,subscriber_id,addon_code,quantity,quota,period_start,period_end)
                VALUES(%s,%s,%s,%s,%s,now(),now()+interval '1 month') RETURNING *''',
                (uuid4(), sid, payload.addon_code, payload.quantity, product['quota'] * payload.quantity)).fetchone()
            audit(c, principal, 'addon.grant', str(sid), None, row, payload.reason)
            return row

    @router.get('/v1/administration/entitlements/subscribers/{sid}/addons')
    def granted(sid: UUID, principal=Depends(admin)):
        with database() as c:
            authority(c, principal)
            return c.execute('SELECT * FROM entitlement_subscriber_addons WHERE subscriber_id=%s ORDER BY period_start,id', (sid,)).fetchall()

    class Cancel(BaseModel):
        model_config = ConfigDict(extra='forbid')
        reason: str = Field(min_length=3, max_length=300)

    @router.post('/v1/administration/entitlements/subscribers/{sid}/addons/{aid}/cancel')
    def cancel(sid: UUID, aid: UUID, payload: Cancel, principal=Depends(admin)):
        with database() as c:
            authority(c, principal)
            lock_catalog(c)
            c.execute('SELECT id FROM entitlement_subscribers WHERE id=%s FOR UPDATE', (sid,))
            before = c.execute('SELECT * FROM entitlement_subscriber_addons WHERE id=%s AND subscriber_id=%s FOR UPDATE', (aid, sid)).fetchone()
            if before is None:
                raise HTTPException(404, 'Add-on inexistente.')
            after = c.execute("UPDATE entitlement_subscriber_addons SET status='cancelled' WHERE id=%s RETURNING *", (aid,)).fetchone()
            audit(c, principal, 'addon.cancel', str(sid), before, after, payload.reason)
            return after
