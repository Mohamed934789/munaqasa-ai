"""Agent 4 — review. Two layers:
1. code checks (always): every cited document exists, is confirmed and belongs to the company; every number in a
   paragraph appears in the documents it cites (or the tender/condition text); every mandatory condition is covered;
2. the model reviews for contradictions and claims beyond the evidence.
The orchestrator allows ONE correction by the writer; what remains is replaced by a «للتأكيد» placeholder for the user."""
from __future__ import annotations

import re

from .. import ai
from ..i18n import L

KINDS = {'unsupported_claim': L('ادعاء بلا دليل', 'Unsupported claim'), 'contradiction': L('تناقض', 'Contradiction'),
         'wrong_number': L('رقم مخالف للمستندات', 'Number differs from documents'), 'invented_experience': L('خبرة مخترعة', 'Invented experience'),
         'missing_condition': L('شرط غير مغطى', 'Condition not covered'), 'other': L('ملاحظة', 'Other')}

SCHEMA = ai.strict({'issues': {'type': 'array', 'items': ai.strict({
    'section_index': {'type': 'integer'}, 'paragraph_index': {'type': 'integer'},
    'kind': {'type': 'string', 'enum': ['unsupported_claim', 'contradiction', 'wrong_number', 'invented_experience', 'missing_condition', 'other']},
    'detail': {'type': 'string'}})}})
INSTR = """You review a technical offer draft against the company's confirmed facts and the booklet conditions. Report every
paragraph that claims something the facts do not support, contradicts a fact or another paragraph, states a number that
differs from the facts, or invents experience. Placeholders («[للتأكيد…]») are correct and must not be reported.
Write detail in Arabic. If everything is supported, return an empty list."""

NUM = re.compile(r'\d[\d,٬.]*')
COND_ID = re.compile(r'(?<![A-Za-z])C\d+(?!\d)')     # a condition id such as C37 is a reference, not a figure
AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def _nums(s: str) -> set[str]:
    out = set()
    for m in NUM.findall(str(s).translate(AR_DIGITS)):
        v = m.replace(',', '').replace('٬', '').rstrip('.')
        if v.endswith('.0'):
            v = v[:-2]
        if v and len(v.replace('.', '')) >= 2:
            out.add(v)
    return out


def code_check(sections: list[dict], docs: list[dict], conditions: list[dict], tender: dict) -> list[dict]:
    by_id = {d['id']: d for d in docs}
    issues = []
    covered = set()
    allowed_nums = _nums(tender.get('title', '')) | _nums(tender.get('ref_no') or '') | _nums(tender.get('deadline') or '')
    for c in conditions:
        allowed_nums |= _nums(c['text']) | {str(c.get('page'))}
    for si, s in enumerate(sections):
        for pi, p in enumerate(s['paragraphs']):
            covered |= set(p['cond_refs'])
            if p['placeholder']:
                continue
            where = f'{s["title"]} / §{pi + 1}'
            src = set()
            for ref in p['doc_refs']:
                d = by_id.get(ref)
                if not d or d['status'] != 'confirmed' or d['deleted'] or d['entity'] != 'company' or d['never_send']:
                    issues.append({'si': si, 'pi': pi, 'where': where, 'kind': L('مرجع غير صالح', 'Invalid reference'), 'detail': L(f'المستند {ref} غير موجود أو غير مؤكد أو لا يخص الشركة', f'Document {ref} is missing, unconfirmed or not the company’s')})
                    continue
                src |= _nums(' '.join(str(v) for v in (d.get('fields') or {}).values())) | _nums(d['title'])
            for n in _nums(COND_ID.sub(' ', p['text'])) - src - allowed_nums:
                issues.append({'si': si, 'pi': pi, 'where': where, 'kind': L('رقم غير موجود في المستندات المستشهد بها', 'Number not found in the cited documents'), 'detail': n})
    for c in conditions:
        if c.get('mandatory') and c['id'] not in covered:
            issues.append({'si': None, 'pi': None, 'where': c['id'], 'kind': L('شرط إلزامي غير مغطى', 'Mandatory condition not covered'), 'detail': c['text'][:120]})
    return issues


def ai_check(sections: list[dict], facts: str, conditions: list[dict], company_id: str, ref: str, usage: ai.Usage) -> list[dict]:
    body = '\n'.join(f'[{si}.{pi}] {p["text"]} (refs {p["doc_refs"]})' for si, s in enumerate(sections) for pi, p in enumerate(s['paragraphs']))
    text = f'الحقائق المؤكدة:\n{facts}\n\nالشروط:\n' + '\n'.join(f'- {c["id"]}: {c["text"]}' for c in conditions) + f'\n\nالمسودة:\n{body}'
    out = ai.call('review', 'review_draft', INSTR, [ai.text_part(text)], SCHEMA, company_id=company_id, ref=ref, usage=usage,
                  input_summary=f'{sum(len(s["paragraphs"]) for s in sections)} فقرة')
    res = []
    for i in out['issues']:
        si, pi = i['section_index'], i['paragraph_index']
        if 0 <= si < len(sections) and 0 <= pi < len(sections[si]['paragraphs']) and not sections[si]['paragraphs'][pi]['placeholder']:
            res.append({'si': si, 'pi': pi, 'where': f'{sections[si]["title"]} / §{pi + 1}', 'kind': KINDS.get(i['kind'], i['kind']), 'detail': i['detail']})
    return res
