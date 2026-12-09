"""Bounded multi-value filters; each selected shop is authorized separately."""
from fastapi import HTTPException
from .auth import require_store

def store_names(value):
 values=list(dict.fromkeys(v.strip() for v in (value or '').split(',') if v.strip()))
 if len(values)>100:raise HTTPException(422,'店铺筛选过多')
 for value in values:require_store(value)
 return values
