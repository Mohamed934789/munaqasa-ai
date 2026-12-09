"""Agent 1 — search & shortlisting. Three jobs:
1. (pages) read an official tender page that changed and list the tenders on it — code keeps only tenders whose title
   is on the page and links that are on the page;
2. (web) web-search the official domains in .env for open tenders matching a company's activity, and report official
   pages that list tenders so they join the watch list — results off the allowed domains are dropped by code;
3. (rank) score open tenders for one company from its confirmed documents, with reasons in Arabic and English.
No eligibility is claimed here: the booklet decides that later."""
from __future__ import annotations

from urllib.parse import urlparse

from .. import ai, files
from ..config import settings
from ..i18n import L, ar
from ..rules import DOC_TYPES, SECTORS

# ------------------------------------------------------------------ 1. read an official tender page
PAGE_SCHEMA = ai.strict({'tenders': {'type': 'array', 'items': ai.strict({
    'title': {'type': 'string'}, 'authority': {'type': ['string', 'null']},
    'kind': {'type': 'string', 'enum': ['tender', 'practice', 'eoi', 'auction', 'other']},
    'ref_no': {'type': ['string', 'null']}, 'deadline': {'type': ['string', 'null']}, 'published': {'type': ['string', 'null']},
    'booklet_price': {'type': ['string', 'null']}, 'guarantee': {'type': ['string', 'null']},
    'link': {'type': ['integer', 'null']}, 'booklet_link': {'type': ['integer', 'null']}, 'summary': {'type': 'string'}})}})
PAGE_INSTR = """The text is an official Egyptian government web page that lists public tenders, practices or auctions.
List EVERY announcement on it:
- title: copied VERBATIM from the page (the subject of the tender, as written), not rewritten;
- kind: tender (مناقصة), practice (ممارسة), eoi (طلب إبداء اهتمام), auction (مزايدة/مزاد — the authority sells or rents), other;
- authority: the body that issues it, as written; ref_no as written;
- deadline: the date offers are due / technical envelopes open (جلسة فتح المظاريف / آخر موعد), as YYYY-MM-DD; published likewise;
- booklet_price and guarantee (التأمين الابتدائي/المؤقت) as written;
- link / booklet_link: the number N of the marker «[LN]» next to the announcement (its detail page / its PDF), or null.
Never invent an announcement, a date or a link. Skip menus, news and job posts. Write summary in Arabic (one sentence)."""


def read_page(page: dict, text: str, links: list[str], usage: ai.Usage) -> list[dict]:
    out = ai.call('search', 'read_tender_page', PAGE_INSTR, [ai.text_part(f'الصفحة: {ar(page["name"])} — {page["url"]}\n\n{text}')], PAGE_SCHEMA,
                  model=settings.fast_model, usage=usage, input_summary=f'{page["url"]} ({len(text):,} حرف)')
    host = urlparse(page['url']).netloc.lower()
    kept = []
    for t in out['tenders']:
        if len(t['title']) < 12 or not files.quote_found(t['title'][:160], text):
            continue                                              # code guard: the title must really be on the page
        link = links[t['link']] if isinstance(t['link'], int) and 0 <= t['link'] < len(links) else None
        bl = links[t['booklet_link']] if isinstance(t['booklet_link'], int) and 0 <= t['booklet_link'] < len(links) else None
        if bl and not (bl.lower().split('?')[0].endswith('.pdf') and allowed(bl)):
            bl = None
        kept.append({'source': f'page:{host}', 'source_url': link if link and allowed(link) else page['url'], 'title': t['title'].strip(),
                     'authority': t.get('authority') or ar(page['name']), 'kind': t['kind'], 'ref_no': t.get('ref_no'), 'lang': 'ar',
                     'deadline': t.get('deadline'), 'published': t.get('published'), 'booklet_price': t.get('booklet_price'),
                     'guarantee': t.get('guarantee'), 'booklet_url': bl, 'summary': t.get('summary') or ''})
    return kept


# ------------------------------------------------------------------ 2. web search
WEB_SCHEMA = ai.strict({'tenders': {'type': 'array', 'items': ai.strict({
    'title': {'type': 'string'}, 'authority': {'type': 'string'}, 'url': {'type': 'string'}, 'booklet_url': {'type': ['string', 'null']},
    'ref_no': {'type': ['string', 'null']}, 'deadline': {'type': ['string', 'null']}, 'published': {'type': ['string', 'null']},
    'summary': {'type': 'string'}, 'why_relevant': {'type': 'string'}})},
    'listing_pages': {'type': 'array', 'items': ai.strict({'url': {'type': 'string'}, 'authority': {'type': 'string'}})},
    'queries_used': {'type': 'array', 'items': {'type': 'string'}}})
