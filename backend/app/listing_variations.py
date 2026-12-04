"""Read-only family editor data; writes use the existing per-SKU preview pipeline."""
from sqlalchemy import select,or_
from .models import Listing,ListingTemplate,ListingDraft
from .auth import require_store
from .settings import MARKETS
from .listing_editor import editor_fields,scope,EditError


def relations(row):
    return [r for group in row.listing_data.get('relationships',[]) if group.get('marketplaceId')==MARKETS[row.marketplace] for r in group.get('relationships',[]) if r.get('type')=='VARIATION']


def family(db,row,sku=''):
    require_store(row.store)
    rels=relations(row)
    parents=[x.get('parent_sku') for x in row.attributes.get('child_parent_sku_relationship',[]) if scope(x,row.marketplace) and x.get('parent_sku')]
    parents+= [sku for r in rels for sku in r.get('parentSkus',[])]
    parent_sku=parents[0] if parents else row.sku
    parent=db.scalar(select(Listing).where(Listing.store==row.store,Listing.marketplace==row.marketplace,Listing.sku==parent_sku))
    parent=parent or row
    parent_rels=relations(parent)
    known={sku for r in parent_rels for sku in r.get('childSkus',[])}
    theme=next((r.get('variationTheme',{}) for r in parent_rels if r.get('variationTheme')), {})
    theme_name=next((x.get('name') for x in parent.attributes.get('variation_theme',[]) if scope(x,parent.marketplace)),None) or theme.get('theme')
    dimensions=theme.get('attributes') or [x.lower() for x in (theme_name or '').split('/') if x]
    dimensions=[x for x in dimensions if x not in ('parentage_level','variation_theme','child_parent_sku_relationship')]
    query=select(Listing).where(Listing.store==row.store,Listing.marketplace==row.marketplace)
    if sku:
        children=list(db.scalars(query.where(Listing.sku==sku)))
        if not children:raise EditError('此店铺、此站点未找到该 SKU，请先同步商品')
        child=children[0]
        if child.id==parent.id:raise EditError('不能把父商品添加为自己的子商品')
        if child.product_type!=parent.product_type:raise EditError('该 SKU 的产品类型与父商品不同')
        other=[x.get('parent_sku') for x in child.attributes.get('child_parent_sku_relationship',[]) if scope(x,child.marketplace)]
        other += [x for r in relations(child) for x in r.get('parentSkus',[])]
        if any(x and x!=parent.sku for x in other):raise EditError('该 SKU 已属于其他父商品，请先核对原有关系')
    else:
        children=list(db.scalars(query.where(or_(Listing.sku.in_(known),Listing.attributes['child_parent_sku_relationship'].contains([{'parent_sku':parent.sku}]))).order_by(Listing.sku)))
    wanted=set(dimensions)|{'parentage_level','variation_theme','child_parent_sku_relationship','condition_type','condition_note','purchasable_offer','fulfillment_availability','main_product_image_locator'}
    result=[]
    for child in children:
        template=db.get(ListingTemplate,child.template_id) if child.template_id else None
        draft=db.get(ListingDraft,child.id)
        fields=[f for f in editor_fields(child,template) if f['key'] in wanted]
        result.append({'id':child.id,'sku':child.sku,'asin':child.asin,'image_url':child.image_url,'version':child.version,'fields':fields,'draft_revision':draft.revision if draft else 0,'draft_changes':draft.changes if draft else {},'draft_conflicts':[k for k in (draft.changes if draft else {}) if draft.base_attributes.get(k)!=child.attributes.get(k) and draft.changes[k]!=child.attributes.get(k)]})
    return {'parent_id':parent.id,'parent_sku':parent_sku,'is_parent':row.sku==parent_sku and (bool(known) or any(x.get('value')=='parent' for x in row.attributes.get('parentage_level',[]))),'theme':theme_name,'dimensions':dimensions,'children':result,'missing_skus':sorted(known-{x.sku for x in children}) if not sku else []}
