"""The code orchestrator: a durable job queue in SQLite. Each job is a list of steps; the result of every step is saved
before the next one starts, so a restart resumes where it stopped. Provider failures are retried with backoff; budgets
stop an analysis and report what is left. The four agents are called only from here.
A scheduler refreshes the sources every REFRESH_HOURS and ranks what is new for every ready company, so a new tender
reaches the companies it fits without anyone pressing a button."""
from __future__ import annotations

import hashlib
import logging
import threading
import time
import traceback
from urllib.parse import unquote, urlparse

import httpx

from . import ai, db, files, rules
from .agents import analysis as A
from .agents import review as R
from .agents import search as S
from .agents import writer as W
from .config import settings
from .i18n import L, ar
from .sources import pages as P
from .sources import sczone, worldbank

log = logging.getLogger('orchestrator')
BACKOFF = [30, 60, 120, 300, 600]
SOURCE_TTL_S = 30 * 60
GOOD = 70                                                  # a new tender this good for a company triggers an alert
STEPS = {'doc_extract': ['extract'], 'search': ['sources', 'pages', 'web', 'rank'],
         'analysis': ['booklet', 'conditions', 'match', 'suggest'], 'draft': ['write', 'review', 'finalize']}
STRUCTURED_SOURCES = {'sczone': sczone, 'worldbank': worldbank}
KIND_NAME = {'doc_extract': L('قراءة مستند', 'Reading a document'), 'search': L('بحث', 'Search'), 'analysis': L('تحليل', 'Analysis'),
             'draft': L('مسودة', 'Draft')}


class Stop(Exception):
    """Ends a job without error (budget reached, waiting for the user, nothing to do)."""


def enqueue(kind: str, company_id: str | None, ref_id: str | None, params: dict | None = None) -> dict:
    job = {'id': db.new_id('job'), 'company_id': company_id, 'kind': kind, 'ref_id': ref_id, 'steps': STEPS[kind], 'step_index': 0,
           'state': 'queued', 'attempts': 0, 'next_at': 0, 'history': [], 'params': params or {}, 'created_at': db.now(), 'updated_at': db.now()}
    db.insert('jobs', job)
    wake.set()
    return job


def _hist(job: dict, text: str) -> None:
    a, e = text.split('␞', 1) if '␞' in text else (text, text)
    job['history'] = [*job['history'], L(f'{db.now()} — {a}', f'{db.now()} — {e}')]
    db.update('jobs', 'id', job['id'], {'history': job['history'], 'updated_at': db.now()})


def run_one() -> bool:
    """Runs one step of one runnable job. Returns False when nothing is runnable."""
    job = db.one("SELECT * FROM jobs WHERE state IN ('queued','delayed','interrupted') AND next_at <= ? ORDER BY created_at LIMIT 1", time.time())
    if not job:
        return False
    step = job['steps'][job['step_index']]
    if job['state'] == 'interrupted':
        _hist(job, L(f'استئناف بعد إعادة التشغيل من الخطوة «{step}» — الخطوات المكتملة لا تعاد',
                     f'Resumed after a restart at step “{step}” — finished steps are not repeated'))
    db.update('jobs', 'id', job['id'], {'state': 'running'})
    try:
        note = STEP[job['kind']][step](job)
        _hist(job, _join('✓', step, note))
        nxt = job['step_index'] + 1
        db.update('jobs', 'id', job['id'], {'step_index': nxt, 'attempts': 0, 'state': 'done' if nxt >= len(job['steps']) else 'queued'})
    except Stop as e:
        _hist(job, _join('⏹', step, str(e)))
        db.update('jobs', 'id', job['id'], {'state': 'stopped'})
    except ai.AIError as e:
        attempts = job['attempts'] + 1
        if e.retriable and attempts <= len(BACKOFF):
            wait = BACKOFF[attempts - 1]
            _hist(job, _join('⏳', step, L(f'{ar(str(e))} — محاولة {attempts}، إعادة بعد {wait} ث', f'{str(e).split(chr(0x241e))[-1]} — attempt {attempts}, retry in {wait}s')))
            db.update('jobs', 'id', job['id'], {'state': 'delayed', 'attempts': attempts, 'next_at': time.time() + wait})
            _mark(job, 'delayed', str(e))
        else:
            _hist(job, _join('✖', step, str(e)))
            db.update('jobs', 'id', job['id'], {'state': 'failed', 'attempts': attempts})
            _mark(job, 'failed', str(e))
    except Exception as e:                                   # a bug or bad file: fail this job visibly, keep the worker alive
        log.error('job %s failed: %s', job['id'], traceback.format_exc())
        msg = L(f'خطأ غير متوقع: {e}', f'Unexpected error: {e}')
        _hist(job, _join('✖', step, msg))
        db.update('jobs', 'id', job['id'], {'state': 'failed'})
        _mark(job, 'failed', msg)
    return True


def _join(mark: str, step: str, note: str) -> str:
    """'✓ step: note' in both languages, whatever the note is."""
    a, e = (note.split('␞', 1) + [note])[:2] if '␞' in note else (note, note)
    return L(f'{mark} {step}: {a}', f'{mark} {step}: {e}')


