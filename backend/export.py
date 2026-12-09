"""Exports: the draft as a real Word file (.docx, right-to-left for Arabic) — internal copy with references and the
compliance matrix, or the submitted copy without them — and the compliance matrix as CSV (Excel opens it in Arabic)."""
from __future__ import annotations

import csv
import io
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from .i18n import pick
from .rules import STATUS

REF = re.compile(r'\s*\[(?:K|R)-[^\]]+\]')


def _rtl(p, rtl: bool):
    if rtl:
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        ppr = p._p.get_or_add_pPr()
        b = OxmlElement('w:bidi')
        ppr.append(b)
        for r in p.runs:
            rpr = r._r.get_or_add_rPr()
            rt = OxmlElement('w:rtl')
            rpr.append(rt)


def _para(doc, text, rtl, *, bold=False, size=None, color=None, highlight=False, style=None):
    p = doc.add_paragraph(style=style)
    run = p.add_run(text)
    run.bold = bold
    if size:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor(*color)
    if highlight:
        from docx.enum.text import WD_COLOR_INDEX
        run.font.highlight_color = WD_COLOR_INDEX.YELLOW
    run.font.name = 'Arial'
    run._r.get_or_add_rPr().get_or_add_rFonts().set(qn('w:cs'), 'Arial')
    _rtl(p, rtl)
    return p


def draft_docx(draft: dict, company: dict, tender: dict, analysis: dict, docs: dict, kind: str) -> bytes:
    rtl = draft['lang'] == 'ar'
    d = Document()
    _para(d, ('نسخة داخلية — تحتوي مراجع العمل' if kind == 'internal' else 'النسخة المقدمة') if rtl else
          ('Internal copy — contains working references' if kind == 'internal' else 'Submitted copy'), rtl, size=9, color=(160, 0, 0))
    _para(d, f'{company["legal_name"]} — {tender["title"]}', rtl, bold=True, size=16)
    _para(d, f'{tender.get("authority") or ""} · {tender.get("ref_no") or ""}', rtl, size=10, color=(90, 90, 90))
    for s in draft['sections']:
        _para(d, s['title'], rtl, bold=True, size=13)
        for p in s['paragraphs']:
            text = p['text']
            if kind == 'internal' and p.get('doc_refs'):
                text += ' ' + ' '.join(f'[K-{x[-6:]}]' for x in p['doc_refs'])
            if kind == 'internal' and p.get('cond_refs'):
                text += ' ' + ' '.join(f'[R-{x}]' for x in p['cond_refs'])
            if kind == 'final':
                text = REF.sub('', text)
            _para(d, text, rtl, highlight=p.get('placeholder', False))
    if kind == 'internal':
        _para(d, 'ملحق داخلي: مصفوفة الامتثال' if rtl else 'Internal annex: compliance matrix', rtl, bold=True, size=13)
        res = {r['cond_id']: r for r in analysis.get('results') or []}
        conds = analysis.get('conds') or []
        tbl = d.add_table(rows=1, cols=5)
        tbl.style = 'Table Grid'
        heads = ['#', 'الشرط', 'ص', 'الحالة', 'الدليل / السبب'] if rtl else ['#', 'Condition', 'p.', 'Status', 'Evidence / reason']
        for i, h in enumerate(heads):
            tbl.rows[0].cells[i].text = h
        for c in conds:
            r = res.get(c['id'], {})
            row = tbl.add_row().cells
            row[0].text, row[1].text, row[2].text = c['id'] + (' ★' if c.get('knockout') else ''), c['text'], str(c.get('page') or '')
            lg = draft['lang']
            row[3].text = pick(STATUS.get(r.get('status'), '—'), lg)
            row[4].text = '، '.join(docs[x]['title'] for x in r.get('evidence', []) if x in docs) + (' — ' if r.get('evidence') else '') + (pick(r.get('reason'), lg) or '')
        if rtl:
            tbl_pr = tbl._tbl.tblPr
            bv = OxmlElement('w:bidiVisual')
            tbl_pr.append(bv)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def matrix_csv(analysis: dict, docs: dict, lang: str = 'ar') -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['id', 'الشرط', 'الصفحة', 'البند', 'استبعادي', 'الحالة', 'الدليل', 'السبب', 'الإجراء'] if lang == 'ar' else
               ['id', 'Condition', 'Page', 'Clause', 'Knock-out', 'Status', 'Evidence', 'Reason', 'Action'])
    res = {r['cond_id']: r for r in analysis.get('results') or []}
    for c in analysis.get('conds') or []:
        r = res.get(c['id'], {})
        w.writerow([c['id'], c['text'], c.get('page'), c.get('section') or '', ('نعم' if lang == 'ar' else 'yes') if c.get('knockout') else '', pick(STATUS.get(r.get('status'), ''), lang),
                    ' | '.join(docs[x]['title'] for x in r.get('evidence', []) if x in docs), pick(r.get('reason', ''), lang), pick(r.get('action') or '', lang)])
    return ('﻿' + buf.getvalue()).encode('utf-8')
