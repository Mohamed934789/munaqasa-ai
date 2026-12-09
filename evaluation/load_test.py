"""Load test of the read paths a company uses all day, against a running copy of the app (standard library only).

    python3 evaluation/load_test.py http://127.0.0.1:8032 --email you@company.test --password '…' [--out evaluation/load_results.json]

Signs in once, then for each endpoint sends N requests at several concurrency levels and reports throughput and
p50 / p95 / max latency and the error count. Run it against a scratch copy of the data, never a live account.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('base')
    ap.add_argument('--email', required=True)
    ap.add_argument('--password', required=True)
    ap.add_argument('--n', type=int, default=200)
    ap.add_argument('--out')
    a = ap.parse_args()

    req = urllib.request.Request(a.base + '/api/login', data=json.dumps({'email': a.email, 'password': a.password}).encode(),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(req) as r:
        cookie = '; '.join(h.split(';', 1)[0] for h in r.headers.get_all('Set-Cookie') or [])

    def get(path):
        q = urllib.request.Request(a.base + path, headers={'Cookie': cookie})
        with urllib.request.urlopen(q, timeout=60) as r:
            return json.loads(r.read() or b'null')

    an = get('/api/analyses')
    dr = get('/api/drafts')
    paths = {'dashboard (/api/me)': '/api/me', 'opportunities (144 tenders)': '/api/opportunities', 'agents timeline': '/api/agents',
             'tasks': '/api/tasks', 'documents': '/api/documents'}
    if an:
        paths['analysis (182 conditions)'] = f'/api/analyses/{an[0]["id"]}'
    if dr:
        paths['offer draft (200 paragraphs)'] = f'/api/drafts/{dr[0]["id"]}'

    def one(path):
        t = time.perf_counter()
        try:
            q = urllib.request.Request(a.base + path, headers={'Cookie': cookie})
            with urllib.request.urlopen(q, timeout=60) as r:
                r.read()
                ok = r.status == 200
        except Exception:
            ok = False
        return (time.perf_counter() - t) * 1000, ok

    results = []
    for name, path in paths.items():
        for conc in (1, 10, 25):
            t0 = time.perf_counter()
            with ThreadPoolExecutor(conc) as ex:
                out = list(ex.map(lambda _: one(path), range(a.n)))
            wall = time.perf_counter() - t0
            ms = sorted(x[0] for x in out)
            results.append({'endpoint': name, 'concurrency': conc, 'requests': a.n, 'errors': sum(1 for x in out if not x[1]),
                            'rps': round(a.n / wall, 1), 'p50_ms': round(statistics.median(ms), 1),
                            'p95_ms': round(ms[int(len(ms) * 0.95) - 1], 1), 'max_ms': round(ms[-1], 1)})
            print(f'{name:32} c={conc:<3} {results[-1]["rps"]:7} req/s  p50 {results[-1]["p50_ms"]:7} ms  p95 {results[-1]["p95_ms"]:7} ms  errors {results[-1]["errors"]}')
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=1, ensure_ascii=False)


if __name__ == '__main__':
    main()
