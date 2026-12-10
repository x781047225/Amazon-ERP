"""Allocate local freight settlements to the actual contents of shipment cartons."""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, tuple_

from .auth import allowed_stores
from .models import Listing, LocalProduct, ProductLink
from .operations_models import LogisticsSettlement
from .shipping_models import ShippingPacking, ShippingTask
from .sta_models import AmazonInboundPlan, StaTask


def decimal_value(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def carton_weight(carton):
    weight = carton.get('weight') or {}
    if not weight:
        return decimal_value(carton.get('weight_kg'))
    amount = decimal_value(weight.get('value'))
    unit = weight.get('unit')
    if amount is not None and unit in ('KG', 'KILOGRAMS', 'LB', 'POUNDS'):
        return amount * Decimal('0.45359237') if unit in ('LB', 'POUNDS') else amount
    return None


def packing_sources(db, shipments):
    if not shipments:
        return {}
    stores = sorted({store for store, _ in shipments})
    sources = {}
    historical = ShippingTask.source_refs['historical_fba_id'].astext
    local = db.execute(select(ShippingTask, ShippingPacking.detail).join(
        ShippingPacking, (ShippingPacking.id == ShippingTask.packing_id)
        & (ShippingPacking.task_id == ShippingTask.id)
    ).where(ShippingTask.status != 'deleted', tuple_(ShippingTask.store, historical).in_(sorted(shipments))))
    for task, detail in local:
        key = (task.store, task.source_refs['historical_fba_id'])
        sources[key] = (detail.get('boxes', []), task.items) if key not in sources else ([], [])

    if shipments - sources.keys():
        tasks = db.scalars(select(StaTask).where(
            StaTask.store.in_(stores), StaTask.status != 'cancelled'
        ).order_by(StaTask.updated_at.desc(), StaTask.id))
        for task in tasks:
            placement = task.result.get('placementConfirmed')
            confirmed = [ship for ship in task.result.get('shipments', [])
                         if ship.get('shipmentConfirmationId')
                         and (not placement or ship.get('placementOptionId') == placement)]
            snapshot = task.snapshot or {}
            for ship in confirmed:
                key = (task.store, ship['shipmentConfirmationId'])
                if key not in shipments or key in sources:
                    continue
                boxes = ship.get('boxes') or []
                if len(confirmed) == 1 and not boxes:
                    boxes = snapshot.get('boxes') or []
                if len(confirmed) == 1 and len(boxes) == len(snapshot.get('boxes', [])) == 1:
                    carton = snapshot['boxes'][0]
                    boxes = [{**carton, **boxes[0], 'items': boxes[0].get('items') or carton.get('items')}]
                if boxes and all(box.get('items') for box in boxes):
                    sources[key] = boxes, snapshot.get('items', [])

    if shipments - sources.keys():
        plans = db.scalars(select(AmazonInboundPlan).where(
            AmazonInboundPlan.store.in_(stores)
        ).order_by(AmazonInboundPlan.synced_at.desc(), AmazonInboundPlan.inbound_plan_id))
        for plan in plans:
            for ship in plan.data.get('shipments', []):
                key = (plan.store, ship.get('shipmentConfirmationId'))
                if key in shipments and key not in sources and ship.get('boxes'):
                    sources[key] = ship['boxes'], []
    return sources


def packing_quantities(boxes):
    quantities = Counter()
    total_weight = Decimal(0)
    seen = set()
    for box in boxes:
        identity = box.get('boxId') or box.get('number')
        if identity and identity in seen:
            return None
        if identity:
            seen.add(identity)
        weight = carton_weight(box)
        if weight is None or weight <= 0 or not box.get('items'):
            return None
        # Amazon can group identical cartons. Local packing's quantity is item count.
        copies = box.get('quantity', 1) if box.get('weight') else 1
        if type(copies) is not int or copies <= 0:
            return None
        total_weight += weight * copies
        for item in box['items']:
            sku = item.get('msku') or item.get('sku')
            quantity = item.get('quantity')
            if not sku or type(quantity) is not int or quantity <= 0:
                return None
            quantities[sku] += quantity * copies
    return (quantities, total_weight) if quantities else None


def allocation_basis(db, records, sources, *, complete_only=False):
    """Return packed units and item-weight fractions, keyed by store and shipment."""
    prepared = {}
    listing_keys = set()
    product_ids = set()
    for key, market in records.items():
        boxes, items = sources.get(key, ([], []))
        packing = packing_quantities(boxes)
        if not packing or not market:
            continue
        quantities, weight = packing
        snapshot = {item['sku']: item['product_id'] for item in items
                    if item.get('sku') and item.get('product_id')}
        for sku in quantities:
            if sku in snapshot:
                product_ids.add(snapshot[sku])
            else:
                listing_keys.add((key[0], market, sku))
        prepared[key] = quantities, weight, snapshot

    links = {}
    if listing_keys:
        links = {(store, market, sku): pid for store, market, sku, pid in db.execute(
            select(Listing.store, Listing.marketplace, Listing.sku, ProductLink.product_id)
            .join(ProductLink, ProductLink.listing_pk == Listing.id)
            .where(tuple_(Listing.store, Listing.marketplace, Listing.sku).in_(sorted(listing_keys)))
        )}
        product_ids.update(links.values())
    weights = dict(db.execute(select(LocalProduct.id, LocalProduct.gross_weight_g)
                              .where(LocalProduct.id.in_(product_ids))).all()) if product_ids else {}
    result = {}
    for key, (quantities, weight, snapshot) in prepared.items():
        packed = Counter()
        for sku, quantity in quantities.items():
            product_id = snapshot.get(sku) or links.get((key[0], records[key], sku))
            if product_id is not None:
                packed[product_id] += quantity
        if complete_only and (sum(packed.values()) != sum(quantities.values())
                              or any(not weights.get(pid) or weights[pid] <= 0 for pid in packed)):
            continue
        result[key] = [
            {'product_id': pid, 'quantity': quantity,
             'fraction': str(quantity * weights[pid] / (weight * 1000))}
            for pid, quantity in sorted(packed.items()) if weights.get(pid) and weights[pid] > 0
        ]
    return result


def marketplace(country):
    return 'UK' if country == 'GB' else country


def settlement_basis(db, store, shipment_id, country, boxes):
    key = store, shipment_id
    sources = packing_sources(db, {key})
    if boxes and key not in sources:
        sources[key] = boxes, []
    return allocation_basis(db, {key: marketplace(country)}, sources, complete_only=True).get(key, [])


def freight_averages(db, product_ids=None, stores=None):
    if product_ids is not None and not product_ids:
        return {}
    scope = set(allowed_stores())
    if stores is not None:
        scope.intersection_update(stores)
    if not scope:
        return {}
    settlements = list(db.execute(select(
        LogisticsSettlement.store, LogisticsSettlement.shipment_id, LogisticsSettlement.detail
    ).where(LogisticsSettlement.store.in_(scope))))
    missing = {(store, sid): marketplace(detail.get('country') or (detail.get('channel') or {}).get('country'))
               for store, sid, detail in settlements if not detail.get('freight_basis')}
    legacy = allocation_basis(db, missing, packing_sources(db, set(missing)))
    amounts = defaultdict(lambda: Decimal(0))
    units = Counter()
    for store, shipment_id, detail in settlements:
        currency = (detail.get('channel') or {}).get('currency')
        market = marketplace(detail.get('country') or (detail.get('channel') or {}).get('country'))
        price = decimal_value(detail.get('total'))
        if not currency or not market or price is None:
            continue
        basis = detail.get('freight_basis') or legacy.get((store, shipment_id), [])
        for line in basis:
            pid = line['product_id']
            if product_ids is not None and pid not in product_ids:
                continue
            key = pid, store, market, currency
            amounts[key] += Decimal(line['fraction']) * price
            units[key] += line['quantity']
    grouped = defaultdict(list)
    for (pid, store, market, currency), amount in sorted(amounts.items()):
        grouped[pid].append({
            'store': store, 'marketplace': market, 'currency': currency,
            'average': str((amount / units[pid, store, market, currency]).quantize(Decimal('0.0001'))),
        })
    return grouped
