"""End-to-end: register → required documents → search real SCZone tenders → analyse a real booklet → draft → review →
approval → Word; plus isolation, roles, the four agents' traces, retries and resume."""
from __future__ import annotations

import io

from docx import Document
from fastapi.testclient import TestClient

from backend import ai, db, orchestrator
from tests.conftest import BOOKLET, confirm, onboard, register, upload


def _sczone_open(c):
    return next(t for t in c.get('/api/opportunities').json() if t['source'] == 'sczone')


def test_no_demo_accounts_and_register(client):
    assert db.q('SELECT * FROM users') == []
    assert client.get('/api/me').status_code == 401
    register(client)
    me = client.get('/api/me').json()
    assert me['user']['role'] == 'admin' and not me['onboarding']['ready']
    assert client.post('/api/register', json={'legal_name': 'x x', 'sectors': ['it'], 'admin_name': 'aa', 'email': 'owner@nile-services.test',
                                              'password': 'pass-1234', 'data_policy_accepted': True}).status_code == 400


def test_search_requires_confirmed_documents(client):
    register(client)
    assert client.post('/api/search', json={}).status_code == 400
    onboard(client)
    assert client.get('/api/me').json()['onboarding']['ready']
    assert client.post('/api/search', json={}).status_code == 200


def test_document_extraction_is_a_draft_until_confirmed(client, env):
    register(client)
    did = upload(client, 'سجل تجاري.pdf', BOOKLET.read_bytes())
    d = client.get(f'/api/documents/{did}').json()
    assert d['status'] == 'draft' and d['type'] == 'registration' and d['fields']['expiry'] == '2028-01-31'
    assert ('analysis', 'read_company_document') in env.calls
    confirm(client, did)
    assert client.get(f'/api/documents/{did}').json()['status'] == 'confirmed'


def test_full_flow_on_real_sczone_data(client, env):
    register(client)
    onboard(client)
    client.post('/api/search', json={})
    orchestrator.run_until_idle()
    opps = client.get('/api/opportunities').json()
    assert any(t['source'] == 'sczone' for t in opps), 'real SCZone tenders were stored'
    assert any(t['source'].startswith('web:') and 'gov.eg' in t['source'] for t in opps), 'web result on an official domain kept'
    assert not any('random-blog' in (t['source_url'] or '') for t in opps), 'non-official domain dropped by code'
    assert all(t['kind'] not in ('auction',) for t in opps)
    t = _sczone_open(client)
    assert t['deadline'] == '2026-12-21' and t['score'] == 90 and t['by_ai'] == 1

    a_id = client.post(f'/api/tenders/{t["id"]}/analyze').json()['id']
    orchestrator.run_until_idle()
    a = client.get(f'/api/analyses/{a_id}').json()
    assert a['state'] == 'done', a.get('stop_reason')
    st = {r['cond_id']: r for r in a['results']}
    assert st['C1']['status'] == 'met' and st['C2']['status'] == 'met'
    assert st['C3']['status'] == 'unproven'                      # no contract yet
    c5 = next(c for c in a['conds'] if c['id'] == 'C5')
    assert c5['low_confidence'] and st['C5']['status'] == 'unproven', 'an invented condition is caught by the citation check'
    assert st['C6']['status'] == 'action'
    assert a['measures']['blockers'] == ['C5']
    assert any(k['cond_id'] == 'C3' for k in client.get('/api/tasks').json())

    # a contract is uploaded and confirmed → only the related condition changes, without a model call for matching
    n_calls = len(env.calls)
    confirm(client, upload(client, 'عقد نظافة.pdf', BOOKLET.read_bytes()))
    a = client.get(f'/api/analyses/{a_id}').json()
    assert {r['cond_id']: r for r in a['results']}['C3']['status'] == 'met'
    assert [x for x in env.calls[n_calls:] if x[1] != 'read_company_document'] == []

    # the reading of C5 is confirmed by a person as not met → knock-out remains → draft is blocked
    client.post(f'/api/analyses/{a_id}/override', json={'cond_id': 'C5', 'status': 'notmet', 'note': 'غير موجود في الأصل'})
    d_id = client.post(f'/api/analyses/{a_id}/draft', json={'lang': 'ar'}).json()['id']
    orchestrator.run_until_idle()
    d = client.get(f'/api/drafts/{d_id}').json()
    assert d['status'] == 'blocked'
    assert client.post(f'/api/drafts/{d_id}/approve').status_code == 403      # admin cannot approve: approver role only


