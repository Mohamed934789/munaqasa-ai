"""Deterministic rules (code, never the model): each booklet condition against the company's CONFIRMED evidence,
the five statuses, the three measures with declared weights, and remediation tasks. The analysis agent only extracts
conditions and suggests evidence; a status comes from here. «غير مثبت» never becomes «محقق» without evidence.
Every label and reason is written in both languages (see i18n.py)."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .files import norm
from .i18n import L, ar

SECTORS = {
    'construction': L('مقاولات وأعمال مدنية', 'Construction & civil works'), 'electrical': L('أعمال كهربائية وطاقة', 'Electrical & power'),
    'solar': L('طاقة شمسية وإنارة', 'Solar & lighting'), 'it': L('تقنية المعلومات والاتصالات', 'IT & telecom'),
    'cleaning': L('نظافة وخدمات مرافق', 'Cleaning & facility services'), 'maintenance': L('صيانة وتشغيل', 'Maintenance & operation'),
    'supplies': L('توريدات عامة', 'General supplies'), 'office': L('أدوات مكتبية وأثاث', 'Office supplies & furniture'),
    'vehicles': L('سيارات وإطارات وقطع غيار', 'Vehicles, tyres & spare parts'), 'safety': L('سلامة وصحة مهنية وإطفاء', 'Safety & fire protection'),
    'security': L('أمن وحراسة', 'Security & guarding'), 'pest': L('مكافحة آفات', 'Pest control'), 'consulting': L('استشارات ودراسات', 'Consulting & studies'),
    'marine': L('أعمال بحرية وموانئ', 'Marine & ports'), 'medical': L('مستلزمات طبية', 'Medical supplies'), 'food': L('أغذية وإعاشة', 'Food & catering'),
    'other': L('أخرى', 'Other'),
}
REGIONS = {
    'cairo': L('القاهرة الكبرى', 'Greater Cairo'), 'alex': L('الإسكندرية', 'Alexandria'), 'delta': L('الدلتا', 'Delta'),
    'canal': L('القناة وسيناء', 'Canal & Sinai'), 'upper': L('الصعيد', 'Upper Egypt'), 'red_sea': L('البحر الأحمر', 'Red Sea'),
    'all': L('كل المحافظات', 'All governorates'),
}
DOC_TYPES = {
    'registration': L('سجل تجاري', 'Commercial register'), 'tax': L('بطاقة ضريبية', 'Tax card'),
    'vat': L('شهادة ضريبة القيمة المضافة', 'VAT certificate'), 'certificate': L('شهادة / ترخيص / تصنيف', 'Certificate / licence / classification'),
    'contract': L('عقد أو شهادة إنجاز (سابقة أعمال)', 'Contract or completion certificate'), 'financials': L('قوائم مالية سنوية', 'Annual financial statements'),
    'cv': L('سيرة ذاتية / مؤهلات فريق', 'CV / staff qualifications'), 'equipment': L('إثبات ملكية أو استئجار معدة', 'Equipment ownership or lease'),
    'policy': L('سياسة تجارية (ضمان، تسليم)', 'Commercial policy (warranty, delivery)'), 'profile': L('ملف تعريفي للشركة', 'Company profile'),
    'group_report': L('تقرير سنوي لمجموعة', 'Group annual report'), 'insurance': L('شهادة تأمينات اجتماعية', 'Social insurance certificate'),
    'other': L('مستند آخر', 'Other document'),
}
REQUIRED_AT_SIGNUP = [('registration', L('السجل التجاري (مستخرج حديث)', 'Commercial register (recent extract)')),
                      ('tax', L('البطاقة الضريبية', 'Tax card'))]
RECOMMENDED_AT_SIGNUP = [('profile', L('الملف التعريفي للشركة (يحدد نشاطكم للبحث)', 'Company profile (tells search what you do)')),
                         ('contract', L('سابقة أعمال: عقد أو شهادة إنجاز', 'Track record: contract or completion certificate')),
                         ('certificate', L('شهادة أو تصنيف أو ترخيص', 'Certificate, classification or licence')),
                         ('financials', L('آخر قوائم مالية', 'Latest financial statements'))]
STATUS = {'met': L('محقق بدليل', 'Met, with evidence'), 'partial': L('جزئي', 'Partial'), 'notmet': L('غير محقق', 'Not met'),
          'unproven': L('غير مثبت', 'Not proven'), 'action': L('إجراء تقديم', 'Submission step')}
COND_KINDS = ['registration', 'tax', 'vat', 'insurance', 'certificate', 'experience', 'turnover', 'staff', 'capability', 'policy',
              'submission', 'other']
FRESH_DAYS = 45      # a notice with no printed deadline counts as open this long after it was published
OPEN_SQL = ("(deadline >= :today OR (deadline IS NULL AND (published IS NULL OR published >= :fresh))) "
            "AND COALESCE(kind,'tender') NOT IN ('auction','other')")


def open_args(today: str) -> dict:
    return {'today': today, 'fresh': (date.fromisoformat(today) - timedelta(days=FRESH_DAYS)).isoformat()}


def is_open(t: dict, today: str) -> bool:
    if t.get('kind') in ('auction', 'other'):
        return False
    if t.get('deadline'):
        return t['deadline'] >= today
    return not t.get('published') or t['published'] >= open_args(today)['fresh']


WEIGHTS = {'fit': 0.35, 'compliance': 0.30, 'time': 0.15, 'effort': 0.10, 'risk': 0.10}
GAP_TITLE = {'upload': L('رفع مستند موجود', 'Upload an existing document'), 'renew': L('تجديد مستند منتهٍ', 'Renew an expired document'),
             'missing': L('قدرة غير موجودة — لا تُدّعى', 'Capability missing — not to be claimed'), 'action': L('إجراء تقديم', 'Submission step'),
             'confirm_reading': L('تأكيد قراءة الشرط من الأصل', 'Confirm the condition against the original'),
             'conflict': L('حسم تعارض بين مستندين', 'Resolve a conflict between two documents'),
             'manual': L('تقييم يدوي من الشركة', 'Manual assessment by the company')}


def days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def _r(status, reason, evidence=None, gap=None, action=None, **kw):
    return {'status': status, 'reason': reason, 'evidence': evidence or [], 'gap': gap, 'action': action, **kw}


def usable(docs: list[dict]) -> list[dict]:
    return [d for d in docs if d['status'] == 'confirmed' and not d['deleted']]


def _money(v) -> str:
    return f'{v:,.0f}'


def evaluate(c: dict, company: dict, docs: list[dict], deadline: str | None, today: str, allows_consortium: bool = False,
             override: dict | None = None) -> dict:
    if override:
        note = override.get('note', '')
        return _r(override['status'], L(f'أكدته الشركة يدويًا ({override["by"]}، {override["at"]}): {note}',
                                         f'Confirmed manually by the company ({override["by"]}, {override["at"]}): {note}'),
                  [override['doc_id']] if override.get('doc_id') else [], manual=True)
    p = c.get('page')
    if c.get('low_confidence'):
        why = c.get('low_confidence_reason') or L('قراءة ضعيفة', 'weak reading')
        return _r('unproven', L(f'نص الشرط (ص {p}) غير مؤكد: {ar(why)}. يحتاج تأكيد القراءة من الأصل.',
                                f'The condition text (p. {p}) is not confirmed. Check it against the original.'),
                  gap='confirm_reading', action=L('راجعوا الصفحة في الكراسة وأكدوا نص الشرط', 'Check the page in the booklet and confirm the text'))
    kind = c.get('kind') or 'other'
    ok = usable(docs)
    own = [d for d in ok if d['entity'] == 'company']
    blocked = [d for d in ok if d['never_send']]
    when = deadline or today
    f = lambda d: d.get('fields') or {}                                   # noqa: E731

    def pick(t, pred=lambda d: True):
        return [d for d in own if d['type'] == t and pred(d)]

    if kind in ('registration', 'tax', 'vat', 'insurance'):
        ds = pick(kind)
        if not ds:
            return _r('unproven', L('لا يوجد مستند مؤكد من هذا النوع', 'No confirmed document of this type'), gap='upload',
                      action=L('ارفعوا المستند وأكدوا بياناته', 'Upload the document and confirm its data'))
        d = max(ds, key=lambda x: f(x).get('expiry') or '9999')
        exp = f(d).get('expiry')
        if exp and exp < today:
            return _r('notmet', L(f'«{d["title"]}» منتهٍ منذ {exp}', f'“{d["title"]}” expired on {exp}'), [d['id']], 'renew', L('تجديد', 'Renew'))
        if exp and exp < when:
            return _r('notmet', L(f'«{d["title"]}» صالح حتى {exp} — قبل موعد التقديم {when}', f'“{d["title"]}” valid until {exp}, before the deadline {when}'),
                      [d['id']], 'renew', L('تجديد قبل الموعد', 'Renew before the deadline'))
        return _r('met', L(f'«{d["title"]}» صالح حتى {exp or "— (لا تاريخ انتهاء مسجل)"}', f'“{d["title"]}” valid until {exp or "— (no expiry recorded)"}'), [d['id']])

    if kind == 'certificate':
        want = norm(c.get('cert_type') or '')
        ct = c.get('cert_type') or ''
        ds = pick('certificate', lambda d: want and (want in norm(f(d).get('cert_type') or '') or norm(f(d).get('cert_type') or '') in want and f(d).get('cert_type')))
        if not ds:
            if [d for d in blocked if d['type'] == 'certificate']:
                return _r('unproven', L('مستند ممنوع إرساله للنموذج قد يغطي الشرط — يحتاج تقييمًا يدويًا', 'A document blocked from the model may cover this — assess manually'),
                          gap='manual', action=L('تأكيد يدوي', 'Confirm manually'))
            return _r('unproven', L(f'لا توجد شهادة «{ct or "مطلوبة"}» مؤكدة في ملف الشركة', f'No confirmed “{ct or "required"}” certificate in the company file'),
                      gap='upload', action=L(f'ارفعوا شهادة {ct} إن وجدت', f'Upload the {ct} certificate if you have it'))
        exps = sorted({f(d).get('expiry') or '' for d in ds})
        if len(ds) > 1 and len(exps) > 1:
            pair = ' / '.join(f'{d["title"]} → {f(d).get("expiry") or "—"}' for d in ds)
            return _r('unproven', L(f'تعارض: {pair} — لا تختار المنصة بنفسها', f'Conflict: {pair} — the platform does not choose'),
                      [d['id'] for d in ds], 'conflict', L('أكدوا المستند الصحيح (علّموا الآخر كمستبدل)', 'Confirm the right document (mark the other superseded)'),
                      conflict=[d['id'] for d in ds])
        d = ds[0]
        exp = f(d).get('expiry')
        if exp and exp < today:
            return _r('notmet', L(f'الشهادة منتهية منذ {exp}', f'The certificate expired on {exp}'), [d['id']], 'renew', L('تجديد الشهادة', 'Renew the certificate'))
        if exp and exp < when:
            return _r('notmet', L(f'الشهادة تنتهي {exp} قبل موعد التقديم {when}', f'The certificate ends {exp}, before the deadline {when}'),
                      [d['id']], 'renew', L('تجديد قبل الموعد', 'Renew before the deadline'))
        return _r('met', L(f'«{d["title"]}» سارية حتى {exp or "—"}', f'“{d["title"]}” valid until {exp or "—"}'), [d['id']])

    if kind == 'experience':
        years = c.get('years') or 5
        since = (date.fromisoformat(when[:10]) - timedelta(days=365 * years)).isoformat()
        cat = c.get('category')
        match_cat = lambda d: not cat or cat == 'other' or f(d).get('category') == cat          # noqa: E731
        allc = [d for d in ok if d['type'] == 'contract' and match_cat(d)]
        notes_ar, notes_en = [], []
        if [d for d in allc if d['entity'] != 'company']:
            notes_ar.append('عقود تخص المجموعة القابضة — لا تُنسب للشركة')
            notes_en.append('group contracts are not attributed to the company')
        old = [d for d in allc if d['entity'] == 'company' and (f(d).get('completed') or '9999') < since]
        if old:
            notes_ar.append(f'{len(old)} عقد أقدم من {years} سنوات')
            notes_en.append(f'{len(old)} contract(s) older than {years} years')
        fresh = [d for d in allc if d['entity'] == 'company' and (f(d).get('completed') or '') >= since]
        minv = c.get('min_value_egp')
        ta = (' · ' + ' · '.join(notes_ar)) if notes_ar else ''
        te = (' · ' + ' · '.join(notes_en)) if notes_en else ''
        if fresh and (not minv or any((f(d).get('value_egp') or 0) >= minv for d in fresh)):
            best = max(fresh, key=lambda d: f(d).get('value_egp') or 0)
            v = f(best).get('value_egp')
            return _r('met', L(f'«{best["title"]}»{f" بقيمة {_money(v)} جنيه" if v else ""}{ta}', f'“{best["title"]}”{f" worth EGP {_money(v)}" if v else ""}{te}'),
                      [d['id'] for d in fresh])
        if fresh:
            top = max(f(d).get('value_egp') or 0 for d in fresh)
            return _r('partial', L(f'أكبر سابقة {_money(top)} جنيه أقل من المطلوب {_money(minv)}{ta}', f'Largest contract EGP {_money(top)} is below the required {_money(minv)}{te}'),
                      [d['id'] for d in fresh], 'upload', L('ارفعوا سابقة أكبر إن وجدت', 'Upload a larger contract if you have one'))
        undated = [d for d in allc if d['entity'] == 'company' and not f(d).get('completed')]
        if undated:
            return _r('unproven', L(f'عقد مطابق بلا تاريخ إنجاز مؤكد{ta}', f'Matching contract without a confirmed completion date{te}'),
                      [d['id'] for d in undated], 'upload', L('أكدوا تاريخ الإنجاز في بيانات المستند', 'Confirm the completion date in the document data'))
        return _r('unproven', L(f'لا توجد سابقة أعمال مؤكدة مطابقة{ta}', f'No matching confirmed track record{te}'), gap='upload',
                  action=L('ارفعوا عقدًا أو شهادة إنجاز', 'Upload a contract or completion certificate'))

    if kind == 'turnover':
        fins = pick('financials', lambda d: not d['never_send'])
        grp = bool([d for d in ok if d['type'] == 'group_report' or (d['type'] == 'financials' and d['entity'] != 'company')])
        na, ne = (' · تقارير المجموعة مستبعدة: لا تُنسب للشركة التابعة', ' · group reports excluded') if grp else ('', '')
        need_years = c.get('years') or 1
        if not fins:
            if [d for d in pick('financials') if d['never_send']]:
                return _r('unproven', L('القوائم المالية ممنوع إرسالها للنموذج — يحتاج تقييمًا يدويًا', 'Financials are blocked from the model — assess manually'),
                          gap='manual', action=L('تأكيد يدوي من الشركة', 'Manual confirmation by the company'))
            return _r('unproven', L(f'لا توجد قوائم مالية مؤكدة{na}', f'No confirmed financial statements{ne}'), gap='upload',
                      action=L(f'ارفعوا قوائم آخر {need_years} سنوات', f'Upload the last {need_years} years of statements'))
        vals = [f(d).get('turnover_egp') or 0 for d in fins]
        avg = sum(vals) / len(vals)
        need = c.get('min_avg_turnover_egp')
        if need and avg < need:
            return _r('notmet', L(f'المتوسط {_money(avg)} جنيه أقل من {_money(need)}{na}', f'Average EGP {_money(avg)} is below {_money(need)}{ne}'),
                      [d['id'] for d in fins], 'missing', L('لا يمكن ادعاؤه', 'Cannot be claimed'))
        if len(fins) < need_years:
            return _r('partial', L(f'قوائم {len(fins)} سنة من {need_years} مطلوبة (المتوسط {_money(avg)} جنيه){na}',
                                   f'{len(fins)} of {need_years} years provided (average EGP {_money(avg)}){ne}'),
                      [d['id'] for d in fins], 'upload', L('ارفعوا قوائم السنوات الأخرى', 'Upload the other years'))
        return _r('met', L(f'متوسط حجم الأعمال {_money(avg)} جنيه{na}', f'Average turnover EGP {_money(avg)}{ne}'), [d['id'] for d in fins])

    if kind == 'staff':
        role = norm(c.get('role') or '')
        key = role.split(' ')[0] if role else ''
        cvs = pick('cv', lambda d: key and key in norm((f(d).get('role') or '') + ' ' + d['title']))
        need = c.get('count') or 1
        if len(cvs) >= need:
            return _r('met', L(f'{len(cvs)} سيرة ذاتية مطابقة', f'{len(cvs)} matching CV(s)'), [d['id'] for d in cvs])
        if cvs:
            return _r('partial', L(f'{len(cvs)} من {need}', f'{len(cvs)} of {need}'), [d['id'] for d in cvs], 'upload',
                      L('ارفعوا السير الذاتية الباقية', 'Upload the remaining CVs'))
        r = c.get('role') or ''
        return _r('unproven', L(f'لا يوجد مستند يثبت «{r or "الكادر المطلوب"}»', f'No document proves “{r or "the required staff"}”'), gap='upload',
                  action=L('ارفعوا السيرة الذاتية / المؤهلات', 'Upload the CV / qualifications'))

    if kind == 'capability':
        want = norm(c.get('capability') or '')
        key = want.split(' ')[0] if want else ''
        eq = pick('equipment', lambda d: key and key in norm(d['title'] + ' ' + (f(d).get('capability') or '')))
        if eq:
            return _r('met', L('معدة / قدرة مثبتة بمستند', 'Equipment / capability proven by a document'), [d['id'] for d in eq])
        if key and any(key in norm(x) for x in company.get('capabilities') or []):
            return _r('partial', L('القدرة مذكورة في ملف الشركة دون مستند يثبتها', 'Stated in the company profile without a proving document'), gap='upload',
                      action=L('ارفعوا إثبات الملكية أو الاستئجار', 'Upload proof of ownership or lease'))
        alt = bool(c.get('allows_subcontracting') or allows_consortium)
        cap = c.get('capability') or ''
        return _r('notmet', L(f'القدرة «{cap}» غير موجودة لدى الشركة — لا تُدّعى', f'Capability “{cap}” is missing — not to be claimed'), gap='missing',
                  action=L('خيار تسمح به الكراسة: تحالف أو مقاول باطن (للدراسة)', 'The booklet allows a consortium or subcontractor (to study)') if alt
                  else L('لا تسمح الكراسة ببديل', 'The booklet allows no alternative'), alternative=alt)

    if kind == 'policy' and not c.get('negation'):
        pol = pick('policy')
        lim = c.get('max_delivery_days')
        if not pol:
            return _r('unproven', L('لا توجد سياسة تسليم مؤكدة', 'No confirmed delivery policy'), gap='upload',
                      action=L('ارفعوا سياسة التسليم/الضمان', 'Upload the delivery / warranty policy'))
        dd = f(pol[0]).get('delivery_days')
        if lim and dd:
            return _r('met' if dd <= lim else 'notmet', L(f'مدة التسليم {dd} يومًا (الحد {lim})', f'Delivery {dd} days (limit {lim})'),
                      [pol[0]['id']], None if dd <= lim else 'missing')
        return _r('unproven', L('السياسة لا تحدد المدة المطلوبة', 'The policy does not state the required period'), [pol[0]['id']], 'confirm_reading',
                  L('تأكيد يدوي', 'Confirm manually'))

    if kind == 'submission':
        return _r('action', L('خطوة تقديم يجب أن ينفذها الفريق', 'A submission step for the team'), gap='action', action=L('تجهيز قبل الموعد', 'Prepare before the deadline'))

    if c.get('negation'):
        return _r('unproven', L('شرط مكتوب بصيغة نفي — لا يُحسم آليًا', 'A negatively phrased condition — not settled automatically'),
                  gap='confirm_reading', action=L('يقرأه موظف العطاءات ويؤكده', 'The bid officer reads and confirms it'))
    return _r('unproven', L('شرط لا تحسمه القواعد آليًا — راجعوا الدليل المقترح وأكدوا يدويًا', 'Not settled by the rules — review the suggested evidence and confirm'),
              gap='manual', action=L('تأكيد يدوي', 'Confirm manually'))


def measures(analysis: dict, conditions: list[dict], fit_score: int, deadline: str | None, today: str, tender: dict) -> dict:
    res = {r['cond_id']: r for r in analysis.get('results') or []}
    count = lambda s: sum(1 for r in res.values() if r['status'] == s)              # noqa: E731
    capability = [c for c in conditions if res.get(c['id'], {}).get('status') != 'action']
    met = count('met')
    blockers = [c for c in conditions if c.get('knockout') and res.get(c['id'], {}).get('status') in ('notmet', 'unproven', 'partial')]
    left = days_between(today, deadline) if deadline else None
    time_s = 0.5 if left is None else max(0.0, min(1.0, (left - 3) / 27))
    effort_s = 1 - sum(1 for r in res.values() if r['status'] != 'met') / max(1, len(res))
    risk_s = 0.0 if blockers else 1 - min(1.0, count('unproven') * 0.15)
    comp_s = met / max(1, len(capability))
    parts = {'fit': fit_score / 100, 'compliance': comp_s, 'time': time_s, 'effort': effort_s, 'risk': risk_s}
    priority = round(100 * sum(WEIGHTS[k] * parts[k] for k in WEIGHTS))
    if left is not None and left < 0:
        verdict = L('انتهى موعد التقديم — للاطلاع فقط', 'The deadline has passed — for reference only')
    elif blockers:
        verdict = L(f'يوجد مانع: {len(blockers)} شرط استبعادي غير محقق أو غير مثبت', f'Blocked: {len(blockers)} knock-out condition(s) not met or not proven')
    else:
        verdict = L('لا يوجد مانع استبعادي ظاهر — القرار للشركة', 'No visible knock-out blocker — the decision is the company’s')
    return {'fit': fit_score, 'met': met, 'total': len(capability), 'partial': count('partial'), 'notmet': count('notmet'),
            'unproven': count('unproven'), 'actions': count('action'), 'blockers': [c['id'] for c in blockers], 'priority': priority,
            'parts': parts, 'weights': WEIGHTS, 'left': left, 'verdict': verdict}


def keyword_fit(company: dict, tender: dict) -> tuple[int, list[str]]:
    """Fallback fit without the model: shared words between the company's activity and the tender text."""
    text = norm(tender.get('title', '') + ' ' + (tender.get('summary') or '')[:600])
    vocab = set()
    for s in company.get('sectors') or []:
        label = SECTORS.get(s, '')
        vocab |= {w for w in norm(ar(label) + ' ' + label.split('␞')[-1]).split() if len(w) > 3}
    for cap in company.get('capabilities') or []:
        vocab |= {w for w in norm(cap).split() if len(w) > 3}
    hits = sorted({w for w in vocab if w[:5] in text})
    score = min(100, 15 + 20 * len(hits)) if hits else 5
    if hits:
        return score, [L(f'كلمات مشتركة مع نشاطكم: {"، ".join(hits[:6])}', f'Words shared with your activity: {", ".join(hits[:6])}')]
    return score, [L('لا كلمات مشتركة مع نشاطكم المعلن', 'No words shared with your stated activity')]


def limits(company: dict, tender: dict) -> list[str]:
    out = []
    if company.get('max_project_egp') and tender.get('est_value_egp') and tender['est_value_egp'] > company['max_project_egp']:
        m = _money(company['max_project_egp'])
        out.append(L(f'القيمة التقديرية أكبر من حدكم ({m} جنيه)', f'Estimated value above your limit (EGP {m})'))
    if tender.get('region') and tender['region'] in (company.get('excluded_regions') or []):
        out.append(L('المنطقة مستبعدة من قِبلكم', 'Region excluded by you'))
    return out


def title_key(title: str | None) -> str:
    """Compare tender titles found by two sources: drop tatweel, punctuation and spacing differences."""
    t = (title or '').replace('\u0640', '')
    return re.sub(r'[\W_]+', '', t).lower()


def drop_web_duplicates(rows: list[dict]) -> list[dict]:
    """A tender the web search found that an official source already lists is shown once, from the official source."""
    official = {title_key(r['title']) for r in rows if not (r.get('source') or '').startswith('web:')}
    return [r for r in rows if not ((r.get('source') or '').startswith('web:') and title_key(r['title']) in official)]
