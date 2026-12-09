"""Security and robustness probes added in the evaluation phase: every private endpoint refuses an anonymous caller,
the owner console refuses a company session, files are limited by type and cannot escape their folder, and one
company's identifiers do not open another company's records."""
from __future__ import annotations

import re

from fastapi.testclient import TestClient

from backend import files
from backend.config import settings
from backend.main import app
from tests.conftest import register, upload

PUBLIC = {('GET', '/'), ('GET', '/api/status'), ('POST', '/api/register'), ('POST', '/api/login'), ('POST', '/api/logout'),
          ('GET', '/api/me'),
          ('GET', '/api/docs')}   # the API's own documentation page: shows the shape of the API, no data (evaluation finding L-1)


def _private_routes():
    for r in app.routes:
        for m in getattr(r, 'methods', ()) or ():
            if m in ('HEAD', 'OPTIONS') or not r.path.startswith('/api/') or (m, r.path) in PUBLIC:
                continue
            yield m, re.sub(r'\{[^}]+\}', 'x_probe', r.path)


def test_every_private_endpoint_refuses_an_anonymous_caller(client):
    routes = list(_private_routes())
    assert len(routes) > 30
    open_ = []
    for m, path in routes:
        code = client.request(m, path, json={}).status_code
        if code not in (401, 403):
            open_.append((m, path, code))
    assert open_ == []


def test_owner_console_refuses_a_company_session(client, monkeypatch):
    monkeypatch.setattr(settings, 'admin_key', 'k-probe')
    register(client)
    for m, path in [('GET', '/api/admin/overview'), ('POST', '/api/admin/plan'), ('POST', '/api/admin/pages'), ('POST', '/api/admin/refresh')]:
        assert client.request(m, path, json={}).status_code in (401, 403)
        assert client.request(m, path, json={}, headers={'X-Admin-Key': 'wrong'}).status_code in (401, 403)


def test_only_pdf_docx_and_images_are_accepted(client):
    register(client)
    for name in ('tool.exe', 'page.html', 'script.js', 'archive.zip', 'macro.docm'):
        r = client.post('/api/documents', files={'file': (name, b'MZ...', 'application/octet-stream')}, data={'type': 'other'})
        assert r.status_code in (400, 415, 422), (name, r.status_code)


def test_a_file_name_cannot_leave_the_company_folder(tmp_path):
    assert '/' not in files.safe_name('../../etc/passwd.pdf') and files.safe_name('../../etc/passwd.pdf') == 'passwd.pdf'
    assert files.safe_name('..\\..\\x.pdf').endswith('x.pdf') and '\\' not in files.safe_name('..\\..\\x.pdf')


def test_one_company_cannot_open_another_companys_document(env):
    a, b = TestClient(app), TestClient(app)
    register(a, name='شركة أ', email='a@probe.test')
    doc = upload(a, 'سجل تجاري.pdf')
    register(b, name='شركة ب', email='b@probe.test')
    for path in (f'/api/documents/{doc}', f'/api/documents/{doc}/file'):
        assert b.get(path).status_code in (403, 404)
    assert b.delete(f'/api/documents/{doc}').status_code in (403, 404)
    assert a.get(f'/api/documents/{doc}').status_code == 200
