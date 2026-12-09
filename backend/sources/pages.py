"""Watched pages: the tender pages that Egyptian authorities publish on their own official sites (ministries,
governorates, state companies). There is no common API, so the code reads each page as a visitor would, only when
robots.txt allows it, and sends it to the search agent only when its text changed since the last visit. The agent
lists the tenders it sees; code keeps only those whose title is actually on the page, and only links from the page.
The list starts with the seeds below and grows: when web search finds another official tender page it is added."""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from .. import db
from ..i18n import L

NAME = L('صفحات مناقصات الجهات الحكومية', 'Government tender pages')
SEEDS = [
    ('http://moee.gov.eg/test_new/tender_new.aspx', L('وزارة الكهرباء والطاقة المتجددة', 'Ministry of Electricity'), 'moee.gov.eg'),
    ('https://ncedc.gov.eg/Home/Tenders', L('شركة شمال القاهرة لتوزيع الكهرباء', 'North Cairo Electricity Distribution'), 'ncedc.gov.eg'),
    ('http://www.monofeya.gov.eg/citizens/ataeat%20wmnakasat/Lists/List/AllItems.aspx', L('محافظة المنوفية', 'Monufia Governorate'), 'monofeya.gov.eg'),
    ('https://cairo.gov.eg/ar/governorate-services/tenders/', L('محافظة القاهرة', 'Cairo Governorate'), 'cairo.gov.eg'),
    ('http://www.alexandria.gov.eg/Lists/List7/AllItems.aspx', L('محافظة الإسكندرية', 'Alexandria Governorate'), 'alexandria.gov.eg'),
]
# An honest agent name (robots.txt rules are checked against it). No Accept header: some government servers hang on
# browser-style Accept lists (moee.gov.eg never answers one), while they answer this plain request at once.
HEADERS = {'User-Agent': 'TenderIntelligenceEgypt/1.0 (public tender monitoring; respects robots.txt)', 'Accept-Language': 'ar,en;q=0.8'}
MAX_CHARS = 30_000
MAX_LINKS = 250
_robots: dict[str, RobotFileParser | None] = {}


def seed() -> None:
    for url, name, _ in SEEDS:
        if not db.one('SELECT id FROM watch_pages WHERE url = ?', url):
            db.insert('watch_pages', {'id': db.new_id('wp'), 'url': url, 'name': name, 'authority': name, 'added_by': 'seed', 'enabled': 1,
                                      'found': 0, 'created_at': db.now()})


STRUCTURED_HOSTS = ('sczone.eg', 'worldbank.org')       # already read by their own source modules


def _key(url: str) -> str:
    u = urlparse(url.strip())
    host = u.netloc.lower().removeprefix('www.')
    return f'{host}{u.path.rstrip("/").lower()}?{u.query}'


def structured(host: str) -> bool:
    host = host.lower().split(':')[0]
    return any(host == h or host.endswith('.' + h) for h in STRUCTURED_HOSTS)


def add(url: str, name: str, added_by: str) -> bool:
    if structured(urlparse(url).netloc):
        return False
    if any(_key(p['url']) == _key(url) for p in db.q('SELECT url FROM watch_pages')):
        return False
    db.insert('watch_pages', {'id': db.new_id('wp'), 'url': url, 'name': name[:120], 'authority': name[:120], 'added_by': added_by, 'enabled': 1,
                              'found': 0, 'created_at': db.now()})
    return True


def robots_allows(client, url: str) -> bool:
    host = f'{urlparse(url).scheme}://{urlparse(url).netloc}'
    if host not in _robots:
        rp = RobotFileParser()
        try:
            r = client.get(host + '/robots.txt', timeout=httpx.Timeout(10, connect=6), headers=HEADERS)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            _robots[host] = rp
        except Exception:
            _robots[host] = None                       # unreachable robots.txt: treated as no rules, like browsers do
    rp = _robots[host]
    return rp is None or rp.can_fetch(HEADERS['User-Agent'], url)


def page_text(html: str, base: str) -> tuple[str, list[str]]:
    """Visible text with numbered links: «[L12] عنوان» marks where link 12 sits, so the agent can point to it by number."""
    s = BeautifulSoup(html, 'html.parser')
    for x in s(['script', 'style', 'noscript', 'svg', 'nav', 'header', 'footer', 'select', 'button']):
        x.decompose()
    links: list[str] = []
    for a in s.find_all('a', href=True):
        href = urljoin(base, a['href'].strip())
        if not href.startswith('http') or len(links) >= MAX_LINKS:
            continue
        links.append(href)
        a.insert_before(f' [L{len(links) - 1}] ')
    text = re.sub(r'\n\s*\n+', '\n', s.get_text('\n', strip=True))
    return text[:MAX_CHARS], links


def fetch(client, url: str) -> tuple[str, list[str], str]:
    if not robots_allows(client, url):
        raise PermissionError(L('robots.txt لا يسمح بقراءة هذه الصفحة', 'robots.txt does not allow reading this page'))
    r = client.get(url, timeout=httpx.Timeout(30, connect=8), headers=HEADERS, follow_redirects=True)
    r.raise_for_status()
    r.encoding = r.encoding or 'utf-8'
    text, links = page_text(r.text, str(r.url))
    return text, links, hashlib.sha256(text.encode()).hexdigest()