def _mark(job: dict, state: str, reason: str) -> None:
    table = {'analysis': 'analyses', 'draft': 'drafts'}.get(job['kind'])
    if table:
        db.update(table, 'id', job['ref_id'], {'state': state, **({'stop_reason': reason} if table == 'analyses' else {})})
        if table == 'analyses' and state == 'failed':
            _refund(job['ref_id'])
    if job['kind'] == 'doc_extract' and state == 'failed':
        db.update('documents', 'id', job['ref_id'], {'status': 'draft', 'note': L(f'تعذرت القراءة الآلية: {ar(reason)} — أدخلوا البيانات يدويًا',
                                                                                   'Automatic reading failed — enter the data manually')})
    if job['company_id'] and state == 'failed':
        link = {'analysis': f'analysis/{job["ref_id"]}', 'doc_extract': 'company'}.get(job['kind'], 'activity')
        tip = (L(' لم يُخصم من باقتكم — افتحوا التحليل واضغطوا «أعد التحليل».', ' It did not count against your plan — open it and press “Analyse again”.')
               if job['kind'] == 'analysis' else '')
        cause = (L('انقطاع مؤقت في الاتصال بخدمة الذكاء الاصطناعي', 'a temporary connection problem with the AI service')
                 if ai.is_connection_error(reason) else reason)
        db.notify(job['company_id'], 'red', L(f'لم يكتمل عمل ({ar(KIND_NAME[job["kind"]])}): {ar(cause)}.{ar(tip)}',
                                              f'A job did not finish ({KIND_NAME[job["kind"]].split(chr(0x241e))[-1]}): {cause.split(chr(0x241e))[-1]}.{tip.split(chr(0x241e))[-1]}'), link)


def _refund(analysis_id: str) -> None:
    """An analysis that never read its booklet does not count against the company's plan."""
    a = db.one('SELECT conds, results FROM analyses WHERE id = ?', analysis_id)
    if a and not a.get('results'):
        db.update('analyses', 'id', analysis_id, {'billable': 0})


def run_until_idle(max_steps: int = 500) -> int:
    n = 0
    while n < max_steps and run_one():
        n += 1
    return n


wake = threading.Event()
_started = False


def start_worker(scheduler: bool = True) -> None:
    global _started
    if _started:
        return
    _started = True
    db.run("UPDATE jobs SET state = 'interrupted' WHERE state = 'running'")      # crashed mid-step last time → resume
    P.seed()

    def loop():
        while True:
            try:
                if not run_one():
                    wake.wait(2)
                    wake.clear()
            except Exception:                                # never let the worker thread die
                log.error(traceback.format_exc())
                time.sleep(2)
    threading.Thread(target=loop, name='job-worker', daemon=True).start()
    if scheduler:
        threading.Thread(target=_schedule, name='refresh-scheduler', daemon=True).start()


def _schedule() -> None:
    time.sleep(20)                                           # let the server come up first
    while True:
        try:
            schedule_refresh()
        except Exception:
            log.error(traceback.format_exc())
        time.sleep(max(600, settings.refresh_hours * 3600))


def schedule_refresh() -> int:
    """One automatic round: an 'auto' search for every company that finished onboarding (sources are shared and fetched
    once; only tenders a company has not seen are ranked, then companies are alerted). Returns the jobs queued."""
    n = 0
    for c in db.q("SELECT id FROM companies WHERE status = 'active'"):
        if not ready(c['id']):
            continue
        if db.one("SELECT id FROM jobs WHERE company_id = ? AND kind = 'search' AND state IN ('queued','running','delayed','interrupted')", c['id']):
            continue
        enqueue('search', c['id'], None, {'auto': True})
        n += 1
    return n


# ------------------------------------------------------------------------------ helpers shared by steps
def company(cid: str) -> dict:
    return db.one('SELECT * FROM companies WHERE id = ?', cid)


def docs_of(cid: str) -> list[dict]:
    return db.q('SELECT * FROM documents WHERE company_id = ? AND deleted = 0', cid)


def ready(cid: str) -> bool:
    docs = db.q("SELECT type FROM documents WHERE company_id = ? AND deleted = 0 AND status = 'confirmed'", cid)
    have = {d['type'] for d in docs}
    return all(t in have for t, _ in rules.REQUIRED_AT_SIGNUP)


def booklet_of(tender_id: str) -> tuple[dict | None, int]:
    tb = db.one('SELECT * FROM tender_booklets WHERE tender_id = ? ORDER BY version DESC LIMIT 1', tender_id)
    return (db.one('SELECT * FROM booklets WHERE id = ?', tb['booklet_id']), tb['version']) if tb else (None, 0)


def usage_of(a: dict) -> ai.Usage:
    return ai.Usage(a.get('tokens_in') or 0, a.get('tokens_out') or 0, a.get('cost_usd') or 0.0, a.get('calls') or 0)


def save_usage(a_id: str, u: ai.Usage) -> None:
    db.update('analyses', 'id', a_id, {'tokens_in': u.tokens_in, 'tokens_out': u.tokens_out, 'cost_usd': u.cost_usd, 'calls': u.calls})


def budget_left(u: ai.Usage) -> tuple[bool, str]:
    if u.calls >= settings.max_calls:
        return False, L(f'بلغ التحليل حد الاستدعاءات ({settings.max_calls})', f'The analysis reached its call limit ({settings.max_calls})')
    if u.tokens_in + u.tokens_out >= settings.max_tokens:
        return False, L(f'بلغ التحليل حد الرموز ({settings.max_tokens:,})', f'The analysis reached its token limit ({settings.max_tokens:,})')
    if settings.price_in is not None and u.cost_usd >= settings.budget_usd:
        return False, L(f'بلغ التحليل حد الميزانية (${settings.budget_usd:.2f})', f'The analysis reached its budget (${settings.budget_usd:.2f})')
    return True, ''


