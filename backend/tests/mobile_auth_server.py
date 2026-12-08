"""Local UI verification against a dedicated disposable database, never production.
Run: PYTHONPATH=backend backend/.venv/bin/python backend/tests/mobile_auth_server.py
Test-only account: mobile-test / mobile-ui-test-only. Bind loopback only.
"""
import json
import os
from pathlib import Path
from urllib.parse import quote
from unittest.mock import MagicMock
import psycopg
from cryptography.fernet import Fernet

root = Path(__file__).resolve().parents[2]
config = json.loads((root / 'config/local.json').read_text())
database = 'amazon_erp_mobile_ui_test'
with psycopg.connect(host='127.0.0.1', port=config['pg_port'], user='erp',
                     password=config['db_password'], dbname='postgres', autocommit=True) as conn:
    if not conn.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,)).fetchone():
        conn.execute('CREATE DATABASE amazon_erp_mobile_ui_test')
os.environ['DATABASE_URL'] = f"postgresql+psycopg://erp:{quote(config['db_password'])}@127.0.0.1:{config['pg_port']}/{database}"
os.environ['ERP_SKIP_BOOTSTRAP'] = '1'
os.environ['ERP_CREDENTIAL_KEY'] = Fernet.generate_key().decode()
from app.main import app
from app import auth
from app.db import Base, engine, Session
from app.models import User
from app.store_credentials import StoreCredential, encode
from sqlalchemy import select
assert engine.url.database == database
Base.metadata.create_all(engine)
with Session.begin() as db:
    store = db.scalar(select(StoreCredential).where(StoreCredential.name == 'MobileTestStore'))
    encrypted = encode({'seller_id':'TEST', 'client_id':'TEST', 'client_secret':'TEST', 'refresh_token':'TEST'})
    if store: store.encrypted = encrypted
    else: db.add(StoreCredential(name='MobileTestStore', encrypted=encrypted, revision=1))
    if not db.scalar(select(User).where(User.username == 'mobile-test')):
        db.add(User(username='mobile-test', password_hash=auth.hash_password('mobile-ui-test-only'),
                    is_admin=0, active=1, stores=['MobileTestStore'], default_store='MobileTestStore'))
auth.redis = MagicMock()
auth.redis.incr.return_value = 1
import mobile_business_fixture  # Dedicated database only; all ad traffic is stubbed.
if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=18787, access_log=False)
