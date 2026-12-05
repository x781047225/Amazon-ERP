"""Filtered, cross-page Listing totals; local data only, with explicit missing values."""
from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace
from sqlalchemy import select,func,case,and_
from .models import Listing,ListingInventory,ProductLink,Order,Item,SyncJob,now
from .listing_query import PERIODS,boundaries,interval
from .listing_business import inventory_values,sales
from .listing_local_inventory import enrich as local_inventory
from .listing_metrics import advertising_context,advertising_info


def total(values):
 known=[v for v in values if v is not None]
 return {'value':sum(known) if known or not values else None,'missing':len(values)-len(known)}


def summarize(db,filters):
 at=now()
 query=select(Listing.id,Listing.store,Listing.marketplace,Listing.sku,Listing.asin,Listing.listing_data['summaries'].label('summaries'),ListingInventory,ProductLink.product_id).outerjoin(ListingInventory,ListingInventory.listing_pk==Listing.id).outerjoin(ProductLink,ProductLink.listing_pk==Listing.id).where(*filters)
 rows=[];inventory=[]
 for lid,store,market,sku,asin,summaries,inv,pid in db.execute(query):
  row=SimpleNamespace(id=lid,store=store,marketplace=market,sku=sku,asin=asin,listing_data={'summaries':summaries or []},product_id=pid)
  rows.append(row);inventory.append(inventory_values(row,inv))
 out={'scope':'filtered','total':len(rows),'as_of':at,'sales':{},'inventory':{},'advertising':[],'advertising_unavailable':0}
 for key in ['available','receiving','transfer','processing','shipped']:
  out['inventory'][key]=total([v[key] for v in inventory])
 out['inventory_stale']=sum(bool(v['stale'] or v['error']) for v in inventory)
 # Local stock is shared by all marketplace listings linked to a store/product pair.
 local=[{} for _ in rows];local_inventory(db,rows,local);seen=set();values=[]
 for row,value in zip(rows,local):
  key=(row.store,row.product_id) if row.product_id is not None else ('unlinked',row.id)
  if key in seen:continue
  seen.add(key);values.append(value['local_inventory']['available'])
 out['inventory']['local']=total(values)
 selected=select(Listing.store,Listing.marketplace,Listing.sku,Listing.asin).where(*filters).distinct().subquery()
 starts,_=boundaries(at,'30')
 # Aggregate recent orders first, so the filtered Listing join cannot multiply raw order rows.
 recent=select(Order.store.label('store'),Order.marketplace.label('marketplace'),Item.sku.label('sku'),Item.asin.label('asin'),*[func.sum(case((interval(at,k),Item.quantity),else_=0)).label('units_'+k) for k in PERIODS]).select_from(Item).join(Order).where(Order.status.notin_(['CANCELLED','CANCELED']),Order.purchased_at>=min(starts.values()),Order.purchased_at<at).group_by(Order.store,Order.marketplace,Item.sku,Item.asin).subquery()
 sums=db.execute(select(*[func.coalesce(func.sum(recent.c['units_'+k]),0) for k in PERIODS]).select_from(recent).join(selected,and_(*[selected.c[k]==recent.c[k] for k in ['store','marketplace','sku','asin']]))).one()
 stores={r.store for r in rows};asins={r.asin for r in rows if r.asin}
 jobs=list(db.scalars(select(SyncJob).where(SyncJob.store.in_(stores),SyncJob.status=='succeeded')))
 scopes={(r.store,r.marketplace):r for r in rows}
 coverage=[sales(db,r,jobs,at,[0]*5) for r in scopes.values()]
 for index,key in enumerate(PERIODS):
  out['sales'][key]={'value':int(sums[index]),'missing':sum(not meta['values'][key]['complete'] for meta in coverage)}
 context=advertising_context(db,stores,asins,at)
 ad_scopes={(r.store,r.marketplace,r.asin):r for r in rows}
 groups=defaultdict(lambda:defaultdict(list))
 for row in ad_scopes.values():
  info=advertising_info(row,*context,at)
  if not row.asin or not info['currency']:
   out['advertising_unavailable']+=1;continue
  for key,entry in info['values'].items():
   groups[info['currency']][key].append(Decimal(entry['amount']) if entry['amount'] is not None else None)
 for currency,periods in sorted(groups.items()):
  values={key:total(entries) for key,entries in periods.items()}
  for value in values.values():
   if value['value'] is not None:value['value']=str(Decimal(value['value']).quantize(Decimal('.01')))
  out['advertising'].append({'currency':currency,'values':values})
 return out