def add_booklet(tender_id: str, data: bytes, filename: str, by_company: str | None) -> dict:
    """Stores a booklet (download or upload). The same file is stored once and its extraction is shared."""
    sha = hashlib.sha256(data).hexdigest()
    b = db.one('SELECT * FROM booklets WHERE sha256 = ?', sha)
    if not b:
        bid = db.new_id('bk')
        path, mime, _ = files.store('booklets', bid, filename, data)
        if mime != 'application/pdf':
            raise ValueError(L('الكراسة يجب أن تكون PDF', 'The booklet must be a PDF'))
        pages = files.extract_pages(path, mime)
        b = db.insert('booklets', {'id': bid, 'tender_id': tender_id, 'sha256': sha, 'path': str(path), 'filename': files.safe_name(filename),
                                   'pages': len(pages), 'text_chars': sum(len(p) for p in pages), 'page_texts': pages, 'conditions': None,
                                   'allows_consortium': 0, 'injection': [], 'low_conf_pages': [], 'version': 1, 'extracted_at': None,
                                   'uploaded_by_company': by_company, 'created_at': db.now()})
    cur = db.one('SELECT * FROM tender_booklets WHERE tender_id = ? ORDER BY version DESC LIMIT 1', tender_id)
    if cur and cur['booklet_id'] == b['id']:
        return b
    version = (cur['version'] + 1) if cur else 1
    db.insert('tender_booklets', {'tender_id': tender_id, 'booklet_id': b['id'], 'version': version, 'added_at': db.now()})
    if cur:                                                   # an addendum / new version: older analyses are marked, not deleted
        title = tender_title(tender_id)[:80]
        for a in db.q('SELECT * FROM analyses WHERE tender_id = ? AND superseded = 0', tender_id):
            db.update('analyses', 'id', a['id'], {'superseded': 1})
            db.run("UPDATE drafts SET status = 'needs_rereview' WHERE analysis_id = ?", a['id'])
            db.notify(a['company_id'], 'amber', L(f'صدرت نسخة جديدة (ملحق) من كراسة «{title}» — التحليل السابق على النسخة {cur["version"]}. أعيدوا التحليل.',
                                                  f'A new version (addendum) of the booklet for “{title}” was published — re-run the analysis.'), f'tender/{tender_id}')
    return b


def tender_title(tid: str) -> str:
    t = db.one('SELECT title FROM tenders WHERE id = ?', tid)
    return t['title'] if t else tid


def download_booklet(url: str) -> bytes:
    host = urlparse(url).netloc.lower()
    if not (S.allowed(url) or host.endswith('sczone.eg')):
        raise ValueError(L('رابط الكراسة ليس على نطاق رسمي مسموح', 'The booklet link is not on an allowed official domain'))
    with httpx.Client(follow_redirects=True, timeout=60, headers=sczone.HEADERS) as c:
        r = c.get(url)
        r.raise_for_status()
        data = r.content
    if not data.startswith(b'%PDF'):
        raise ValueError(L('الرابط لم يُرجع ملف PDF (قد يتطلب تسجيلًا أو دفعًا — لا نتخطى ذلك)',
                           'The link did not return a PDF (it may need a sign-in or a payment — we do not bypass that)'))
    return data


def upsert_tender(t: dict) -> tuple[str, bool]:
    key = f'{t["source"]}:{t.get("ref_no") or files.norm(t["title"])[:160]}'
    cur = db.one('SELECT id FROM tenders WHERE dedupe_key = ?', key)
    if not cur:                                               # the same announcement from another source
        nt = files.norm(t['title'])[:120]
        for o in db.q('SELECT id, ref_no, authority, title FROM tenders WHERE deadline IS ? OR deadline = ?', t.get('deadline'), t.get('deadline')):
            same_ref = t.get('ref_no') and o['ref_no'] and files.norm(o['ref_no']) == files.norm(t['ref_no']) \
                and files.norm(o['authority'] or '') == files.norm(t.get('authority') or '')
            if same_ref or (len(nt) > 30 and files.norm(o['title'])[:120] == nt):
                cur = o
                break
    row = {k: t.get(k) for k in ('source', 'source_url', 'kind', 'ref_no', 'title', 'authority', 'summary', 'region', 'published', 'deadline',
                                 'booklet_price', 'guarantee', 'booklet_url', 'est_value_egp', 'lang')}
    if cur:
        keep = {k: v for k, v in row.items() if v is not None and k not in ('source', 'source_url')}
        db.update('tenders', 'id', cur['id'], keep | {'fetched_at': db.now()})
        return cur['id'], False
    tid = db.new_id('t')
    db.insert('tenders', {'id': tid, 'dedupe_key': key, **row, 'fetched_at': db.now(), 'raw': t})
    return tid, True


def open_tenders() -> list[dict]:
    return rules.drop_web_duplicates(db.q(f'SELECT * FROM tenders WHERE {rules.OPEN_SQL} ORDER BY deadline', rules.open_args(db.today())))


def _ts(s: str) -> float:
    try:
        return time.mktime(time.strptime(s[:16], '%Y-%m-%d %H:%M'))
    except ValueError:
        return 0


