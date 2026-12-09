"""HTTP API and the web page. Every company route reads and writes only the signed-in user's company.
The platform owner's routes (/api/admin/…) need ADMIN_KEY from .env; they show cost per company and per agent,
which companies never see — a company sees its plan in analyses and drafts, not in tokens."""
from __future__ import annotations

import hmac
import shutil
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, auth, db, export, files, orchestrator as O, plans, rules
from .config import BASE, settings
from .i18n import L, ar
from .sources import pages as P


@asynccontextmanager
async def lifespan(_app):
    db.connect()
    O.start_worker()
    yield


app = FastAPI(title='Tender Intelligence Egypt', docs_url='/api/docs', lifespan=lifespan)
STATIC = BASE / 'frontend'
Me = Depends(auth.current_user)


@app.exception_handler(ValueError)
def _value_error(_: Request, e: ValueError):
    return JSONResponse({'detail': str(e)}, status_code=400)


@app.exception_handler(plans.PlanLimit)
def _plan_limit(_: Request, e: plans.PlanLimit):
    return JSONResponse({'detail': str(e), 'upgrade': True}, status_code=402)


# ------------------------------------------------------------------ public
NO_CACHE = {'Cache-Control': 'no-cache'}        # the browser re-checks the files every time, so an update shows at once


@app.get('/')
def index():
    # Each asset link carries its file's modification time, so a changed app.js / app.css is a new URL the browser
    # cannot serve from its cache.
    html = (STATIC / 'index.html').read_text(encoding='utf-8')
    for name in ('app.css', 'app.js'):
        html = html.replace(f'/static/{name}"', f'/static/{name}?v={int((STATIC / name).stat().st_mtime)}"')
    return Response(html, media_type='text/html; charset=utf-8', headers=NO_CACHE)


