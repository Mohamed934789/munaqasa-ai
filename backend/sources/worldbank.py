"""Real source: the World Bank's official procurement-notices API, filtered to projects in Egypt. These are tenders
financed by the World Bank and run by Egyptian authorities (ministries, utilities, governorates). The API is public
and documented; no key is needed. Only notices that invite bids or interest and are still open are kept."""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta

from ..i18n import L

NAME = L('البنك الدولي — مشروعات في مصر', 'World Bank — projects in Egypt')
KEY = 'worldbank'
HOME = 'https://projects.worldbank.org/en/projects-operations/procurement'
API = 'https://search.worldbank.org/api/v2/procnotices'
PARAMS = {'format': 'json', 'rows': 200, 'srt': 'submission_date', 'order': 'desc', 'project_ctry_code_exact': 'EG'}
INVITES = {'Invitation for Bids', 'Request for Expression of Interest', 'Invitation for Prequalification', 'Specific Procurement Notice',
           'Request for Bids', 'Request for Proposals'}
FRESH_DAYS = 45          # a notice without a printed deadline is kept this long after publication


def _d(s: str | None) -> str | None:
    if not s:
        return None
    for fmt in ('%Y-%m-%dT%H:%M:%SZ', '%d-%b-%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(s[:20] if 'T' in s else s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _text(h: str | None, n: int = 600) -> str:
    t = re.sub(r'<[^>]+>', ' ', html.unescape(h or ''))
    return re.sub(r'\s+', ' ', t).strip()[:n]


def parse(data: dict, today: str | None = None) -> list[dict]:
    today = today or date.today().isoformat()
    oldest = (date.fromisoformat(today) - timedelta(days=FRESH_DAYS)).isoformat()
    items = data.get('procnotices') or []
    items = list(items.values()) if isinstance(items, dict) else items
    out = []
    for x in items:
        if x.get('notice_type') not in INVITES or x.get('notice_status', 'Published') != 'Published':
            continue
        deadline = _d(x.get('submission_deadline_date'))
        published = _d(x.get('noticedate'))
        if deadline and deadline < today:
            continue
        if not deadline and (not published or published < oldest):
            continue
        title = (x.get('bid_description') or x.get('project_name') or '').strip()
        if not title:
            continue
        kind = 'eoi' if 'Interest' in x['notice_type'] else 'tender'
        out.append({
            'source': KEY, 'source_url': f'https://projects.worldbank.org/en/projects-operations/procurement-detail/{x["id"]}',
            'title': title, 'authority': x.get('contact_organization') or x.get('project_name') or 'World Bank project',
            'kind': kind, 'ref_no': x.get('bid_reference_no') or x['id'], 'lang': 'en',
            'summary': f'{x.get("notice_type")} · {x.get("procurement_method_name") or ""} · Project: {x.get("project_name") or ""}. {_text(x.get("notice_text"))}',
            'published': published, 'deadline': deadline, 'booklet_url': None, 'region': None,
        })
    return out


def fetch(client) -> list[dict]:
    r = client.get(API, params=PARAMS, timeout=60)
    r.raise_for_status()
    return parse(r.json())