# ------------------------------------------------------------------------------ steps: documents
def doc_extract(job):
    d = db.one('SELECT * FROM documents WHERE id = ?', job['ref_id'])
    if not d or d['deleted'] or not d['path']:          # deleted while it was waiting to be read: nothing to do
        return L('المستند حُذف قبل قراءته — لا شيء لفعله', 'The document was deleted before it was read — nothing to do')
    c = company(job['company_id'])
    pages = files.extract_pages(files.Path(d['path']), d['mime'])
    db.update('documents', 'id', d['id'], {'pages': len(pages), 'text_chars': sum(len(p) for p in pages)})
    if d['never_send']:
        db.update('documents', 'id', d['id'], {'status': 'draft', 'note': L('ممنوع إرساله للنموذج: أدخلوا بياناته يدويًا', 'Blocked from the model: enter its data manually')})
        return L('لم يُرسل للنموذج (سياسة الشركة)', 'Not sent to the model (company policy)')
    try:
        x = A.extract_document(d, c, pages)
    except ai.AIUnavailable as e:
        db.update('documents', 'id', d['id'], {'status': 'draft', 'note': L(f'{ar(str(e))}. أدخلوا البيانات يدويًا.', 'The agents are off — enter the data manually.')})
        return L('الوكيل معطل — إدخال يدوي', 'Agent off — manual entry')
    patch = {'status': 'draft', 'extracted': x, 'fields': A.fields_from_extraction(x), 'note': None,
             'entity': 'group' if x.get('is_group_or_parent_entity') else 'company'}
    if x.get('doc_type') and d['type'] in ('other', None, ''):
        patch['type'] = x['doc_type']
    if x.get('title'):
        patch['title'] = x['title'][:200]
    if x.get('instructions_found_in_document'):
        db.security(c['id'], 'prompt-injection', f'{d["filename"]}: {x["instructions_found_in_document"][0][:200]}')
        patch['note'] = L('تحذير: المستند يحتوي نصًا يشبه تعليمات للنموذج — عومل كبيانات وتجوهل',
                          'Warning: the document contains text that looks like instructions to the model — treated as data and ignored')
    db.update('documents', 'id', d['id'], patch)
    db.notify(c['id'], 'info', L(f'قرأ وكيل التحليل «{d["filename"]}» — راجعوا البيانات وأكدوها', f'The analysis agent read “{d["filename"]}” — review and confirm its data'),
              f'doc/{d["id"]}')
    n = len(patch['fields'])
    return L(f'استخراج {n} حقلًا (ثقة {x.get("confidence")}) — بانتظار تأكيد الشركة', f'{n} field(s) proposed ({x.get("confidence")} confidence) — awaiting confirmation')


# ------------------------------------------------------------------------------ steps: search
def search_sources(job):
    """Structured sources read by code (no model): SCZone and the World Bank API. Shared by all companies."""
    notes_ar, notes_en = [], []
    force = (job.get('params') or {}).get('force')
    with httpx.Client(follow_redirects=True, headers=sczone.HEADERS) as client:
        for key, mod in STRUCTURED_SOURCES.items():
            st = db.one('SELECT * FROM source_status WHERE source = ?', key)
            name_a, name_e = ar(mod.NAME), mod.NAME.split('␞')[-1]
            if st and st['last_ok'] and not force and time.time() - _ts(st['last_ok']) < SOURCE_TTL_S:
                notes_ar.append(f'{name_a}: حديث')
                notes_en.append(f'{name_e}: fresh')
                continue
            try:
                items = mod.fetch(client)
                new = sum(upsert_tender(t)[1] for t in items)
                db.run('INSERT OR REPLACE INTO source_status (source, last_ok, last_error, failures, last_count) VALUES (?,?,?,?,?)', key, db.now(), None, 0, len(items))
                notes_ar.append(f'{name_a}: {len(items)} إعلان ({new} جديد)')
                notes_en.append(f'{name_e}: {len(items)} notices ({new} new)')
            except Exception as e:
                f = (st['failures'] if st else 0) + 1
                db.run('INSERT OR REPLACE INTO source_status (source, last_ok, last_error, failures, last_count) VALUES (?,?,?,?,?)',
                       key, st['last_ok'] if st else None, str(e)[:300], f, st['last_count'] if st else None)
                notes_ar.append(f'{name_a}: تعذر الجلب')
                notes_en.append(f'{name_e}: unreachable')
    return L(' · '.join(notes_ar), ' · '.join(notes_en))


def search_pages(job):
    """Official tender pages on the watch list: fetched by code; read by the search agent only when their text changed."""
    force = (job.get('params') or {}).get('force')
    checked = changed = new = failed = 0
    with httpx.Client(follow_redirects=True) as client:
        for p in db.q('SELECT * FROM watch_pages WHERE enabled = 1 ORDER BY created_at'):
            if p['last_checked'] and not force and time.time() - _ts(p['last_checked']) < SOURCE_TTL_S:
                continue
            checked += 1
            try:
                text, links, sha = P.fetch(client, p['url'])
            except Exception as e:
                failed += 1
                db.update('watch_pages', 'id', p['id'], {'last_checked': db.now(), 'last_error': str(e)[:200]})
                continue
            if sha == p['last_hash']:
                db.update('watch_pages', 'id', p['id'], {'last_checked': db.now(), 'last_ok': db.now(), 'last_error': None})
                continue
            try:
                found = S.read_page(p, text, links, ai.Usage())
            except ai.AIUnavailable:
                db.update('watch_pages', 'id', p['id'], {'last_checked': db.now(), 'last_error': L('الوكلاء معطلون', 'agents off')})
                continue
            changed += 1
            n = sum(upsert_tender(t)[1] for t in found)
            new += n
            db.update('watch_pages', 'id', p['id'], {'last_hash': sha, 'last_checked': db.now(), 'last_ok': db.now(), 'last_error': None,
                                                     'found': len(found)})
    total = db.one('SELECT COUNT(*) n FROM watch_pages WHERE enabled = 1')['n']
    return L(f'{total} صفحة مراقبة: فُحصت {checked}، تغيّرت {changed}، تعذرت {failed} — {new} مناقصة جديدة',
             f'{total} watched pages: {checked} checked, {changed} changed, {failed} unreachable — {new} new tenders')


