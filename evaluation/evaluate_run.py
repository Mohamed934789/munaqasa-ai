"""Evaluate one real run of the platform from its database: no model calls, no network, read-only.

    python3 evaluation/evaluate_run.py <DATA_DIR> [--out evaluation/results.json]

What it measures, all from what the run stored:
  1. Grounding of the extracted booklet conditions — is each condition's text really on the page it cites?
  2. Evidence traceability — does every "met" verdict cite a confirmed document of the same company?
  3. Coverage of the booklet — pages that yielded no condition (a recall signal to inspect by hand).
  4. The offer draft — citations per paragraph, «للتأكيد» placeholders, and what the review found in each round.
  5. Knock-out gate — is approval blocked while a knock-out condition is unproven?
  6. Agent performance — calls, time and tokens per agent and purpose, and failures that were later recovered.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sqlite3
import statistics
import sys
from pathlib import Path

DIAC = re.compile(r'[ؐ-ًؚ-ٰٟۖ-ۭـ]')   # harakat and tatweel


def norm(s: str) -> str:
    s = DIAC.sub('', s or '')
    s = re.sub('[إأآٱ]', 'ا', s).replace('ى', 'ي').replace('ة', 'ه').replace('ؤ', 'و').replace('ئ', 'ي')
    s = s.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789'))
    s = re.sub(r'[^\w]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def words(s: str) -> list[str]:
    return [w for w in norm(s).split() if len(w) > 1]


def grounded(text: str, page_text: str) -> float:
    """Share of the condition's words found, in order-free fashion, on the page (1.0 = every word is there)."""
    w = words(text)
    if not w:
        return 0.0
    page = collections.Counter(words(page_text))
    hit = 0
    for x in w:
        if page[x] > 0:
            page[x] -= 1
            hit += 1
    return hit / len(w)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data_dir')
    ap.add_argument('--out')
    a = ap.parse_args()
    db = sqlite3.connect(f'file:{Path(a.data_dir) / "app.db"}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    R = {}

    # 1-3: booklet conditions
    bk = db.execute("select * from booklets where conditions is not null order by extracted_at desc").fetchone()
    pages = json.loads(bk['page_texts'])
    conds = json.loads(bk['conditions'])
    exact, near, adjacent, weak = [], [], [], []
    for c in conds:
        p = (c.get('page') or 0) - 1
        on_page = pages[p] if 0 <= p < len(pages) else ''
        whole = norm(c['text'])
        if whole and whole in norm(on_page):
            exact.append(c['id'])
            continue
        g = grounded(c['text'], on_page)
        if g >= 0.9:
            near.append(c['id'])
            continue
        around = ' '.join(pages[max(0, p - 1):p + 2])
        if grounded(c['text'], around) >= 0.9:
            adjacent.append(c['id'])          # spans a page break, or the cited page is one off
        else:
            weak.append({'id': c['id'], 'page': c.get('page'), 'score': round(g, 2), 'text': c['text'][:140]})
    n = len(conds)
    cited_pages = {c.get('page') for c in conds}
    R['booklet'] = {'pages': bk['pages'], 'conditions': n,
                    'knockout_conditions': sum(1 for c in conds if c.get('knockout')),
                    'mandatory_conditions': sum(1 for c in conds if c.get('mandatory')),
                    'by_kind': dict(collections.Counter(c.get('kind') for c in conds).most_common()),
                    'grounding': {'verbatim_on_cited_page': len(exact), 'near_verbatim_on_cited_page': len(near),
                                  'on_adjacent_page': len(adjacent), 'not_found': len(weak),
                                  'grounded_rate': round((len(exact) + len(near) + len(adjacent)) / n, 4) if n else None,
                                  'exact_page_rate': round((len(exact) + len(near)) / n, 4) if n else None,
                                  'not_found_items': weak},
                    'pages_without_conditions': sorted(i + 1 for i in range(len(pages)) if (i + 1) not in cited_pages
                                                       and len(norm(pages[i])) > 200)}

    # 3b: recall estimate — every booklet sentence that states an obligation should be covered by some condition
    OBL = re.compile(r'(يجب|يلتزم|تلتزم|يشترط|يتعين|لا يجوز|لا يحق|على المتقدم|على مقدم|على الشركه|على المورد|على المقاول|الزام|ملزم)')
    cond_words = [collections.Counter(words(c['text'])) for c in conds]
    obligations, missed = 0, []
    for pi, pt in enumerate(pages):
        for sent in re.split(r'[.\n؛:]+', pt):
            if len(words(sent)) < 5 or not OBL.search(norm(sent)):
                continue
            obligations += 1
            sw = words(sent)
            best = 0.0
            for cw in cond_words:
                cc = cw.copy()
                hit = 0
                for x in sw:
                    if cc[x] > 0:
                        cc[x] -= 1
                        hit += 1
                best = max(best, hit / len(sw))
            if best < 0.6:
                missed.append({'page': pi + 1, 'overlap': round(best, 2), 'text': ' '.join(sent.split())[:160]})
    POST = re.compile(r'(ترسو علي|الطرف الثاني|المتعاقد|الغرام|الخصم|اثناء العمل|العقد)')
    for m in missed:
        m['post_award'] = bool(POST.search(norm(m['text']))) or m['page'] >= 35   # pp. 35-38: the draft contract signed after award
    R['booklet']['recall_estimate'] = {'obligation_sentences': obligations, 'covered': obligations - len(missed),
                                       'uncovered_post_award': sum(1 for m in missed if m['post_award']),
                                       'uncovered_bid_stage': sum(1 for m in missed if not m['post_award']),
                                       'rate': round((obligations - len(missed)) / obligations, 4) if obligations else None,
                                       'uncovered_items': missed}

    # 2: verdicts and their evidence
    an = db.execute("select * from analyses where state='done' order by done_at desc").fetchone()
    res = json.loads(an['results'])
    docs = {d['id']: dict(d) for d in db.execute("select id, company_id, status, deleted, type from documents")}
    bad = [r['cond_id'] for r in res if r['status'] == 'met'
           and (not r['evidence'] or any(docs.get(e, {}).get('status') != 'confirmed' or docs.get(e, {}).get('company_id') != an['company_id'] for e in r['evidence']))]
    R['analysis'] = {'verdicts': dict(collections.Counter(r['status'] for r in res).most_common()),
                     'met_with_valid_evidence': sum(1 for r in res if r['status'] == 'met') - len(bad), 'met_without_valid_evidence': bad,
                     'every_condition_has_a_verdict': len(res) == n, 'tokens_in': an['tokens_in'], 'tokens_out': an['tokens_out'], 'model_calls': an['calls']}

    # 4-5: draft, review rounds, the knock-out gate
    dr = db.execute("select * from drafts order by created_at desc").fetchone()
    secs = json.loads(dr['sections'])
    paras = [p for s in secs for p in s['paragraphs']]
    written = [p for p in paras if not p['placeholder']]
    rv = json.loads(dr['review'] or '[]')
    by_round = collections.defaultdict(collections.Counter)
    for i in rv:
        by_round[i.get('round', 1)][i['kind'].split('␞')[-1]] += 1
    blockers = json.loads(dr['blockers'] or '[]')
    ko_ids = {c['id'] for c in conds if c.get('knockout')}
    status = {r['cond_id']: r['status'] for r in res}
    R['draft'] = {'sections': len(secs), 'paragraphs': len(paras), 'written': len(written), 'placeholders_to_confirm': len(paras) - len(written),
                  'written_with_a_citation': sum(1 for p in written if p['doc_refs'] or p['cond_refs']),
                  'conditions_addressed': len({c for p in paras for c in p['cond_refs']}),
                  'review_issues_by_round': {k: dict(v) for k, v in sorted(by_round.items())},
                  'corrections': dr['corrections'], 'status': dr['status'], 'approved': bool(dr['approved_at']),
                  'blocking_knockouts': blockers,
                  # the rule (rules.py): a knock-out blocks approval while it is not met, not proven or partial; a submission
                  # step still to do ("action") is a task, not a blocker
                  'knockouts_by_verdict': dict(collections.Counter(status.get(k) for k in ko_ids)),
                  'gate_consistent': set(blockers) == {k for k in ko_ids if status.get(k) in ('notmet', 'unproven', 'partial')}
                                     and not (blockers and dr['approved_at'])}

    tasks = db.execute("select kind, knockout, count(*) n from tasks group by kind, knockout").fetchall()
    R['tasks'] = {f"{t['kind']}{' (knock-out)' if t['knockout'] else ''}": t['n'] for t in tasks}

    # 6: agents
    rows = db.execute("select agent, purpose, model, status, ms, tokens_in, tokens_out, at from agent_runs order by at").fetchall()
    g = collections.defaultdict(list)
    for r in rows:
        g[(r['agent'], r['purpose'], r['model'])].append(r)
    R['agents'] = [{'agent': k[0], 'purpose': k[1], 'model': k[2], 'calls': len(v), 'ok': sum(1 for x in v if x['status'] == 'ok'),
                    'median_s': round(statistics.median(x['ms'] for x in v) / 1000, 1), 'max_s': round(max(x['ms'] for x in v) / 1000, 1),
                    'tokens_in': sum(x['tokens_in'] or 0 for x in v), 'tokens_out': sum(x['tokens_out'] or 0 for x in v)} for k, v in g.items()]
    errs = [r for r in rows if r['status'] != 'ok']
    R['failures'] = {'total': len(errs), 'recovered_later': sum(1 for e in errs if any(o['status'] == 'ok' and o['agent'] == e['agent'] and o['purpose'] == e['purpose'] and o['at'] > e['at'] for o in rows))}
    R['tenders'] = {'total': db.execute("select count(*) from tenders").fetchone()[0],
                    'by_source': dict(db.execute("select source, count(*) from tenders group by source order by 2 desc").fetchall())}

    out = json.dumps(R, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(out + '\n', encoding='utf-8')
    print(out)


if __name__ == '__main__':
    sys.exit(main())