WEB_INSTR = """You search the web for CURRENT, OPEN Egyptian public tenders (مناقصات / ممارسات / طلبات إبداء اهتمام) that
match a company's activity. Use only the official sites the search tool allows.
Search broadly — at least 8 different Arabic queries: the activity and its synonyms, the kinds of buyers that need it
(ministries, governorates, hospitals and health directorates, universities, utilities and electricity companies, ports,
new cities, state companies), and phrases such as «تعلن … عن طرح مناقصة عامة», «ممارسة عامة», «كراسة الشروط».
Return only announcements you actually saw on a page: page URL, authority, title as written, submission deadline
(YYYY-MM-DD) if shown, booklet URL if linked, a short Arabic summary and why it fits. Skip auctions (the authority
sells), closed tenders and anything you are not sure is a real announcement. Never invent.
Also return listing_pages: official pages you saw that LIST several tenders of one authority (its tenders section),
so they can be watched in future."""


def company_brief(company: dict, docs: list[dict]) -> str:
    lines = [f'الشركة: {company["legal_name"]}', f'القطاعات: {", ".join(ar(SECTORS.get(s, s)) for s in company.get("sectors") or [])}',
             f'القدرات المعلنة: {", ".join(company.get("capabilities") or []) or "—"}',
             f'المناطق: {", ".join(company.get("regions") or []) or "—"}']
    for d in docs:
        if d['status'] != 'confirmed' or d['deleted'] or d['never_send']:
            continue
        x = d.get('extracted') or {}
        extra = '؛ '.join(filter(None, [', '.join(x.get('activities') or [])[:300], (x.get('summary') or '')[:200]]))
        lines.append(f'- مستند مؤكد [{ar(DOC_TYPES.get(d["type"], d["type"]))}] {d["title"]}: {d.get("fields") or {}} {extra}')
    return '\n'.join(lines)


def allowed(url: str | None) -> bool:
    if not url:
        return False
    host = urlparse(url).netloc.lower().split(':')[0]
    return any(host == d or host.endswith('.' + d) for d in settings.web_domains)


def web_find(company: dict, brief: str, usage: ai.Usage) -> tuple[list[dict], list[dict]]:
    tools = [{'type': 'web_search', 'filters': {'allowed_domains': settings.web_domains}, 'search_context_size': 'medium',
              'user_location': {'type': 'approximate', 'country': 'EG'}}]
    out = ai.call('search', 'web_search_tenders', WEB_INSTR, [ai.text_part(brief)], WEB_SCHEMA, company_id=company['id'], tools=tools,
                  usage=usage, input_summary=f'بحث ويب في: {", ".join(settings.web_domains)}')
    kept = []
    for t in out['tenders']:
        if not allowed(t['url']):
            continue                                       # code guard: only the allowed official domains
        if t.get('booklet_url') and not allowed(t['booklet_url']):
            t['booklet_url'] = None
        kept.append(t)
    pages = [p for p in out.get('listing_pages') or [] if allowed(p['url'])]
    return kept, pages


# ------------------------------------------------------------------ 3. rank for one company
RANK_SCHEMA = ai.strict({'ranking': {'type': 'array', 'items': ai.strict({
    'tender_id': {'type': 'string'}, 'relevance': {'type': 'integer'}, 'sector': {'type': 'string', 'enum': list(SECTORS)},
    'reasons_ar': {'type': 'array', 'items': {'type': 'string'}}, 'reasons_en': {'type': 'array', 'items': {'type': 'string'}}})}})
RANK_INSTR = """Rate how well each tender matches the company's PROVEN activity (0–100), from the company profile and its
confirmed documents only. 80+ = the company clearly does exactly this work; 50–79 = related work; below 30 = unrelated.
Give 1–3 short reasons per tender in Arabic (reasons_ar) and the same reasons in English (reasons_en), citing what in the
company's documents or profile matches or does not. This is a first screen of activity fit only — do NOT judge
eligibility (the booklet decides that later)."""


def rank(company: dict, brief: str, tenders: list[dict], usage: ai.Usage) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for i in range(0, len(tenders), 40):                    # batches keep each call small
        batch = tenders[i:i + 40]
        listing = '\n'.join(f'- {t["id"]}: {t["title"]} — {t.get("authority") or ""} — {(t.get("summary") or "")[:300]}' for t in batch)
        out = ai.call('search', 'rank_tenders', RANK_INSTR, [ai.text_part(brief + '\n\nالمناقصات:\n' + listing)], RANK_SCHEMA,
                      company_id=company['id'], model=settings.fast_model, usage=usage, input_summary=f'ترتيب {len(batch)} مناقصة')
        ids = {t['id'] for t in batch}
        for r in out['ranking']:
            if r['tender_id'] in ids:
                ra, re_ = r['reasons_ar'][:3], r['reasons_en'][:3]
                reasons = [L(a, re_[k] if k < len(re_) else a) for k, a in enumerate(ra)]
                result[r['tender_id']] = {'score': max(0, min(100, r['relevance'])), 'reasons': reasons, 'sector': r['sector']}
    return result