@app.middleware('http')
async def _no_cache_static(request: Request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith('/static/'):
        resp.headers['Cache-Control'] = 'no-cache'
    return resp


def _sources() -> list[dict]:
    st = {s['source']: s for s in db.q('SELECT * FROM source_status')}
    out = [{'key': k, 'name': m.NAME, 'url': m.HOME, 'kind': 'api' if k == 'worldbank' else 'page', 'last_ok': (st.get(k) or {}).get('last_ok'),
            'last_count': (st.get(k) or {}).get('last_count'), 'error': bool((st.get(k) or {}).get('last_error'))} for k, m in O.STRUCTURED_SOURCES.items()]
    pages = db.q('SELECT url, name, added_by, last_ok, last_error, found FROM watch_pages WHERE enabled = 1 ORDER BY created_at')
    out += [{'key': p['url'], 'name': p['name'], 'url': p['url'], 'kind': 'watch', 'added_by': p['added_by'], 'last_ok': p['last_ok'],
             'last_count': p['found'], 'error': bool(p['last_error'])} for p in pages]
    return out


@app.get('/api/status')
def status():
    n_open = db.one(f'SELECT COUNT(*) n FROM tenders WHERE {rules.OPEN_SQL}', rules.open_args(db.today()))['n']
    return {'ai_enabled': ai.enabled(), 'model': settings.model, 'web_search': settings.web_search, 'web_domains': settings.web_domains,
            'refresh_hours': settings.refresh_hours, 'sources': _sources(),
            'tenders': db.one('SELECT COUNT(*) n FROM tenders')['n'], 'open_tenders': n_open,
            'companies': db.one("SELECT COUNT(*) n FROM companies WHERE status = 'active'")['n'],
            'sectors': rules.SECTORS, 'regions': rules.REGIONS, 'doc_types': rules.DOC_TYPES, 'required_docs': rules.REQUIRED_AT_SIGNUP,
            'recommended_docs': rules.RECOMMENDED_AT_SIGNUP, 'roles': {k: v['label'] for k, v in auth.ROLES.items()},
            'agents': ai.AGENTS, 'statuses': rules.STATUS, 'weights': rules.WEIGHTS,
            'plans': plans.PLANS, 'extra_pack': plans.EXTRA_PACK, 'annual': plans.ANNUAL}


class Register(BaseModel):
    legal_name: str = Field(min_length=2, max_length=200)
    entity_type: str = 'standalone'
    parent_group: str = ''
    cr_number: str = ''
    sectors: list[str] = []
    capabilities: list[str] = []
    regions: list[str] = []
    max_project_egp: float | None = None
    excluded_regions: list[str] = []
    never_send: list[str] = []
    admin_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    data_policy_accepted: bool = False
    plan: str = 'trial'


def _set_cookie(resp: Response, token: str):
    resp.set_cookie(auth.COOKIE, token, httponly=True, samesite='lax', max_age=auth.SESSION_DAYS * 86400)


@app.post('/api/register')
def register(body: Register, resp: Response):
    errs = []
    if not body.data_policy_accepted:
        errs.append(L('يجب قبول سياسة البيانات', 'Please accept the data policy'))
    if '@' not in body.email:
        errs.append(L('البريد غير صحيح', 'The email is not valid'))
    if not body.sectors:
        errs.append(L('اختر قطاعًا واحدًا على الأقل', 'Choose at least one sector'))
    if body.entity_type == 'subsidiary' and not body.parent_group.strip():
        errs.append(L('اكتب اسم المجموعة القابضة', 'Enter the holding group name'))
    if db.one('SELECT id FROM users WHERE lower(email) = lower(?)', body.email.strip()):
        errs.append(L('البريد مسجل من قبل — سجّل الدخول', 'This email is already registered — sign in'))
    if errs:
        raise HTTPException(400, L('، '.join(ar(e) for e in errs), '; '.join(e.split('␞')[-1] for e in errs)))
    cid, uid = db.new_id('co'), db.new_id('u')
    db.insert('companies', {'id': cid, 'legal_name': body.legal_name.strip(), 'entity_type': body.entity_type, 'parent_group': body.parent_group.strip(),
                            'cr_number': body.cr_number.strip(), 'sectors': [s for s in body.sectors if s in rules.SECTORS],
                            'capabilities': [c.strip() for c in body.capabilities if c.strip()], 'regions': [r for r in body.regions if r in rules.REGIONS],
                            'max_project_egp': body.max_project_egp, 'excluded_regions': [r for r in body.excluded_regions if r in rules.REGIONS],
                            'never_send': [t for t in body.never_send if t in rules.DOC_TYPES], 'status': 'active', 'created_at': db.now(),
                            **plans.start_trial(cid)})
    db.insert('users', {'id': uid, 'company_id': cid, 'name': body.admin_name.strip(), 'email': body.email.strip().lower(),
                        'pw_hash': auth.hash_password(body.password), 'role': 'admin', 'created_at': db.now()})
    db.audit(cid, body.admin_name, L('تسجيل شركة جديدة', 'Company registered'), body.legal_name)
    db.notify(cid, 'info', L('أهلًا بكم! ارفعوا السجل التجاري والبطاقة الضريبية وأكدوا بياناتهما ليبدأ البحث عن مناقصاتكم.',
                             'Welcome! Upload your commercial register and tax card and confirm them to start finding your tenders.'), 'onboarding')
    if body.plan in plans.PLANS and body.plan != 'trial':
        _upgrade_request(cid, body.admin_name, 'plan', body.plan, L('اختيرت عند التسجيل', 'chosen at sign-up'))
    _set_cookie(resp, auth.new_session(uid))
    return {'ok': True}


class Login(BaseModel):
    email: str
    password: str


@app.post('/api/login')
def login(body: Login, resp: Response):
    u = db.one('SELECT * FROM users WHERE lower(email) = lower(?)', body.email.strip())
    if not u or not auth.check_password(body.password, u['pw_hash']):
        raise HTTPException(401, L('البريد أو كلمة المرور غير صحيحة', 'Wrong email or password'))
    c = db.one('SELECT status FROM companies WHERE id = ?', u['company_id'])
    if not c or c['status'] != 'active':
        raise HTTPException(401, L('الحساب مغلق', 'This account is closed'))
    _set_cookie(resp, auth.new_session(u['id']))
    return {'ok': True}


@app.post('/api/logout')
def logout(request: Request, resp: Response):
    auth.end_session(request.cookies.get(auth.COOKIE))
    resp.delete_cookie(auth.COOKIE)
    return {'ok': True}


# ------------------------------------------------------------------ me, company, team, billing
def onboarding(cid: str) -> dict:
    docs = db.q('SELECT id, type, status, title FROM documents WHERE company_id = ? AND deleted = 0', cid)
    req = []
    for t, label in rules.REQUIRED_AT_SIGNUP:
        ds = [d for d in docs if d['type'] == t]
        best = next((d for d in ds if d['status'] == 'confirmed'), ds[0] if ds else None)
        req.append({'type': t, 'label': label, 'doc_id': best['id'] if best else None, 'status': best['status'] if best else 'missing'})
    return {'required': req, 'ready': all(r['status'] == 'confirmed' for r in req),
            'confirmed': sum(1 for d in docs if d['status'] == 'confirmed'), 'uploaded': len(docs)}


@app.get('/api/me')
def me(user=Me):
    c = user['company']
    unread = db.one('SELECT COUNT(*) n FROM notifications WHERE company_id = ? AND (user_id IS NULL OR user_id = ?) AND read = 0', c['id'], user['id'])['n']
    tasks = db.one('SELECT COUNT(*) n FROM tasks WHERE company_id = ? AND done = 0', c['id'])['n']
    return {'user': {k: user[k] for k in ('id', 'name', 'email', 'role')}, 'company': c,
            'perms': sorted(auth.ROLES[user['role']]['perms']), 'onboarding': onboarding(c['id']), 'unread': unread, 'open_tasks': tasks,
            'usage': plans.usage(c)}


class CompanyPatch(BaseModel):
    sectors: list[str] | None = None
    capabilities: list[str] | None = None
    regions: list[str] | None = None
    max_project_egp: float | None = None
    excluded_regions: list[str] | None = None
    never_send: list[str] | None = None


@app.patch('/api/company')
def patch_company(body: CompanyPatch, user=Me):
    auth.require(user, 'manage_users')
    patch = {k: v for k, v in body.model_dump().items() if v is not None}
    db.update('companies', 'id', user['company_id'], patch)
    db.run('DELETE FROM matches WHERE company_id = ?', user['company_id'])          # the activity changed: rank again
    db.audit(user['company_id'], user['name'], L('تعديل ملف الشركة', 'Company profile updated'), ', '.join(patch))
    return {'ok': True}


@app.get('/api/users')
def users(user=Me):
    return db.q('SELECT id, name, email, role, created_at FROM users WHERE company_id = ? ORDER BY created_at', user['company_id'])


class NewUser(BaseModel):
    name: str = Field(min_length=2)
    email: str
    password: str = Field(min_length=8)
    role: str


@app.post('/api/users')
def add_user(body: NewUser, user=Me):
    auth.require(user, 'manage_users')
    if body.role not in auth.ROLES:
        raise HTTPException(400, L('دور غير معروف', 'Unknown role'))
    if db.one('SELECT id FROM users WHERE lower(email) = lower(?)', body.email.strip()):
        raise HTTPException(400, L('البريد مسجل من قبل', 'This email is already registered'))
    plans.check(user['company'], 'users')
    db.insert('users', {'id': db.new_id('u'), 'company_id': user['company_id'], 'name': body.name.strip(), 'email': body.email.strip().lower(),
                        'pw_hash': auth.hash_password(body.password), 'role': body.role, 'created_at': db.now()})
    db.audit(user['company_id'], user['name'], L('إضافة مستخدم', 'User added'), f'{body.name} — {ar(auth.ROLES[body.role]["label"])}')
    return {'ok': True}


class Close(BaseModel):
    password: str


@app.post('/api/company/close')
def close_company(body: Close, request: Request, resp: Response, user=Me):
    auth.require(user, 'delete')
    u = db.one('SELECT pw_hash FROM users WHERE id = ?', user['id'])
    if not auth.check_password(body.password, u['pw_hash']):
        raise HTTPException(400, L('كلمة المرور غير صحيحة', 'Wrong password'))
    cid = user['company_id']
    for t in ('documents', 'analyses', 'drafts', 'tasks', 'jobs', 'matches', 'notifications', 'agent_runs', 'upgrade_requests'):
        db.run(f'DELETE FROM {t} WHERE company_id = ?', cid)
    db.run('DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE company_id = ?)', cid)
    db.run('DELETE FROM users WHERE company_id = ?', cid)
    db.update('companies', 'id', cid, {'status': 'closed', 'legal_name': '(closed)', 'capabilities': [], 'cr_number': ''})
    shutil.rmtree(settings.data_dir / 'files' / cid, ignore_errors=True)
    resp.delete_cookie(auth.COOKIE)
    return {'ok': True}


@app.get('/api/billing')
def billing(user=Me):
    return {'usage': plans.usage(user['company']),
            'requests': db.q('SELECT * FROM upgrade_requests WHERE company_id = ? ORDER BY created_at DESC LIMIT 10', user['company_id'])}


class UpgradeReq(BaseModel):
    kind: str = 'plan'               # plan | pack
    plan: str | None = None
    note: str = ''


def _upgrade_request(cid: str, who: str, kind: str, plan: str | None, note: str) -> None:
    db.insert('upgrade_requests', {'id': db.new_id('up'), 'company_id': cid, 'kind': kind, 'plan': plan, 'note': note[:300], 'status': 'open',
                                   'requested_by': who, 'created_at': db.now()})


@app.post('/api/billing/request')
def billing_request(body: UpgradeReq, user=Me):
    auth.require(user, 'billing')
    if body.kind == 'plan' and body.plan not in plans.PLANS:
        raise HTTPException(400, L('باقة غير معروفة', 'Unknown plan'))
    if db.one("SELECT id FROM upgrade_requests WHERE company_id = ? AND status = 'open' AND kind = ? AND COALESCE(plan,'') = ?",
              user['company_id'], body.kind, body.plan or ''):
        return {'ok': True, 'already': True}
    _upgrade_request(user['company_id'], user['name'], body.kind, body.plan, body.note)
    db.audit(user['company_id'], user['name'], L('طلب ترقية', 'Upgrade requested'), body.plan or 'pack')
    db.notify(user['company_id'], 'info', L('استلمنا طلبكم — سنتواصل معكم لإتمام الاشتراك والتفعيل.', 'Request received — we will contact you to complete the subscription.'), 'billing')
    return {'ok': True}


# ------------------------------------------------------------------ documents
@app.get('/api/documents')
def documents(user=Me):
    return db.q('SELECT id, type, title, filename, size, entity, status, never_send, fields, pages, note, uploaded_at, confirmed_by, required_slot '
                'FROM documents WHERE company_id = ? AND deleted = 0 ORDER BY uploaded_at DESC', user['company_id'])


@app.post('/api/documents')
async def upload_document(file: UploadFile = File(...), type: str = Form('other'), slot: str = Form(''), user=Me):
    auth.require(user, 'upload')
    data = await file.read()
    did = db.new_id('d')
    path, mime, _ = files.store(user['company_id'], did, file.filename or 'file', data)
    c = user['company']
    t = type if type in rules.DOC_TYPES else 'other'
    db.insert('documents', {'id': did, 'company_id': c['id'], 'type': t, 'title': Path(file.filename or 'file').stem[:200], 'filename': files.safe_name(file.filename or 'file'),
                            'path': str(path), 'mime': mime, 'size': len(data), 'entity': 'company', 'status': 'extracting',
                            'never_send': int(t in (c.get('never_send') or [])), 'fields': {}, 'extracted': None, 'deleted': 0,
                            'uploaded_at': db.now(), 'uploaded_by': user['name'], 'required_slot': slot or None})
    db.audit(c['id'], user['name'], L('رفع مستند', 'Document uploaded'), file.filename or '')
    O.enqueue('doc_extract', c['id'], did)
    return {'id': did}


@app.get('/api/documents/{doc_id}')
def document(doc_id: str, user=Me):
    d = auth.owned('documents', doc_id, user)
    d.pop('path', None)
    return d


@app.get('/api/documents/{doc_id}/file')
def document_file(doc_id: str, user=Me):
    d = auth.owned('documents', doc_id, user)
    return FileResponse(d['path'], media_type=d['mime'], filename=d['filename'])


class Confirm(BaseModel):
    title: str
    type: str
    entity: str = 'company'
    fields: dict = {}


@app.post('/api/documents/{doc_id}/confirm')
def confirm_document(doc_id: str, body: Confirm, user=Me):
    auth.require(user, 'upload')
    auth.owned('documents', doc_id, user)
    if body.type not in rules.DOC_TYPES:
        raise HTTPException(400, L('نوع غير معروف', 'Unknown type'))
    was_ready = O.ready(user['company_id'])
    db.update('documents', 'id', doc_id, {'title': body.title.strip()[:200], 'type': body.type, 'entity': 'group' if body.entity == 'group' else 'company',
                                          'fields': {k: v for k, v in body.fields.items() if v not in (None, '')}, 'status': 'confirmed',
                                          'confirmed_by': user['name'], 'confirmed_at': db.now()})
    db.audit(user['company_id'], user['name'], L('تأكيد بيانات مستند', 'Document data confirmed'), body.title)
    changed = O.recompute_company(user['company_id'], L(f'تأكيد «{body.title}»', f'Confirmed “{body.title}”'))
    if not was_ready and O.ready(user['company_id']):
        O.enqueue('search', user['company_id'], None, {})              # onboarding finished: the first search starts by itself
    return {'changed': changed}


class Flag(BaseModel):
    on: bool


@app.post('/api/documents/{doc_id}/never_send')
def never_send(doc_id: str, body: Flag, user=Me):
    auth.require(user, 'upload')
    d = auth.owned('documents', doc_id, user)
    db.update('documents', 'id', doc_id, {'never_send': int(body.on)})
    db.audit(user['company_id'], user['name'], L('منع إرسال مستند للنموذج', 'Document blocked from the model') if body.on else
             L('السماح بإرسال مستند للنموذج', 'Document allowed for the model'), d['title'])
    return {'changed': O.recompute_company(user['company_id'], L('سياسة الإرسال', 'Sending policy'))}


@app.post('/api/documents/{doc_id}/supersede')
def supersede(doc_id: str, user=Me):
    auth.require(user, 'upload')
    d = auth.owned('documents', doc_id, user)
    db.update('documents', 'id', doc_id, {'status': 'superseded'})
    db.audit(user['company_id'], user['name'], L('تعليم مستند كمستبدل', 'Document marked superseded'), d['title'])
    return {'changed': O.recompute_company(user['company_id'], L('حسم تعارض', 'Conflict resolved'))}


@app.delete('/api/documents/{doc_id}')
def delete_document(doc_id: str, user=Me):
    auth.require(user, 'upload')
    d = auth.owned('documents', doc_id, user)
    Path(d['path']).unlink(missing_ok=True)
    db.update('documents', 'id', doc_id, {'deleted': 1, 'fields': {}, 'extracted': None, 'path': ''})
    db.audit(user['company_id'], user['name'], L('حذف مستند', 'Document deleted'), d['title'])
    return {'changed': O.recompute_company(user['company_id'], L(f'حذف «{d["title"]}»', f'Deleted “{d["title"]}”'))}


# ------------------------------------------------------------------ search and opportunities
class SearchReq(BaseModel):
    force: bool = False


@app.post('/api/search')
def search(body: SearchReq, user=Me):
    auth.require(user, 'analyze')
    if not onboarding(user['company_id'])['ready']:
        raise HTTPException(400, L('أكدوا بيانات السجل التجاري والبطاقة الضريبية أولًا — البحث يعتمد على مستنداتكم المؤكدة',
                                   'Confirm your commercial register and tax card first — search relies on your confirmed documents'))
    running = db.one("SELECT id FROM jobs WHERE company_id = ? AND kind = 'search' AND state IN ('queued','running','delayed','interrupted')", user['company_id'])
    if running:
        return {'job': running['id'], 'already': True}
    return {'job': O.enqueue('search', user['company_id'], None, {'force': body.force})['id']}


@app.get('/api/opportunities')
def opportunities(closed: int = 0, user=Me):
    c = user['company']
    rows = db.q('SELECT t.*, m.score, m.reasons, m.by_ai, m.limits, m.updated_at AS ranked_at FROM tenders t '
                'LEFT JOIN matches m ON m.tender_id = t.id AND m.company_id = ?', c['id'])
    today = db.today()
    out = []
    for t in rows:
        is_closed = not rules.is_open(t, today)
        if bool(closed) != is_closed:
            continue
        if t['score'] is None:
            t['score'], t['reasons'] = rules.keyword_fit(c, t)
            t['by_ai'], t['limits'] = 0, rules.limits(c, t)
        b, v = O.booklet_of(t['id'])
        t['booklet'] = {'available': bool(b) or bool(t.get('booklet_url')), 'stored': bool(b), 'version': v}
        t['analysis'] = db.one('SELECT id, state FROM analyses WHERE company_id = ? AND tender_id = ? AND superseded = 0 ORDER BY created_at DESC LIMIT 1', c['id'], t['id'])
        t.pop('raw', None)
        out.append(t)
    out = rules.drop_web_duplicates(out)
    out.sort(key=lambda t: (-(t['score'] or 0), t['deadline'] or '9999'))
    return out


@app.get('/api/tenders/{tid}')
def tender(tid: str, user=Me):
    t = db.one('SELECT * FROM tenders WHERE id = ?', tid)
    if not t:
        raise HTTPException(404, L('غير موجود', 'Not found'))
    t.pop('raw', None)
    versions = db.q('SELECT tb.version, tb.added_at, b.filename, b.pages, b.extracted_at, b.id FROM tender_booklets tb JOIN booklets b ON b.id = tb.booklet_id '
                    'WHERE tb.tender_id = ? ORDER BY tb.version', tid)
    m = db.one('SELECT * FROM matches WHERE company_id = ? AND tender_id = ?', user['company_id'], tid)
    if not m:
        s, r = rules.keyword_fit(user['company'], t)
        m = {'score': s, 'reasons': r, 'by_ai': 0, 'limits': rules.limits(user['company'], t)}
    analyses = db.q('SELECT id, state, booklet_version, superseded, created_at FROM analyses WHERE company_id = ? AND tender_id = ? ORDER BY created_at DESC', user['company_id'], tid)
    drafts = db.q('SELECT d.id, d.lang, d.state, d.status, d.created_at FROM drafts d JOIN analyses a ON a.id = d.analysis_id '
                  'WHERE d.company_id = ? AND a.tender_id = ? ORDER BY d.created_at DESC', user['company_id'], tid)
    return {'tender': t, 'booklets': versions, 'match': m, 'analyses': analyses, 'drafts': drafts}


@app.post('/api/tenders/{tid}/booklet')
async def upload_booklet(tid: str, file: UploadFile = File(...), user=Me):
    auth.require(user, 'upload')
    if not db.one('SELECT id FROM tenders WHERE id = ?', tid):
        raise HTTPException(404, L('غير موجود', 'Not found'))
    b = O.add_booklet(tid, await file.read(), file.filename or 'booklet.pdf', user['company_id'])
    db.audit(user['company_id'], user['name'], L('رفع كراسة', 'Booklet uploaded'), b['filename'])
    return {'ok': True, 'booklet': b['id']}


@app.post('/api/tenders/{tid}/analyze')
def analyze(tid: str, user=Me):
    auth.require(user, 'analyze')
    t = db.one('SELECT * FROM tenders WHERE id = ?', tid)
    if not t:
        raise HTTPException(404, L('غير موجود', 'Not found'))
    if not onboarding(user['company_id'])['ready']:
        raise HTTPException(400, L('أكملوا تأكيد المستندات المطلوبة أولًا', 'Confirm the required documents first'))
    plans.check(user['company'], 'analyses')
    aid = db.new_id('an')
    db.insert('analyses', {'id': aid, 'company_id': user['company_id'], 'tender_id': tid, 'state': 'queued', 'results': [], 'overrides': {},
                           'suggestions': {}, 'created_by': user['name'], 'created_at': db.now(), 'superseded': 0, 'billable': 1})
    for old in db.q('SELECT id FROM analyses WHERE company_id = ? AND tender_id = ? AND id != ? AND superseded = 0', user['company_id'], tid, aid):
        db.update('analyses', 'id', old['id'], {'superseded': 1})
        db.run('DELETE FROM tasks WHERE analysis_id = ? AND done = 0', old['id'])     # the new analysis brings its own tasks
    O.enqueue('analysis', user['company_id'], aid)
    db.audit(user['company_id'], user['name'], L('بدء تحليل', 'Analysis started'), t['title'][:120])
    return {'id': aid}


# ------------------------------------------------------------------ analyses
def _analysis_view(a: dict, user: dict) -> dict:
    t = db.one('SELECT * FROM tenders WHERE id = ?', a['tender_id'])
    t.pop('raw', None)
    conds = O._conds(a)
    m = db.one('SELECT score FROM matches WHERE company_id = ? AND tender_id = ?', user['company_id'], t['id'])
    fit = m['score'] if m else rules.keyword_fit(user['company'], t)[0]
    b = db.one('SELECT id, filename, pages, injection, low_conf_pages, allows_consortium FROM booklets WHERE id = ?', a['booklet_id']) if a.get('booklet_id') else None
    docs = {d['id']: {'title': d['title'], 'type': d['type']} for d in db.q('SELECT id, title, type FROM documents WHERE company_id = ?', user['company_id'])}
    job = db.one("SELECT history, state, steps, step_index FROM jobs WHERE kind = 'analysis' AND ref_id = ?", a['id'])
    for k in ('tokens_in', 'tokens_out', 'cost_usd', 'calls'):
        a.pop(k, None)                                          # cost is the platform's business, not the company's
    return {**a, 'tender': t, 'conds': conds, 'booklet': b, 'docs': docs, 'job': job,
            'measures': rules.measures(a, conds, fit, t.get('deadline'), db.today(), t) if a.get('results') else None,
            'drafts': db.q('SELECT id, lang, state, status FROM drafts WHERE analysis_id = ?', a['id'])}


@app.get('/api/analyses')
def analyses(user=Me):
    return db.q('SELECT a.id, a.state, a.tender_id, a.booklet_version, a.superseded, a.created_at, t.title, t.deadline '
                'FROM analyses a JOIN tenders t ON t.id = a.tender_id WHERE a.company_id = ? ORDER BY a.created_at DESC', user['company_id'])


@app.get('/api/analyses/{aid}')
def analysis(aid: str, user=Me):
    return _analysis_view(auth.owned('analyses', aid, user), user)


class Override(BaseModel):
    cond_id: str
    status: str
    note: str = Field(min_length=2)
    doc_id: str | None = None


@app.post('/api/analyses/{aid}/override')
def override(aid: str, body: Override, user=Me):
    auth.require(user, 'analyze')
    a = auth.owned('analyses', aid, user)
    if body.status not in ('met', 'partial', 'notmet', 'unproven'):
        raise HTTPException(400, L('حالة غير صالحة', 'Invalid status'))
    ov = a.get('overrides') or {}
    ov[body.cond_id] = {'status': body.status, 'note': body.note, 'doc_id': body.doc_id, 'by': user['name'], 'at': db.now()}
    db.update('analyses', 'id', aid, {'overrides': ov})
    db.audit(user['company_id'], user['name'], L('تأكيد يدوي لشرط', 'Condition confirmed manually'), f'{body.cond_id} → {ar(rules.STATUS[body.status])}: {body.note}')
    O._match(db.one('SELECT * FROM analyses WHERE id = ?', aid))
    db.run("UPDATE drafts SET status = 'needs_rereview' WHERE analysis_id = ? AND status IN ('awaiting_approval','approved','blocked')", aid)
    return {'ok': True}


@app.get('/api/analyses/{aid}/matrix.csv')
def matrix(aid: str, lang: str = 'ar', user=Me):
    auth.require(user, 'export_internal')
    a = auth.owned('analyses', aid, user)
    a['conds'] = O._conds(a)
    docs = {d['id']: d for d in db.q('SELECT id, title FROM documents WHERE company_id = ?', user['company_id'])}
    return Response(export.matrix_csv(a, docs, 'en' if lang == 'en' else 'ar'), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="matrix-{aid}.csv"'})


class DraftReq(BaseModel):
    lang: str = 'ar'


@app.post('/api/analyses/{aid}/draft')
def make_draft(aid: str, body: DraftReq, user=Me):
    auth.require(user, 'draft')
    a = auth.owned('analyses', aid, user)
    if a['state'] != 'done' or a['superseded']:
        raise HTTPException(400, L('أكملوا تحليلًا حاليًا أولًا', 'Finish a current analysis first'))
    plans.check(user['company'], 'drafts')
    did = db.new_id('dr')
    db.insert('drafts', {'id': did, 'company_id': user['company_id'], 'analysis_id': aid, 'lang': 'en' if body.lang == 'en' else 'ar', 'state': 'queued',
                         'status': 'writing', 'sections': [], 'review': [], 'corrections': 0, 'blockers': [], 'created_by': user['name'], 'created_at': db.now()})
    O.enqueue('draft', user['company_id'], did)
    return {'id': did}


@app.get('/api/drafts')
def drafts(user=Me):
    return db.q('SELECT d.id, d.lang, d.state, d.status, d.created_at, d.analysis_id, t.title FROM drafts d JOIN analyses a ON a.id = d.analysis_id '
                'JOIN tenders t ON t.id = a.tender_id WHERE d.company_id = ? ORDER BY d.created_at DESC', user['company_id'])


@app.get('/api/drafts/{did}')
def draft(did: str, user=Me):
    d = auth.owned('drafts', did, user)
    a = db.one('SELECT tender_id FROM analyses WHERE id = ?', d['analysis_id'])
    d['tender'] = db.one('SELECT id, title, authority, ref_no FROM tenders WHERE id = ?', a['tender_id'])
    d['docs'] = {x['id']: x['title'] for x in db.q('SELECT id, title FROM documents WHERE company_id = ?', user['company_id'])}
    d['job'] = db.one("SELECT history, state, steps, step_index FROM jobs WHERE kind = 'draft' AND ref_id = ?", did)
    return d


@app.post('/api/drafts/{did}/approve')
def approve(did: str, user=Me):
    auth.require(user, 'approve')
    d = auth.owned('drafts', did, user)
    if d['status'] == 'blocked':
        raise HTTPException(400, L('لا يمكن اعتماد حزمة فيها شرط استبعادي غير محقق أو غير مثبت', 'A package with an unmet knock-out condition cannot be approved'))
    if d['status'] != 'awaiting_approval':
        raise HTTPException(400, L('المسودة ليست جاهزة للاعتماد (أعيدوا توليدها بعد أي تغيير)', 'The draft is not ready for approval (regenerate it after any change)'))
    db.update('drafts', 'id', did, {'status': 'approved', 'approved_by': user['name'], 'approved_at': db.now()})
    db.audit(user['company_id'], user['name'], L('اعتماد النسخة النهائية', 'Final version approved'), did)
    return {'ok': True}


@app.get('/api/drafts/{did}/docx')
def draft_docx(did: str, kind: str = 'internal', user=Me):
    d = auth.owned('drafts', did, user)
    if kind == 'final':
        auth.require(user, 'export_final')
        if d['status'] != 'approved':
            raise HTTPException(400, L('النسخة المقدمة تُصدَّر بعد الاعتماد فقط', 'The submitted copy is exported only after approval'))
    else:
        auth.require(user, 'export_internal')
    a = db.one('SELECT * FROM analyses WHERE id = ?', d['analysis_id'])
    a['conds'] = O._conds(a)
    t = db.one('SELECT * FROM tenders WHERE id = ?', a['tender_id'])
    docs = {x['id']: x for x in db.q('SELECT id, title FROM documents WHERE company_id = ?', user['company_id'])}
    data = export.draft_docx(d, user['company'], t, a, docs, kind)
    db.audit(user['company_id'], user['name'], L('تصدير Word', 'Word export'), kind)
    return Response(data, media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    headers={'Content-Disposition': f'attachment; filename="offer-{kind}-{d["lang"]}.docx"'})


# ------------------------------------------------------------------ tasks, agents, jobs, notifications
@app.get('/api/tasks')
def tasks(user=Me):
    return db.q('SELECT k.*, u.name AS owner, t.title AS tender FROM tasks k LEFT JOIN users u ON u.id = k.owner_id LEFT JOIN analyses a ON a.id = k.analysis_id '
                'LEFT JOIN tenders t ON t.id = a.tender_id WHERE k.company_id = ? ORDER BY k.done, k.due', user['company_id'])


@app.post('/api/tasks/{tid}')
def task_done(tid: str, body: Flag, user=Me):
    auth.require(user, 'read')
    k = auth.owned('tasks', tid, user)
    db.update('tasks', 'id', tid, {'done': int(body.on)})
    db.audit(user['company_id'], user['name'], L('إغلاق مهمة', 'Task closed') if body.on else L('إعادة فتح مهمة', 'Task reopened'), ar(k['title'])[:100])
    return {'ok': True}


@app.get('/api/agents')
def agents(user=Me):
    """What each agent did for this company, step by step — without tokens or cost (those are the platform's)."""
    cid = user['company_id']
    runs = db.q('SELECT id, agent, purpose, status, ms, input_summary, output_summary, error, at FROM agent_runs WHERE company_id = ? ORDER BY at DESC LIMIT 60', cid)
    totals = {r['agent']: r for r in db.q("SELECT agent, COUNT(*) calls, MAX(at) last FROM agent_runs WHERE company_id = ? GROUP BY agent", cid)}
    # an error is "resolved" once the same agent later did the same kind of work successfully (a retry, or a re-run)
    last_ok = {(r['agent'], r['purpose']): r['at'] for r in db.q("SELECT agent, purpose, MAX(at) at FROM agent_runs WHERE company_id = ? AND status = 'ok' GROUP BY agent, purpose", cid)}
    for r in runs:
        if r['status'] == 'error':
            r['resolved'] = last_ok.get((r['agent'], r['purpose']), '') > r['at']
    for t in totals.values():
        t['errors'] = 0
    for r in db.q("SELECT agent, purpose, at FROM agent_runs WHERE company_id = ? AND status = 'error'", cid):
        if r['agent'] in totals and not last_ok.get((r['agent'], r['purpose']), '') > r['at']:
            totals[r['agent']]['errors'] += 1
    platform = db.one("SELECT COUNT(*) calls, MAX(at) last FROM agent_runs WHERE company_id IS NULL AND agent = 'search'")
    if platform and platform['calls']:
        s = totals.setdefault('search', {'agent': 'search', 'calls': 0, 'errors': 0, 'last': None})
        s['shared_calls'] = platform['calls']
    active = db.q("SELECT kind, steps, step_index, state, updated_at FROM jobs WHERE company_id = ? AND state IN ('queued','running','delayed','interrupted') ORDER BY created_at", cid)
    return {'enabled': ai.enabled(), 'agents': [{'key': k, **v, 'totals': totals.get(k)} for k, v in ai.AGENTS.items()], 'runs': runs, 'active': active}


@app.get('/api/jobs')
def jobs(user=Me):
    return db.q('SELECT id, kind, ref_id, steps, step_index, state, attempts, history, created_at, updated_at FROM jobs WHERE company_id = ? '
                'ORDER BY created_at DESC LIMIT 40', user['company_id'])


@app.get('/api/notifications')
def notifications(user=Me):
    rows = db.q('SELECT * FROM notifications WHERE company_id = ? AND (user_id IS NULL OR user_id = ?) ORDER BY at DESC LIMIT 60', user['company_id'], user['id'])
    db.run('UPDATE notifications SET read = 1 WHERE company_id = ? AND (user_id IS NULL OR user_id = ?)', user['company_id'], user['id'])
    return rows


@app.get('/api/audit')
def audit_log(user=Me):
    return {'audit': db.q('SELECT * FROM audit WHERE company_id = ? ORDER BY id DESC LIMIT 100', user['company_id']),
            'security': db.q('SELECT * FROM security_events WHERE company_id = ? ORDER BY id DESC LIMIT 50', user['company_id'])}


# ------------------------------------------------------------------ platform owner (ADMIN_KEY)
def admin(x_admin_key: str = Header(default='')) -> None:
    if not settings.admin_key:
        raise HTTPException(403, L('لوحة المنصة معطلة: ضع ADMIN_KEY في ملف .env', 'The platform console is off: set ADMIN_KEY in .env'))
    if not hmac.compare_digest(x_admin_key, settings.admin_key):
        raise HTTPException(401, L('مفتاح الإدارة غير صحيح', 'Wrong admin key'))


Admin = Depends(admin)


@app.get('/api/admin/overview')
def admin_overview(_=Admin):
    cost = db.q('SELECT company_id, agent, COUNT(*) calls, SUM(tokens_in) tin, SUM(tokens_out) tout, SUM(cost_usd) cost FROM agent_runs GROUP BY company_id, agent')
    by_co: dict[str | None, dict] = {}
    for r in cost:
        by_co.setdefault(r['company_id'], {})[r['agent']] = {k: r[k] for k in ('calls', 'tin', 'tout', 'cost')}
    companies = []
    for c in db.q("SELECT * FROM companies WHERE status = 'active' ORDER BY created_at DESC"):
        companies.append({'id': c['id'], 'legal_name': c['legal_name'], 'created_at': c['created_at'], 'usage': plans.usage(c),
                          'users': db.one('SELECT COUNT(*) n FROM users WHERE company_id = ?', c['id'])['n'], 'agents': by_co.get(c['id'], {})})
    totals = db.one('SELECT COUNT(*) calls, SUM(tokens_in) tin, SUM(tokens_out) tout, SUM(cost_usd) cost FROM agent_runs')
    per_analysis = db.one("SELECT AVG(tokens_in + tokens_out) tokens, AVG(cost_usd) cost, COUNT(*) n FROM analyses WHERE state = 'done' AND tokens_in > 0")
    return {'companies': companies, 'platform': by_co.get(None, {}), 'totals': totals, 'per_analysis': per_analysis, 'prices_set': settings.price_in is not None,
            'requests': db.q('SELECT r.*, c.legal_name FROM upgrade_requests r JOIN companies c ON c.id = r.company_id ORDER BY r.created_at DESC LIMIT 50'),
            'pages': db.q('SELECT * FROM watch_pages ORDER BY created_at'), 'sources': _sources()}


class SetPlan(BaseModel):
    company_id: str
    plan: str
    extra_analyses: int = 0


@app.post('/api/admin/plan')
def admin_set_plan(body: SetPlan, _=Admin):
    if body.plan not in plans.PLANS or not db.one('SELECT id FROM companies WHERE id = ?', body.company_id):
        raise HTTPException(400, L('باقة أو شركة غير معروفة', 'Unknown plan or company'))
    patch = {'plan': body.plan, 'plan_since': db.today(), 'plan_ends': None if body.plan != 'trial' else (date.fromisoformat(db.today()) + timedelta(days=plans.TRIAL_DAYS)).isoformat()}
    if body.extra_analyses:
        c = db.one('SELECT extra_analyses FROM companies WHERE id = ?', body.company_id)
        patch['extra_analyses'] = (c['extra_analyses'] or 0) + body.extra_analyses
    db.update('companies', 'id', body.company_id, patch)
    db.run("UPDATE upgrade_requests SET status = 'done', handled_at = ? WHERE company_id = ? AND status = 'open'", db.now(), body.company_id)
    name = plans.PLANS[body.plan]['name']
    db.notify(body.company_id, 'green', L(f'فُعّلت باقة «{ar(name)}» — شكرًا لكم.', f'Your “{name.split(chr(0x241e))[-1]}” plan is active — thank you.'), 'billing')
    db.audit(body.company_id, L('المنصة', 'Platform'), L('تفعيل باقة', 'Plan activated'), body.plan)
    return {'ok': True}


class WatchPage(BaseModel):
    url: str
    name: str


@app.post('/api/admin/pages')
def admin_add_page(body: WatchPage, _=Admin):
    if not body.url.startswith('http'):
        raise HTTPException(400, L('رابط غير صالح', 'Invalid URL'))
    return {'added': P.add(body.url.strip(), body.name.strip(), 'admin')}


@app.post('/api/admin/refresh')
def admin_refresh(_=Admin):
    return {'queued': O.schedule_refresh()}


app.mount('/static', StaticFiles(directory=STATIC), name='static')