def search_web(job):
    if (job.get('params') or {}).get('auto'):
        return L('تخطي (تحديث تلقائي — بحث الويب عند الطلب فقط)', 'Skipped (automatic refresh — web search runs on request)')
    if not settings.web_search:
        return L('البحث على الويب معطل في .env', 'Web search is off in .env')
    c = company(job['company_id'])
    try:
        found, listing = S.web_find(c, S.company_brief(c, docs_of(c['id'])), ai.Usage())
    except ai.AIUnavailable as e:
        return L(f'تخطي: {ar(str(e))}', 'Skipped: the agents are off')
    new = 0
    for t in found:
        host = urlparse(t['url']).netloc
        if P.structured(host):                      # SCZone / World Bank are read by their own source: no second copy
            continue
        why = t.get('why_relevant')
        _, is_new = upsert_tender({'source': f'web:{host}', 'source_url': t['url'], 'kind': 'tender', 'ref_no': t.get('ref_no'), 'title': t['title'],
                                   'authority': t['authority'], 'summary': (t.get('summary') or '') + (f'\nسبب الترشيح: {why}' if why else ''), 'lang': 'ar',
                                   'published': t.get('published'), 'deadline': t.get('deadline'), 'booklet_url': t.get('booklet_url')})
        new += is_new
    added = sum(P.add(p['url'], p['authority'], 'web') for p in listing)
    return L(f'بحث ويب في النطاقات الرسمية: {len(found)} نتيجة ({new} جديدة)، و{added} صفحة مناقصات رسمية أضيفت للمراقبة',
             f'Web search on official domains: {len(found)} results ({new} new); {added} official tender page(s) added to the watch list')


def search_rank(job):
    c = company(job['company_id'])
    params = job.get('params') or {}
    docs = docs_of(c['id'])
    tenders = open_tenders()
    if not tenders:
        return L('لا مناقصات مفتوحة في القاعدة الآن', 'No open tenders in the database right now')
    seen = {m['tender_id'] for m in db.q('SELECT tender_id FROM matches WHERE company_id = ? AND by_ai = 1', c['id'])}
    todo = tenders if params.get('force') else [t for t in tenders if t['id'] not in seen]
    brief = S.company_brief(c, docs)
    by_ai: dict[str, dict] = {}
    note = L('', '')
    try:
        if todo:
            by_ai = S.rank(c, brief, todo, ai.Usage())
    except ai.AIUnavailable:
        note = L(' (ترتيب بالكلمات — الوكيل معطل)', ' (keyword ranking — agent off)')
    fresh_good = []
    for t in todo:
        if t['id'] in by_ai:
            r = by_ai[t['id']]
            score, reasons, sector, ai_flag = r['score'], r['reasons'], r['sector'], 1
        else:
            score, reasons = rules.keyword_fit(c, t)
            sector, ai_flag = None, 0
        known = db.one('SELECT 1 FROM matches WHERE company_id = ? AND tender_id = ?', c['id'], t['id'])
        db.run('INSERT OR REPLACE INTO matches (company_id, tender_id, score, reasons, by_ai, sector, limits, updated_at) VALUES (?,?,?,?,?,?,?,?)',
               c['id'], t['id'], score, reasons, ai_flag, sector, rules.limits(c, t), db.now())
        if ai_flag and score >= GOOD and not known:
            fresh_good.append((score, t))
    fresh_good.sort(key=lambda x: -x[0])
    if params.get('auto'):
        for score, t in fresh_good[:5]:
            db.notify(c['id'], 'green', L(f'مناقصة جديدة تناسبكم بنسبة {score}%: {t["title"][:90]}', f'New tender, {score}% fit: {t["title"][:90]}'), f'tender/{t["id"]}')
    else:
        db.notify(c['id'], 'info', L(f'انتهى البحث: {len(tenders)} مناقصة مفتوحة، {len(fresh_good)} منها جديدة ومناسبة لكم',
                                     f'Search finished: {len(tenders)} open tenders, {len(fresh_good)} new and a good fit'), 'opportunities')
    a, e = (note.split('␞') + [''])[:2]
    return L(f'رُتبت {len(todo)} مناقصة من {len(tenders)} مفتوحة{a}', f'Ranked {len(todo)} of {len(tenders)} open tenders{e}')


# ------------------------------------------------------------------------------ steps: analysis
def an_booklet(job):
    a = db.one('SELECT * FROM analyses WHERE id = ?', job['ref_id'])
    db.update('analyses', 'id', a['id'], {'state': 'running'})
    b, v = booklet_of(a['tender_id'])
    if not b:
        t = db.one('SELECT * FROM tenders WHERE id = ?', a['tender_id'])
        if not t.get('booklet_url'):
            db.update('analyses', 'id', a['id'], {'state': 'waiting_booklet', 'billable': 0, 'stop_reason': L(
                'الكراسة غير متاحة على الموقع — ارفعوها من صفحة المناقصة ثم أعيدوا التحليل',
                'The booklet is not online — upload it on the tender page, then analyse again')})
            raise Stop(L('لا كراسة: بانتظار رفع الشركة', 'No booklet: waiting for the company to upload it'))
        try:
            data = download_booklet(t['booklet_url'])
        except (httpx.HTTPError, ValueError) as e:
            db.update('analyses', 'id', a['id'], {'state': 'waiting_booklet', 'billable': 0, 'stop_reason': L(
                f'تعذر تنزيل الكراسة ({ar(str(e))}) — ارفعوها يدويًا', 'The booklet could not be downloaded — upload it manually')})
            raise Stop(L('تعذر التنزيل', 'Download failed'))
        b = add_booklet(t['id'], data, unquote(urlparse(t['booklet_url']).path.split('/')[-1]) or 'booklet.pdf', None)
        b, v = booklet_of(t['id'])
    db.update('analyses', 'id', a['id'], {'booklet_id': b['id'], 'booklet_version': v})
    return L(f'الكراسة: {b["filename"]} ({b["pages"]} صفحة، نسخة {v})', f'Booklet: {b["filename"]} ({b["pages"]} pages, version {v})')


