"""Shipping destinations for the marketplaces operated by the ERP stores.

Keep UK and Germany first; use the same scope as the supported order marketplaces.
"""
from fastapi import HTTPException

COUNTRIES={
 "UK": "英国",
 "DE": "德国",
 "FR": "法国",
 "IT": "意大利",
 "ES": "西班牙",
 "NL": "荷兰",
 "BE": "比利时",
 "PL": "波兰",
 "SE": "瑞典",
 "IE": "爱尔兰",
 "AE": "阿联酋",
 "SA": "沙特阿拉伯"
}
CHANNELS={'air':'空派','truck':'卡航','rail':'铁路','sea':'海运'}
# Keep label-profile routing separate from the operating marketplace catalogue.
EU_LABEL_COUNTRIES={'DE','FR','IT','ES','NL','BE','PL','SE','IE'}

def validate_destination(country,channel):
 if not country:raise HTTPException(422,'请选择国家')
 if country not in COUNTRIES:raise HTTPException(422,'国家无效，请从下拉框选择')
 if not channel:raise HTTPException(422,'请选择渠道')
 if channel not in CHANNELS:raise HTTPException(422,'渠道无效，请选择空派、卡航、铁路或海运')

def channel_codes(value):
 values=list(dict.fromkeys(v.strip() for v in (value or '').split(',') if v.strip()))
 if any(v not in CHANNELS for v in values):raise HTTPException(422,'渠道筛选无效')
 return values

def warehouse_ids(value):
 values=list(dict.fromkeys(v.strip() for v in str(value or '').split(',') if v.strip()))
 if len(values)>500 or any(not v.isascii() or not v.isdecimal() or not 0<int(v)<=2147483647 for v in values):
  raise HTTPException(422,'仓库筛选无效，请选择仓库后重试')
 return [int(v) for v in values]
