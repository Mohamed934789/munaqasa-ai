"""Agent 3 — proposal writing. Writes the technical offer draft from CONFIRMED company facts and the analysis only.
Each paragraph lists the document ids and condition ids it relies on; anything not proven becomes a «للتأكيد» placeholder.
Prices, financial commitments and signatures are never written."""
from __future__ import annotations

from .. import ai
from ..i18n import ar
from ..rules import DOC_TYPES, STATUS

PARA = ai.strict({'text': {'type': 'string'}, 'doc_refs': {'type': 'array', 'items': {'type': 'string'}},
                  'cond_refs': {'type': 'array', 'items': {'type': 'string'}}, 'placeholder': {'type': 'boolean'}})
SCHEMA = ai.strict({'sections': {'type': 'array', 'items': ai.strict({'title': {'type': 'string'}, 'paragraphs': {'type': 'array', 'items': PARA}})}})
INSTR = """You write the TECHNICAL offer draft of an Egyptian company for a public tender, in the requested language.
Hard rules:
- Use ONLY the confirmed company facts and the condition statuses given. Every factual sentence lists the ids of the
  documents it uses in doc_refs and the condition ids it answers in cond_refs.
- Never invent experience, numbers, staff, equipment, certificates, prices or commitments. If a needed fact is missing
  or a condition is not «met», write a placeholder paragraph: placeholder=true and text like «[للتأكيد: …]» /
  «[To confirm: …]» saying exactly what the company must supply.
- Copy numbers exactly as they appear in the facts. No financial offer, no prices, no signatures.
- Sections: executive summary; company profile and track record; compliance with the booklet (one paragraph per
  condition, in booklet order, citing its page); method and schedule; warranty and support; exceptions and assumptions.
- If review issues are given, rewrite ONLY to fix them."""


def facts(docs: list[dict]) -> str:
    return '\n'.join(f'- {d["id"]}: [{ar(DOC_TYPES.get(d["type"], d["type"]))}] {d["title"]} — {d.get("fields") or {}}'
                     for d in docs if d['status'] == 'confirmed' and not d['deleted'] and not d['never_send'] and d['entity'] == 'company')


def write(company: dict, tender: dict, conditions: list[dict], results: dict, docs: list[dict], lang: str, usage: ai.Usage,
          ref: str, issues: list[dict] | None = None, previous: list | None = None) -> list[dict]:
    conds = '\n'.join(f'- {c["id"]} (ص {c.get("page")}{", استبعادي" if c.get("knockout") else ""}): {c["text"]} → الحالة: '
                      f'{ar(STATUS.get(results.get(c["id"], {}).get("status"), "—"))}; الدليل: {results.get(c["id"], {}).get("evidence") or []}'
                      for c in conditions)
    text = (f'اللغة المطلوبة: {"العربية" if lang == "ar" else "English"}\nالشركة: {company["legal_name"]}\n'
            f'المناقصة: {tender["title"]} — {tender.get("authority") or ""} — رقم {tender.get("ref_no") or "—"}\n\n'
            f'حقائق الشركة المؤكدة (يُسمح باستخدامها فقط):\n{facts(docs) or "لا شيء"}\n\nالشروط وحالاتها:\n{conds}')
    if issues:
        text += '\n\nمسودة سابقة:\n' + str(previous)[:20000] + '\n\nأخطاء المراجعة المطلوب إصلاحها:\n' + '\n'.join(f'- {i["where"]}: {ar(i["kind"])} — {ar(i["detail"])}' for i in issues)
    out = ai.call('writer', 'correct_draft' if issues else 'write_draft', INSTR, [ai.text_part(text)], SCHEMA, company_id=company['id'],
                  ref=ref, usage=usage, input_summary=f'{tender["title"][:80]} ({lang}){" — تصحيح" if issues else ""}')
    return out['sections']