def an_conditions(job):
    a = db.one('SELECT * FROM analyses WHERE id = ?', job['ref_id'])
    b = db.one('SELECT * FROM booklets WHERE id = ?', a['booklet_id'])
    t = db.one('SELECT * FROM tenders WHERE id = ?', a['tender_id'])
    if b['conditions'] is not None:
        n = len(b['conditions'])
        return L(f'الشروط مستخرجة سابقًا لهذه النسخة ({n} شرطًا) — أعيد استخدامها بلا تكلفة', f'Conditions already extracted for this version ({n}) — reused at no cost')
    u = usage_of(a)
    ok, why = budget_left(u)
    if not ok:
        _stop_budget(a, why, 0, b['pages'])
    remaining_tokens = settings.max_tokens - (u.tokens_in + u.tokens_out)
    try:
        out, covered = A.extract_conditions(b, t, b['page_texts'] or [], b['path'], b['filename'], a['company_id'], u,
                                            char_limit=max(20_000, min(240_000, int(remaining_tokens * 1.6))))
    except ai.AIUnavailable as e:
        db.update('analyses', 'id', a['id'], {'state': 'failed', 'billable': 0, 'stop_reason': L(
            f'{ar(str(e))}. استخراج الشروط يحتاج وكيل التحليل.', 'The agents are off. Extracting conditions needs the analysis agent.')})
        raise Stop(str(e))
    finally:
        save_usage(a['id'], u)
    conds = A.verify_quotes(out['conditions'], b['page_texts'] or [], out['unreadable_pages'])
    injection = out['instructions_found_in_document']
    db.update('booklets', 'id', b['id'], {'conditions': conds, 'allows_consortium': int(out['allows_consortium']), 'injection': injection,
                                          'low_conf_pages': out['unreadable_pages'], 'extracted_at': db.now()})
    patch = {}
    if out.get('deadline') and not t.get('deadline'):
        patch['deadline'] = out['deadline']
    if out.get('estimated_value_egp') and not t.get('est_value_egp'):
        patch['est_value_egp'] = out['estimated_value_egp']
    db.update('tenders', 'id', t['id'], patch)
    if injection:
        db.security(a['company_id'], 'prompt-injection', f'{b["filename"]} p{injection[0]["page"]}: {injection[0]["quote"][:200]}')
        db.notify(a['company_id'], 'amber', L(f'تنبيه أمان: كراسة «{t["title"][:60]}» تحتوي نصًا يشبه تعليمات للنموذج — عومل كبيانات',
                                              f'Security note: the booklet for “{t["title"][:60]}” contains text that looks like instructions to the model — treated as data'),
                  f'analysis/{a["id"]}')
    low = sum(1 for c in conds if c['low_confidence'])
    if b['pages'] and covered < b['pages']:
        db.update('booklets', 'id', b['id'], {'conditions': None})       # partial: not shared as a complete extraction
        db.update('analyses', 'id', a['id'], {'results': [], 'suggestions': {}, 'overrides': a.get('overrides') or {}})
        a2 = db.one('SELECT * FROM analyses WHERE id = ?', a['id'])
        _match(a2, conds)
        _stop_budget(a2, L('حد الرموز', 'Token limit'), covered, b['pages'])
    warn = (' — ⚠ نص يشبه تعليمات', ' — ⚠ instruction-like text') if injection else ('', '')
    return L(f'{len(conds)} شرطًا من {b["pages"]} صفحة ({low} يحتاج تأكيد قراءة){warn[0]}', f'{len(conds)} conditions from {b["pages"]} pages ({low} to confirm){warn[1]}')


def _stop_budget(a: dict, why: str, done: int, total: int) -> None:
    reason = L(f'{ar(why)}: قُرئ {done} من {total} صفحة. المتبقي: الصفحات {done + 1}–{total} — راجعوها يدويًا أو ارفعوا الحد في .env',
               f'{why.split(chr(0x241e))[-1]}: read {done} of {total} pages. Pages {done + 1}–{total} remain — review them manually or raise the limit in .env')
    db.update('analyses', 'id', a['id'], {'state': 'stopped_budget', 'stop_reason': reason})
    _task(a, None, 'budget', L('استكمال قراءة الكراسة', 'Finish reading the booklet'), reason, 'officer')
    db.notify(a['company_id'], 'amber', reason, f'analysis/{a["id"]}')
    raise Stop(reason)


def _conds(a: dict) -> list[dict]:
    if a.get('conds'):
        return a['conds']                                     # the analysis keeps the conditions of ITS booklet version
    b = db.one('SELECT conditions FROM booklets WHERE id = ?', a['booklet_id']) if a.get('booklet_id') else None
    return (b or {}).get('conditions') or []


