"""Comma-separated country filters, compatible with existing single-country clients."""
import re
from fastapi import HTTPException

def country_codes(value,max_count=30):
 values=list(dict.fromkeys('UK' if v.strip().upper()=='GB' else v.strip().upper() for v in (value or '').split(',') if v.strip()))
 if len(values)>max_count or any(not re.fullmatch('[A-Z]{2}',v) for v in values):
  raise HTTPException(422,'国家筛选格式无效，请选择国家后重试')
 return values
