"""Batch local stock lookup by linked product and warehouse store binding.
ORM warehouse permissions still apply; no remote requests or SKU guesses.
"""
from collections import defaultdict
from sqlalchemy import select,func,or_
from .models import ProductLink
from .warehouse_models import Warehouse,StockLot

def enrich(db,rows,results):
 if not rows:return
 links=dict(db.execute(select(ProductLink.listing_pk,ProductLink.product_id).where(ProductLink.listing_pk.in_([r.id for r in rows]))).all())
 warehouses=defaultdict(list)
 for w in db.scalars(select(Warehouse).where(Warehouse.store.in_({r.store for r in rows})).order_by(Warehouse.id)):
  warehouses[w.store].append(w)
 ids=[w.id for group in warehouses.values() for w in group]
 balances={}
 if ids and links:
  query=select(StockLot.warehouse_id,StockLot.product_id,func.sum(StockLot.quantity-StockLot.locked)).where(StockLot.warehouse_id.in_(ids),StockLot.product_id.in_(set(links.values())),or_(StockLot.source!='purchase_pending',StockLot.pending>0)).group_by(StockLot.warehouse_id,StockLot.product_id)
  balances={(wid,pid):int(qty) for wid,pid,qty in db.execute(query)}
 for row,out in zip(rows,results):
  pid=links.get(row.id);bound=warehouses[row.store]
  reason='unlinked_product' if pid is None else 'no_accessible_warehouse' if not bound else None
  out['local_inventory']={'available':None if reason else sum(balances.get((w.id,pid),0) for w in bound),'reason':reason,'warehouses':[] if reason else [{'id':w.id,'name':w.name,'available':balances.get((w.id,pid),0)} for w in bound]}