def _match(a: dict, conds: list[dict] | None = None) -> dict:
    conds = conds if conds is not None else _conds(a)
    c = company(a['company_id'])
    t = db.one('SELECT * FROM tenders WHERE id = ?', a['tender_id'])
    b = db.one('SELECT allows_consortium FROM booklets WHERE id = ?', a['booklet_id']) or {}
    docs = docs_of(c['id'])
    ov = a.get('overrides') or {}
    results = {x['id']: {'cond_id': x['id'], **rules.evaluate(x, c, docs, t.get('deadline'), db.today(), bool(b.get('allows_consortium')), ov.get(x['id']))}
               for x in conds}
    db.update('analyses', 'id', a['id'], {'results': list(results.values()), 'conds': conds})
    _sync_tasks(a, conds, results)
    return results


def an_match(job):
    a = db.one('SELECT * FROM analyses WHERE id = ?', job['ref_id'])
    res = _match(a)
    met = sum(1 for r in res.values() if r['status'] == 'met')
    return L(f'مطابقة بالكود: {met}/{len(res)} محقق بدليل', f'Matched by code: {met}/{len(res)} met with evidence')


def an_suggest(job):
    a = db.one('SELECT * FROM analyses WHERE id = ?', job['ref_id'])
    conds = _conds(a)
    res = {r['cond_id']: r for r in a['results'] or []}
    need = [c for c in conds if res.get(c['id'], {}).get('gap') in ('manual', 'confirm_reading') and not c.get('low_confidence')]
    note = L('لا شروط تحتاج اقتراح دليل', 'No condition needs an evidence suggestion')
    u = usage_of(a)
    if need and budget_left(u)[0]:
        docs = [d for d in docs_of(a['company_id']) if d['status'] == 'confirmed']
        try:
            sug = A.suggest_evidence(need, docs, a['company_id'], a['id'], u)
            db.update('analyses', 'id', a['id'], {'suggestions': sug})
            note = L(f'اقتراح أدلة لـ {len(sug)} شرطًا (للمراجعة البشرية — لا يغير الحالة)', f'Evidence suggested for {len(sug)} condition(s) (for human review — no status change)')
        except ai.AIUnavailable:
            note = L('تخطي اقتراح الأدلة — الوكيل معطل', 'Evidence suggestions skipped — agent off')
        finally:
            save_usage(a['id'], u)
    db.update('analyses', 'id', a['id'], {'state': 'done', 'done_at': db.now(), 'stop_reason': None, 'billable': 1})
    title = tender_title(a['tender_id'])[:70]
    db.notify(a['company_id'], 'info', L(f'اكتمل تحليل «{title}»', f'Analysis finished: “{title}”'), f'analysis/{a["id"]}')
    return note


def _task(a: dict, cond_id: str | None, kind: str, title: str, action: str, role: str, knockout: bool = False) -> None:
    t = db.one('SELECT deadline FROM tenders WHERE id = ?', a['tender_id'])
    owner = db.one('SELECT id FROM users WHERE company_id = ? AND role = ? ORDER BY created_at LIMIT 1', a['company_id'], role) or \
        db.one("SELECT id FROM users WHERE company_id = ? AND role = 'admin' ORDER BY created_at LIMIT 1", a['company_id'])
    due = None
    if t and t.get('deadline'):
        from datetime import date, timedelta
        due = (date.fromisoformat(t['deadline']) - timedelta(days=14 if kind == 'renew' else 5)).isoformat()
    db.insert('tasks', {'id': db.new_id('tk'), 'company_id': a['company_id'], 'analysis_id': a['id'], 'cond_id': cond_id, 'kind': kind,
                        'title': title, 'action': action, 'owner_id': owner['id'] if owner else None, 'due': due, 'done': 0,
                        'knockout': int(knockout), 'created_at': db.now()})


def _sync_tasks(a: dict, conds: list[dict], results: dict) -> None:
    db.run("DELETE FROM tasks WHERE analysis_id = ? AND done = 0 AND kind NOT IN ('budget','confirm')", a['id'])
    steps = [c for c in conds if results[c['id']].get('gap') == 'action' and results[c['id']]['status'] != 'met']
    if steps:                      # submission steps are one checklist, not dozens of tasks; each step is listed in the analysis
        n = len(steps)
        _task(a, None, 'action', L(f'قائمة إجراءات التقديم: {n} خطوة من الكراسة', f'Submission checklist: {n} step(s) from the booklet'),
              L('راجعوها في صفحة التحليل (الحالة «إجراء تقديم»)', 'Go through them on the analysis page (status “Submission step”)'),
              'officer', any(c.get('knockout') for c in steps))
    for c in conds:
        r = results[c['id']]
        if r['status'] == 'met' or not r.get('gap') or r['gap'] == 'action':
            continue
        g = rules.GAP_TITLE.get(r['gap'], r['gap'])
        _task(a, c['id'], r['gap'], L(f'{ar(g)}: {c["text"][:140]}', f'{g.split(chr(0x241e))[-1]}: {c["text"][:140]}'), r.get('action') or '',
              'officer' if r['gap'] in ('upload', 'action', 'confirm_reading') else 'admin', bool(c.get('knockout')))


def recompute_company(cid: str, why: str) -> int:
    """A company change (confirm/delete/never-send) re-evaluates only the code results — no model call."""
    changed = 0
    for a in db.q("SELECT * FROM analyses WHERE company_id = ? AND superseded = 0 AND state IN ('done','stopped_budget')", cid):
        old = {r['cond_id']: r['status'] for r in a['results'] or []}
        new = _match(a)
        diff = sum(1 for k, r in new.items() if old.get(k) != r['status'])
        if diff:
            changed += diff
            db.run("UPDATE drafts SET status = 'needs_rereview' WHERE analysis_id = ? AND status IN ('awaiting_approval','approved','blocked')", a['id'])
    if changed:
        db.audit(cid, L('النظام', 'System'), L('إعادة تقييم الشروط المرتبطة فقط', 'Re-assessed the related conditions only'), f'{ar(why)}: {changed}')
    return changed


