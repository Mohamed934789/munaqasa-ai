"""Real source: the public tenders page of the Suez Canal Economic Zone (sczone.eg/ar/tenders/). Each entry has a
title, the terms (deadline, booklet price, guarantee) and a public link to the conditions booklet (PDF).
The page is read as a normal visitor would read it; nothing behind a sign-in or a payment is touched. A booklet being
downloadable does not mean the official purchase step is done — the app says so wherever the booklet is used."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from ..i18n import L

NAME = L('المنطقة الاقتصادية لقناة السويس', 'Suez Canal Economic Zone')
KEY = 'sczone'
HOME = 'https://sczone.eg'
URL = 'https://sczone.eg/ar/tenders/'
AUTHORITY = 'الهيئة العامة للمنطقة الاقتصادية لقناة السويس'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36')
HEADERS = {'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8', 'Accept-Language': 'ar,en;q=0.8'}

_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def _date(s: str) -> str | None:
    m = re.search(r'(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})', s.translate(_DIGITS))
    if not m:
        return None
    d, mo, y = (int(x) for x in m.groups())
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return f'{y:04d}-{mo:02d}-{d:02d}'


def _after(label_re: str, text: str) -> str | None:
    m = re.search(label_re + r'[^\d٠-٩]{0,12}([\d٠-٩][\d٠-٩,.]*)', text)
    return m.group(1).translate(_DIGITS) if m else None


def kind_of(title: str) -> str:
    title = title.replace('\u0640', '')            # tatweel: «ممارســـة» → «ممارسة»
    if 'مزايدة' in title:
        return 'auction'          # the authority SELLS something: not a procurement opportunity
    if 'ممارسة' in title:
        return 'practice'
    if 'مناقصة' in title:
        return 'tender'
    return 'other'


def parse(html: str) -> list[dict]:
    soup = BeautifulSoup(html, 'html.parser')
    out = []
    for h3 in soup.select('h3.consulting-custom-title'):
        title = h3.get_text(' ', strip=True)
        row = h3.find_parent('div', class_='vc_row')
        if not row or not title:
            continue
        paras = [p.get_text(' ', strip=True) for p in row.select('.wpb_text_column p')]
        body = '\n'.join(paras)
        link = next((a['href'] for a in row.select('a[href]') if a['href'].lower().split('?')[0].endswith('.pdf')), None)
        h4 = row.select_one('h4.consulting-custom-title')
        published = _date(h4.get_text(' ', strip=True).replace('-', '/')) if h4 else None
        dl = re.search(r'(?:غايته|أقصاه|اقصاه|موعد\s+أقصاه)[^\d٠-٩]{0,10}([\d٠-٩]{1,2}\s*/\s*[\d٠-٩]{1,2}\s*/\s*[\d٠-٩]{4})', body)
        clean = title.replace('\u0640', '')
        ref = re.search(r'رقم\s*\(?\s*\)?\s*([\d٠-٩]+)\s*\)?\s*(?:(?:لسن[ةه]|لعام)\s*)?([\d٠-٩]{4}\s*/\s*[\d٠-٩]{4})', clean)
        out.append({
            'source': 'sczone', 'source_url': URL, 'title': title, 'authority': AUTHORITY, 'kind': kind_of(title),
            'ref_no': (f'SCZ-{ref.group(1)}-{ref.group(2)}'.translate(_DIGITS).replace(' ', '') + f'-{kind_of(title)}') if ref else None,
            'summary': body[:1500], 'published': published, 'deadline': _date(dl.group(1)) if dl else None,
            'booklet_price': _after(r'قيمة\s+كراسة\s+الشروط', body), 'guarantee': _after(r'(?:التأمين|تأمين)\s+(?:الابتدائي|المؤقت|الأولي|الاولي)', body),
            'booklet_url': link if link and urlparse(link).netloc.endswith('sczone.eg') else None, 'region': 'canal', 'lang': 'ar',
        })
    return out


def fetch(client) -> list[dict]:
    r = client.get(URL, headers=HEADERS, timeout=30, follow_redirects=True)
    r.raise_for_status()
    items = parse(r.text)
    if not items:
        raise RuntimeError('تغير شكل صفحة المناقصات: لم يُعثر على أي إعلان (يحتاج تحديث القارئ)')
    return items