def test_review_one_correction_then_handover(client, env):
    register(client)
    onboard(client)
    client.post('/api/search', json={})
    orchestrator.run_until_idle()
    t = _sczone_open(client)
    a_id = client.post(f'/api/tenders/{t["id"]}/analyze').json()['id']
    orchestrator.run_until_idle()
    client.post(f'/api/analyses/{a_id}/override', json={'cond_id': 'C5', 'status': 'met', 'note': 'مُثبت في الأصل', 'doc_id': None})
    env.writer_invents = 2                                           # invents on write AND on the one correction
    d_id = client.post(f'/api/analyses/{a_id}/draft', json={'lang': 'ar'}).json()['id']
    orchestrator.run_until_idle()
    d = client.get(f'/api/drafts/{d_id}').json()
    assert d['corrections'] == 1
    assert [x[1] for x in env.calls].count('correct_draft') == 1, 'exactly one correction'
    text = str(d['sections'])
    assert '95,000,000' not in text and 'للتأكيد' in text
    assert any(k['kind'] == 'confirm' for k in client.get('/api/tasks').json())
    assert d['status'] == 'awaiting_approval'

    # approver approves; final Word has no internal references; internal Word has the matrix
    client.post('/api/users', json={'name': 'المعتمد', 'email': 'approver@nile-services.test', 'password': 'pass-1234', 'role': 'approver'})
    ap = TestClient(client.app)
    assert ap.post('/api/login', json={'email': 'approver@nile-services.test', 'password': 'pass-1234'}).status_code == 200
    assert ap.get(f'/api/drafts/{d_id}/docx?kind=final').status_code == 400
    assert ap.post(f'/api/drafts/{d_id}/approve').status_code == 200
    final = Document(io.BytesIO(ap.get(f'/api/drafts/{d_id}/docx?kind=final').content))
    internal = Document(io.BytesIO(client.get(f'/api/drafts/{d_id}/docx?kind=internal').content))
    assert '[K-' not in '\n'.join(p.text for p in final.paragraphs)
    assert '[K-' in '\n'.join(p.text for p in internal.paragraphs) and len(internal.tables) == 1


def test_booklet_extraction_is_shared_between_companies(client, env):
    register(client)
    onboard(client)
    client.post('/api/search', json={})
    orchestrator.run_until_idle()
    t = _sczone_open(client)
    client.post(f'/api/tenders/{t["id"]}/analyze')
    orchestrator.run_until_idle()
    other = TestClient(client.app)
    register(other, 'شركة الدلتا', 'owner@delta.test')
    onboard(other)
    before = [x[1] for x in env.calls].count('extract_booklet_conditions')
    a2 = other.post(f'/api/tenders/{t["id"]}/analyze').json()['id']
    orchestrator.run_until_idle()
    assert [x[1] for x in env.calls].count('extract_booklet_conditions') == before
    assert other.get(f'/api/analyses/{a2}').json()['state'] == 'done'


def test_tenant_isolation(client):
    register(client)
    onboard(client)
    did = client.get('/api/documents').json()[0]['id']
    other = TestClient(client.app)
    register(other, 'شركة أخرى', 'owner@other.test')
    assert other.get(f'/api/documents/{did}').status_code == 404
    assert other.get(f'/api/documents/{did}/file').status_code == 404
    assert db.one("SELECT * FROM security_events WHERE kind = 'cross-tenant'")
    assert len(other.get('/api/documents').json()) == 0


def test_roles(client):
    register(client)
    client.post('/api/users', json={'name': 'مشاهد', 'email': 'viewer@nile-services.test', 'password': 'pass-1234', 'role': 'viewer'})
    v = TestClient(client.app)
    v.post('/api/login', json={'email': 'viewer@nile-services.test', 'password': 'pass-1234'})
    assert v.post('/api/documents', files={'file': ('a.pdf', b'%PDF-1', 'application/pdf')}).status_code == 403


def test_agents_are_visible(client, env):
    register(client)
    onboard(client)
    client.post('/api/search', json={})
    orchestrator.run_until_idle()
    ag = client.get('/api/agents').json()
    keys = {a['key']: a for a in ag['agents']}
    assert set(keys) == {'search', 'analysis', 'writer', 'review'}
    assert keys['search']['totals']['calls'] >= 2 and keys['analysis']['totals']['calls'] >= 2
    assert {r['agent'] for r in ag['runs']} >= {'search', 'analysis'}


def test_provider_outage_retries_then_completes(client, env):
    register(client)
    env.fail_next = [ai.AIError('rate limit', retriable=True)]
    r = client.post('/api/documents', files={'file': ('سجل تجاري.pdf', BOOKLET.read_bytes(), 'application/pdf')})
    orchestrator.run_one()
    job = db.one('SELECT * FROM jobs WHERE ref_id = ?', r.json()['id'])
    assert job['state'] == 'delayed' and job['attempts'] == 1
    db.run('UPDATE jobs SET next_at = 0')
    orchestrator.run_until_idle()
    assert db.one('SELECT state FROM jobs WHERE id = ?', job['id'])['state'] == 'done'


def test_resume_after_crash_does_not_repeat_steps(client, env):
    register(client)
    onboard(client)
    client.post('/api/search', json={})
    orchestrator.run_until_idle()
    t = _sczone_open(client)
    a_id = client.post(f'/api/tenders/{t["id"]}/analyze').json()['id']
    orchestrator.run_one()                                          # booklet step done
    orchestrator.run_one()                                          # conditions step done
    db.run("UPDATE jobs SET state = 'interrupted' WHERE ref_id = ?", a_id)      # the server died here
    n = [x[1] for x in env.calls].count('extract_booklet_conditions')
    orchestrator.run_until_idle()
    assert [x[1] for x in env.calls].count('extract_booklet_conditions') == n
    assert client.get(f'/api/analyses/{a_id}').json()['state'] == 'done'


def test_without_api_key_app_still_works(client, monkeypatch):
    ai.set_transport(None)
    monkeypatch.setattr('backend.config.settings.openai_api_key', '')
    register(client)
    did = upload(client, 'سجل تجاري.pdf', BOOKLET.read_bytes())
    d = client.get(f'/api/documents/{did}').json()
    assert d['status'] == 'draft' and 'يدويًا' in d['note']
    assert client.get('/api/agents').json()['enabled'] is False