# ------------------------------------------------------------------------------ steps: drafts
def dr_write(job):
    d = db.one('SELECT * FROM drafts WHERE id = ?', job['ref_id'])
    a = db.one('SELECT * FROM analyses WHERE id = ?', d['analysis_id'])
    db.update('drafts', 'id', d['id'], {'state': 'running'})
    t = db.one('SELECT * FROM tenders WHERE id = ?', a['tender_id'])
    u = ai.Usage()
    try:
        sections = W.write(company(a['company_id']), t, _conds(a), {r['cond_id']: r for r in a['results']}, docs_of(a['company_id']), d['lang'], u, d['id'])
    except ai.AIUnavailable as e:
        raise ai.AIError(L(f'{ar(str(e))} — كتابة المسودة تحتاج وكيل الكتابة', 'The agents are off — writing a draft needs the writing agent'), retriable=False)
    db.update('drafts', 'id', d['id'], {'sections': sections})
    n = sum(len(s['paragraphs']) for s in sections)
    return L(f'{len(sections)} أقسام، {n} فقرة', f'{len(sections)} sections, {n} paragraphs')


def dr_review(job):
    d = db.one('SELECT * FROM drafts WHERE id = ?', job['ref_id'])
    a = db.one('SELECT * FROM analyses WHERE id = ?', d['analysis_id'])
    t = db.one('SELECT * FROM tenders WHERE id = ?', a['tender_id'])
    c = company(a['company_id'])
    conds, docs, u = _conds(a), docs_of(c['id']), ai.Usage()
    facts = W.facts(docs)

    def check(sections):
        found = R.code_check(sections, docs, conds, t)
        try:
            found += R.ai_check(sections, facts, conds, c['id'], d['id'], u)
        except ai.AIUnavailable:
            pass
        return found

    sections = d['sections']
    issues = check(sections)
    log_ = [{**i, 'round': 1} for i in issues]
    corrections = 0
    if issues:
        corrections = 1                                                 # exactly one correction attempt
        sections = W.write(c, t, conds, {r['cond_id']: r for r in a['results']}, docs, d['lang'], u, d['id'], issues=issues, previous=sections)
        issues = check(sections)
        log_ += [{**i, 'round': 2} for i in issues]
        for i in issues:                                                # what is still wrong goes to the user, not to a third try
            if i['si'] is not None and i['si'] < len(sections) and i['pi'] < len(sections[i['si']]['paragraphs']):
                p = sections[i['si']]['paragraphs'][i['pi']]
                k = i['kind'].split('␞')
                p.update({'text': f'[للتأكيد من الشركة: {k[0]} — {ar(i["detail"])[:120]}]' if d['lang'] == 'ar' else f'[To confirm: {k[-1]}]',
                          'placeholder': True, 'handed_to_user': True, 'doc_refs': []})
        if issues:
            _task(a, None, 'confirm', L('مراجعة أجزاء من المسودة فشل تصحيحها آليًا', 'Review draft parts the automatic correction could not fix'),
                  L(f'{len(issues)} موضع في مسودة {d["lang"]}', f'{len(issues)} place(s) in the {d["lang"]} draft'), 'officer')
    db.update('drafts', 'id', d['id'], {'sections': sections, 'review': log_, 'corrections': corrections})
    if not log_:
        return L('لا أخطاء', 'No issues')
    if not issues:
        return L('صُحح في المحاولة الوحيدة', 'Fixed in the single correction')
    return L(f'{len(issues)} موضع أحيل للمستخدم بعد محاولة تصحيح واحدة', f'{len(issues)} place(s) handed to the user after one correction')


def dr_finalize(job):
    d = db.one('SELECT * FROM drafts WHERE id = ?', job['ref_id'])
    a = db.one('SELECT * FROM analyses WHERE id = ?', d['analysis_id'])
    conds = _conds(a)
    res = {r['cond_id']: r for r in a['results']}
    blockers = [c['id'] for c in conds if c.get('knockout') and res.get(c['id'], {}).get('status') in ('notmet', 'unproven', 'partial')]
    status = 'blocked' if blockers else 'awaiting_approval'
    db.update('drafts', 'id', d['id'], {'state': 'done', 'status': status, 'blockers': blockers})
    db.notify(a['company_id'], 'red' if blockers else 'info',
              L('المسودة غير جاهزة: شرط استبعادي غير محقق أو غير مثبت', 'The draft is not ready: a knock-out condition is not met or not proven') if blockers
              else L('المسودة جاهزة لاعتماد المعتمد', 'The draft is ready for approval'), f'draft/{d["id"]}')
    return L('الحزمة غير جاهزة (مانع استبعادي)', 'Not ready (knock-out blocker)') if blockers else L('بانتظار الاعتماد', 'Awaiting approval')


STEP = {'doc_extract': {'extract': doc_extract},
        'search': {'sources': search_sources, 'pages': search_pages, 'web': search_web, 'rank': search_rank},
        'analysis': {'booklet': an_booklet, 'conditions': an_conditions, 'match': an_match, 'suggest': an_suggest},
        'draft': {'write': dr_write, 'review': dr_review, 'finalize': dr_finalize}}
