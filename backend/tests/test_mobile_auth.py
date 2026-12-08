from datetime import timedelta
from unittest.mock import MagicMock
import hashlib
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app import auth
from app.db import Session
from app.models import AccessAudit, LoginSession, User, now

MOBILE = {'X-ERP-Client': 'mobile'}
WEB = {'X-ERP-Client': 'web'}

@pytest.fixture(autouse=True)
def limiter(monkeypatch):
    limiter = MagicMock(); limiter.incr.return_value = 1
    monkeypatch.setattr(auth, 'redis', limiter)

def login(name='admin', password='test-admin-password', remember=False, headers=MOBILE):
    auth.bootstrap()
    client = TestClient(app)
    response = client.post('/api/auth/login', headers=headers,
                           json={'username': name, 'password': password, 'remember_me': remember})
    assert response.status_code == 200, response.text
    return client, response

def test_mobile_login_restore_logout_and_private_audit():
    client, response = login()
    assert 'HttpOnly' in response.headers['set-cookie']
    assert 'SameSite=strict' in response.headers['set-cookie']
    assert 'Max-Age=43200' in response.headers['set-cookie']
    assert client.get('/api/auth/me').json()['username'] == 'admin'
    data = client.get('/api/auth/mobile-logs').json()
    assert data['total'] == 1
    assert data['rows'][0]['source_label'] == '移动端'
    assert data['rows'][0]['detail']['status'] == 200
    assert 'test-admin-password' not in str(data)
    assert client.cookies.get(auth.COOKIE) not in str(data)
    assert client.post('/api/auth/logout', headers=MOBILE, json={}).status_code == 200
    assert client.get('/api/auth/me').status_code == 401
    assert client.get('/api/auth/mobile-logs').status_code == 401
    client, _ = login()
    rows = client.get('/api/auth/mobile-logs').json()['rows']
    assert rows[1]['detail']['path'] == '/api/auth/logout'
    assert rows[1]['detail']['status'] == 200

def test_remember_expiry_and_secure_cookie():
    client, response = login(remember=True)
    assert 'Max-Age=2592000' in response.headers['set-cookie']
    token_hash = hashlib.sha256(client.cookies.get(auth.COOKIE).encode()).hexdigest()
    with Session.begin() as db:
        session = db.get(LoginSession, token_hash)
        assert session.expires_at > now() + timedelta(days=29)
        session.expires_at = now() - timedelta(seconds=1)
    assert client.get('/api/auth/me').status_code == 401
    secure = TestClient(app, base_url='https://testserver')
    response = secure.post('/api/auth/login', headers=MOBILE, json={'username':'admin','password':'test-admin-password'})
    assert response.status_code == 200 and 'Secure' in response.headers['set-cookie']

def test_mobile_does_not_bypass_authorization_and_logs_denials():
    auth.bootstrap()
    with Session.begin() as db:
        db.add(User(username='limited', password_hash=auth.hash_password('test-member-password'),
                    is_admin=0, active=1, stores=['DemoStoreA'], default_store='DemoStoreA'))
    client, _ = login('limited', 'test-member-password')
    assert client.get('/api/auth/me').json()['stores'] == ['DemoStoreA']
    denied = client.post('/api/auth/store', headers=MOBILE, json={'store':'DemoStoreB','password':'must-not-log'})
    assert denied.status_code == 403
    denied = client.post('/api/users', headers=MOBILE, json={'username':'nope','password':'must-not-log'})
    assert denied.status_code == 403
    data = client.get('/api/auth/mobile-logs').json()
    assert data['total'] == 3
    assert all(r['detail']['status'] == 403 for r in data['rows'][:2])
    assert 'must-not-log' not in str(data)
    admin, _ = login()
    own = admin.get('/api/auth/mobile-logs').json()
    assert own['total'] == 1 and all(r['actor'] == 'admin' for r in own['rows'])
    assert client.get('/api/auth/mobile-logs?page=0').status_code == 422
    assert client.get('/api/auth/mobile-logs?page_size=101').status_code == 422

def test_invalid_credentials_rate_limit_and_web_compatibility(monkeypatch):
    auth.bootstrap(); client = TestClient(app)
    assert client.post('/api/auth/login', headers=MOBILE, json={'username':'admin','password':'wrong'}).status_code == 401
    assert client.post('/api/auth/login', json={'username':'admin','password':'test-admin-password'}).status_code == 403
    web, _ = login(headers=WEB)
    assert web.get('/api/auth/mobile-logs').json()['total'] == 0
    assert web.post('/api/auth/logout', headers=WEB, json={}).status_code == 200
    auth.redis.incr.return_value = 11
    assert client.post('/api/auth/login', headers=MOBILE, json={'username':'admin','password':'test-admin-password'}).status_code == 429

def test_audit_keeps_started_and_failed_status_without_payloads():
    from app.mobile_audit import begin, finish
    from starlette.requests import Request
    client, response = login()
    request = Request({'type':'http','method':'POST','path':'/api/example','query_string':b'password=secret',
                       'headers':[(b'x-erp-client',b'mobile')],'server':('testserver',80),'scheme':'http'})
    key = begin(response.json(), request)
    data = client.get('/api/auth/mobile-logs').json()['rows'][0]
    assert data['detail']['status'] == 'started' and 'secret' not in str(data)
    finish(key, 503)
    assert client.get('/api/auth/mobile-logs').json()['rows'][0]['detail']['status'] == 503

def test_mobile_store_change_and_pagination():
    client, _ = login()
    assert client.post('/api/auth/store', headers=MOBILE, json={'store':'DemoStoreB'}).status_code == 200
    assert client.get('/api/auth/me').json()['current_store'] == 'DemoStoreB'
    data = client.get('/api/auth/mobile-logs?page=1&page_size=1').json()
    assert data['total'] == 2 and len(data['rows']) == 1
    assert data['rows'][0]['detail']['path'] == '/api/auth/store'
    assert data['rows'][0]['detail']['status'] == 200
    assert client.get('/api/auth/mobile-logs?page=2&page_size=1').json()['rows'][0]['action'] == 'mobile_login'
