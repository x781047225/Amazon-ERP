"""Read-only ASIN item estimates without assigning an entire mixed order to one ASIN."""
from collections import Counter
from decimal import Decimal
from types import SimpleNamespace
from sqlalchemy import select,tuple_
from .models import Item,Listing,ProductLink,LocalProduct
from .order_estimates import enrich,CURRENCIES
from .product_costs import freight
from .tax_estimates import included_vat
from . import exchange_rates


def item_estimates(db,rows,fx):
    if not rows:return {}
    counts=Counter(db.scalars(select(Item.order_pk).where(Item.order_pk.in_({o.id for o,i in rows}))))
    orders=[];items={}
    for o,i in rows:
        actual=i.amount if i.amount is not None else o.amount if counts[o.id]==1 else None
        ccy=(i.currency if i.amount is not None else o.currency) or CURRENCIES.get(o.marketplace,'EUR')
        orders.append(SimpleNamespace(id=i.id,store=o.store,marketplace=o.marketplace,status=o.status,quantity=i.quantity,amount=actual,currency=ccy,fulfilled_by=o.fulfilled_by))
        items[i.id]=[{'sku':i.sku,'asin':i.asin,'quantity':i.quantity,'amount':actual,'currency':ccy}]
    estimates=enrich(db,orders,items,queue=False)
    identities={(o.store,o.marketplace,i.sku) for o,i in rows}
    products={(l.store,l.marketplace,l.sku,l.asin):p for l,p in db.execute(select(Listing,LocalProduct).outerjoin(ProductLink,ProductLink.listing_pk==Listing.id).outerjoin(LocalProduct,LocalProduct.id==ProductLink.product_id).where(tuple_(Listing.store,Listing.marketplace,Listing.sku).in_(identities)))}
    result={};native_fx={}
    def convert(value,ccy):return exchange_rates.convert([{'amount':str(value),'currency':ccy}],fx)['amount'] if value is not None else None
    for o,i in rows:
        v=estimates[i.id];ccy=v['display_currency'];sales=v['display_amount'];profit=v['gross_profit'];partial=False
        if profit is None and sales is not None:
            # Show only the known portion; do not present missing Amazon fees as a complete margin.
            p=products.get((o.store,o.marketplace,i.sku,i.asin));cost=(p.cost_cny or Decimal(0)) if p else Decimal(0);shipping=freight(p,o.marketplace) or Decimal(0)
            if ccy not in native_fx:native_fx[ccy]=exchange_rates.snapshot(db,ccy)
            converted_cost=exchange_rates.convert([{'amount':str((cost+shipping)*i.quantity),'currency':'CNY'}],native_fx[ccy])['amount'] if cost+shipping else '0'
            if converted_cost is not None:profit=str(Decimal(sales)-included_vat(sales)-Decimal(converted_cost))
            partial=True
        result[i.id]={'sales':convert(sales,ccy),'profit':convert(profit,ccy),'estimated':v['amount_estimated'],'profit_partial':partial or profit is None,'notes':v['notes']}
    return result
