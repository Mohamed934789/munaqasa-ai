"""File storage and text extraction (code, no AI): PDF text layer per page, DOCX paragraphs and tables. A PDF with
little or no text layer is a scan: it is sent to the model as a file instead (the model reads the page images)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

from .config import settings
from .i18n import L

ALLOWED = {'.pdf': 'application/pdf', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
           '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}
MAX_BYTES = 40 * 1024 * 1024
SCAN_CHARS_PER_PAGE = 60          # below this, a page is treated as an image


def safe_name(name: str) -> str:
    name = unicodedata.normalize('NFC', Path(name).name)
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', name).strip(' .') or 'file'
    return name[-120:]


def store(company_or_scope: str, file_id: str, filename: str, data: bytes) -> tuple[Path, str, str]:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise ValueError(L(f'صيغة غير مدعومة ({ext or "بلا امتداد"}). المدعوم: PDF وDOCX وصور PNG/JPG', f'Unsupported format ({ext or "no extension"}). Use PDF, DOCX, PNG or JPG'))
    if len(data) > MAX_BYTES:
        raise ValueError(L('الملف أكبر من 40 ميجابايت', 'The file is larger than 40 MB'))
    if ext == '.pdf' and not data.startswith(b'%PDF'):
        raise ValueError(L('الملف لا يبدو PDF صالحًا', 'The file is not a valid PDF'))
    folder = settings.data_dir / 'files' / company_or_scope
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{file_id}_{safe_name(filename)}'
    path.write_bytes(data)
    return path, ALLOWED[ext], hashlib.sha256(data).hexdigest()


def extract_pages(path: Path, mime: str) -> list[str]:
    """Text per page (PDF) or one 'page' for DOCX; [] for images."""
    if mime == 'application/pdf':
        from pypdf import PdfReader
        try:
            reader = PdfReader(str(path))
            return [(p.extract_text() or '').strip() for p in reader.pages]
        except Exception:                       # broken or encrypted PDF: let the model try the file itself
            return []
    if mime.endswith('wordprocessingml.document'):
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for t in d.tables:
            for row in t.rows:
                parts.append(' | '.join(c.text.strip() for c in row.cells))
        return ['\n'.join(parts)]
    return []


def is_scan(pages: list[str]) -> bool:
    if not pages:
        return True
    return sum(len(p) for p in pages) / len(pages) < SCAN_CHARS_PER_PAGE


def pages_as_text(pages: list[str], limit_chars: int = 240_000) -> tuple[str, int]:
    """Page-marked text for the model, cut at a character limit; returns (text, pages included)."""
    out, total = [], 0
    for i, p in enumerate(pages, 1):
        block = f'\n=== صفحة {i} ===\n{p}'
        if total + len(block) > limit_chars and out:
            return ''.join(out), i - 1
        out.append(block)
        total += len(block)
    return ''.join(out), len(pages)


_AR = str.maketrans('أإآىة', 'اااىه')


def norm(s: str) -> str:
    s = unicodedata.normalize('NFKC', s or '').translate(_AR)
    s = re.sub(r'[ً-ْـ]', '', s)            # harakat and tatweel
    return re.sub(r'\s+', ' ', s).strip().lower()


def quote_found(quote: str, page_text: str) -> bool:
    """Is the model's quoted condition really on that page? Compared loosely (spacing, alef forms, tatweel)."""
    qn, pn = norm(quote), norm(page_text)
    if not qn or not pn:
        return False
    if qn in pn:
        return True
    words = [w for w in qn.split() if len(w) > 2]
    if not words:
        return False
    hit = sum(1 for w in words if w in pn)
    return hit / len(words) >= 0.8
