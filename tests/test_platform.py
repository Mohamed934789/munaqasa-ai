"""The platform layer: real sources (World Bank API, watched official pages), automatic refresh with alerts, plans
and their limits, the platform owner's console, and the per-port session cookie."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend import auth, db, orchestrator, plans
from backend.config import settings
from backend.sources import pages, worldbank
from tests.conftest import FIX, onboard, register


def test_worldbank_fixture_keeps_only_open_invitations():
    data = json.loads((FIX / 'worldbank_egypt_2026-12-06.json').read_text(encoding='utf-8'))
    items = worldbank.parse(data, '2026-12-05')
    assert items, 'the real fixture holds open Egyptian notices'
    for t in items:
        assert t['source'] == 'worldbank' and t['lang'] == 'en'
        assert t['source_url'].startswith('https://projects.worldbank.org/')
        assert t['deadline'] is None or t['deadline'] >= '2026-12-05'
        assert t['kind'] in ('tender', 'eoi')
    raw = data['procnotices']
    assert len(items) < len(raw), 'awards, closed and old notices are dropped'


def test_watched_page_keeps_only_titles_on_the_page(client, env):
    pages.seed()
    register(client)
    onboard(client)
    orchestrator.run_until_idle()
    titles = [t['title'] for t in db.q("SELECT title FROM tenders WHERE source LIKE 'page:%'")]
    assert any('النظافة' in t for t in titles), 'the real cleaning tender on the moee page was stored'
    assert not any('وهمية' in t for t in titles), 'an invented title is dropped by code'
    moee = db.one("SELECT * FROM watch_pages WHERE url LIKE '%moee%'")
    assert moee['last_hash'] and moee['found'] == 1
    assert db.one("SELECT last_error FROM watch_pages WHERE url LIKE '%ncedc%'")['last_error'], 'an unreachable page is reported, not fatal'
    # the page did not change → the agent is not called again
    n = [x[1] for x in env.calls].count('read_tender_page')
    client.post('/api/search', json={'force': True})
    orchestrator.run_until_idle()
    assert [x[1] for x in env.calls].count('read_tender_page') == n
    # web search proposed a listing page on an official domain → watched; a non-official one → ignored
    urls = {p['url'] for p in db.q('SELECT url FROM watch_pages')}
    assert 'https://www.mohp.gov.eg/tenders' in urls and not any('random-blog' in u for u in urls)


def test_worldbank_tenders_reach_opportunities(client):
    register(client)
    onboard(client)
    orchestrator.run_until_idle()
    assert any(t['source'] == 'worldbank' for t in client.get('/api/opportunities').json())
    st = client.get('/api/status').json()
    assert {s['key'] for s in st['sources']} >= {'sczone', 'worldbank'} and st['open_tenders'] > 0


def test_auto_refresh_alerts_only_new_good_tenders_without_web_search(client, env):
    register(client)
    onboard(client)
    orchestrator.run_until_idle()                         # the first search starts by itself after onboarding
    web = [x[1] for x in env.calls].count('web_search_tenders')
    orchestrator.upsert_tender({'source': 'page:test.gov.eg', 'source_url': 'https://test.gov.eg/t/9', 'kind': 'tender', 'lang': 'ar',
                                'title': 'مناقصة عامة لأعمال نظافة مستشفى الجامعة', 'authority': 'جامعة', 'deadline': '2027-01-20'})
    assert orchestrator.schedule_refresh() == 1
    orchestrator.run_until_idle()
    green = db.q("SELECT text FROM notifications WHERE level = 'green'")
    assert len(green) == 1 and 'مستشفى الجامعة' in green[0]['text']
    assert [x[1] for x in env.calls].count('web_search_tenders') == web, 'automatic rounds do not pay for web search'
    orchestrator.schedule_refresh()
    orchestrator.run_until_idle()
    assert len(db.q("SELECT text FROM notifications WHERE level = 'green'")) == 1, 'the same tender is not announced twice'


def _sczone(c):
    return next(t for t in c.get('/api/opportunities').json() if t['source'] == 'sczone')


def test_trial_allows_three_analyses_then_402(client):
    register(client)
    onboard(client)
    orchestrator.run_until_idle()
    t = _sczone(client)
    for _ in range(3):
        assert client.post(f'/api/tenders/{t["id"]}/analyze').status_code == 200
        orchestrator.run_until_idle()
    r = client.post(f'/api/tenders/{t["id"]}/analyze')
    assert r.status_code == 402 and r.json()['upgrade']
    u = client.get('/api/billing').json()['usage']
    assert u['plan'] == 'trial' and u['analyses'] == {'used': 3, 'limit': 3}
    assert client.post('/api/billing/request', json={'kind': 'plan', 'plan': 'pro'}).json()['ok']
    assert db.one("SELECT plan FROM upgrade_requests WHERE status = 'open'")['plan'] == 'pro'


def test_failed_analysis_is_not_billed(client, env):
    register(client)
    onboard(client)
    orchestrator.run_until_idle()
    t = _sczone(client)
    db.run('UPDATE tenders SET booklet_url = NULL WHERE id = ?', t['id'])
    db.run('DELETE FROM tender_booklets WHERE tender_id = ?', t['id'])
    client.post(f'/api/tenders/{t["id"]}/analyze')
    orchestrator.run_until_idle()
    assert client.get('/api/billing').json()['usage']['analyses']['used'] == 0, 'waiting for a booklet costs nothing'


def test_admin_console_needs_the_key_and_activates_plans(client, monkeypatch):
    register(client)
    monkeypatch.setattr(settings, 'admin_key', '')
    assert client.get('/api/admin/overview').status_code == 403
    monkeypatch.setattr(settings, 'admin_key', 'k-test-123')
    assert client.get('/api/admin/overview').status_code == 401
    assert client.get('/api/admin/overview', headers={'X-Admin-Key': 'wrong'}).status_code == 401
    h = {'X-Admin-Key': 'k-test-123'}
    ov = client.get('/api/admin/overview', headers=h).json()
    cid = ov['companies'][0]['id']
    assert client.post('/api/admin/plan', headers=h, json={'company_id': cid, 'plan': 'basic', 'extra_analyses': 10}).json()['ok']
    u = client.get('/api/billing').json()['usage']
    assert u['plan'] == 'basic' and u['analyses']['limit'] == 20


def test_company_never_sees_tokens_or_cost(client):
    register(client)
    onboard(client)
    orchestrator.run_until_idle()
    body = json.dumps(client.get('/api/agents').json()) + json.dumps(client.get('/api/me').json())
    assert 'tokens' not in body and 'cost_usd' not in body


def test_cookie_name_is_per_port():
    assert auth.COOKIE == f'tsid_{settings.port}'


def test_status_lists_plans_and_bilingual_labels(client):
    st = client.get('/api/status').json()
    assert set(st['plans']) == set(plans.PLANS) and '␞' in st['plans']['pro']['name']
    assert 'cairo' in st['regions']


def test_notice_without_deadline_is_open_only_while_fresh():
    from backend import rules
    today = '2026-12-05'
    assert rules.is_open({'deadline': None, 'published': '2026-11-20'}, today)
    assert not rules.is_open({'deadline': None, 'published': '2022-01-31'}, today), 'an old listing with no deadline is not open'
    assert rules.is_open({'deadline': '2026-12-21', 'published': '2025-01-01'}, today)
    assert not rules.is_open({'deadline': '2026-12-01'}, today)
    assert not rules.is_open({'deadline': None, 'kind': 'auction'}, today)


def test_watch_list_skips_duplicates_and_structured_sources(env):
    assert pages.add('https://cairo.gov.eg/ar/tenders/', 'Cairo', 'web')
    assert not pages.add('https://www.cairo.gov.eg/ar/tenders', 'Cairo', 'web'), 'same page with www and no slash'
    assert not pages.add('https://sczone.eg/ar/tenders/', 'SCZone', 'web'), 'already a structured source'


def test_submission_steps_are_one_checklist_and_reanalysis_does_not_pile_up_tasks(client):
    register(client)
    onboard(client)
    orchestrator.run_until_idle()
    t = _sczone(client)
    client.post(f'/api/tenders/{t["id"]}/analyze')
    orchestrator.run_until_idle()
    first = client.get('/api/tasks').json()
    assert sum(1 for k in first if k['kind'] == 'action') == 1
    client.post(f'/api/tenders/{t["id"]}/analyze')
    orchestrator.run_until_idle()
    assert len([k for k in client.get('/api/tasks').json() if not k['done']]) == len([k for k in first if not k['done']])


def test_web_copy_of_an_official_tender_is_shown_once(client):
    register(client)
    onboard(client)
    orchestrator.run_until_idle()
    off = _sczone(client)
    orchestrator.upsert_tender({'source': 'web:sczone.eg', 'source_url': 'https://sczone.eg/ar/tenders/', 'kind': 'tender', 'lang': 'ar',
                                'title': off['title'].replace(' ', '  ') + 'ـ', 'deadline': off['deadline']})
    from backend import rules
    rows = client.get('/api/opportunities').json()
    same = [t for t in rows if rules.title_key(t['title']) == rules.title_key(off['title'])]
    assert len(same) == 1 and same[0]['source'] == 'sczone'


def test_document_deleted_before_reading_is_skipped(client):
    register(client)
    job = {'ref_id': 'd_missing', 'company_id': None}
    assert 'حُذف' in orchestrator.doc_extract(job)


def test_condition_ids_in_a_paragraph_are_not_flagged_as_numbers():
    """Found in the evaluation: 44 of 58 first-round review issues were condition ids such as C37 read as figures."""
    from backend.agents import review
    conds = [{'id': 'C37', 'text': 'استكمال جميع المرفقات', 'page': 11, 'mandatory': False}]
    para = {'doc_refs': [], 'cond_refs': ['C37'], 'placeholder': False, 'text': 'ص 11: يلزم استكمال جميع المرفقات (C37).'}
    assert review.code_check([{'title': 's', 'paragraphs': [para]}], [], conds, {'title': 't'}) == []
    para['text'] = 'ص 11: نفذنا 250 عقدًا (C37).'
    issues = review.code_check([{'title': 's', 'paragraphs': [para]}], [], conds, {'title': 't'})
    assert [i['detail'] for i in issues] == ['250']


def test_heavy_calls_use_flex_and_fall_back_when_refused(monkeypatch):
    """Evaluation follow-up: the heavy background calls ask for the Flex tier and repeat on the default tier if refused."""
    import httpx
    import openai
    from backend import ai
    sent = []

    class Done:
        status, id, output_text, error = 'completed', 'r1', '{"ok": true}', None
        usage = type('U', (), {'input_tokens': 10, 'output_tokens': 5})()
        incomplete_details = None

    class Responses:
        def create(self, **kw):
            sent.append(kw.get('service_tier'))
            if kw.get('service_tier') == 'flex':
                raise openai.BadRequestError('flex not available', response=httpx.Response(400, request=httpx.Request('POST', 'https://x')), body=None)
            return Done()

        def delete(self, _id):
            pass

    class Client:
        def __init__(self, **_):
            self.responses = Responses()

    monkeypatch.setattr(openai, 'OpenAI', Client)
    monkeypatch.setattr(settings, 'service_tier', 'flex')
    out = ai._openai('analysis', 'extract_booklet_conditions', 'i', [ai.text_part('x')], ai.strict({'ok': {'type': 'boolean'}}), 'gpt-5.5', None)
    assert sent == ['flex', None] and out[0] == {'ok': True}
    sent.clear()
    ai._openai('search', 'rank_tenders', 'i', [ai.text_part('x')], ai.strict({'ok': {'type': 'boolean'}}), 'gpt-5.4-mini', None)
    assert sent == [None]                     # light calls never ask for Flex
