"""SQLite storage. One file, created on first start. Every company-owned row carries company_id; tenders and
booklets are public data shared by all companies (a booklet's conditions are extracted once)."""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import settings

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
  id TEXT PRIMARY KEY, legal_name TEXT NOT NULL, entity_type TEXT NOT NULL, parent_group TEXT, cr_number TEXT,
  sectors TEXT, capabilities TEXT, regions TEXT, max_project_egp REAL, excluded_regions TEXT, never_send TEXT,
  status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id), name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
  pw_hash TEXT NOT NULL, role TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL, type TEXT NOT NULL, title TEXT, filename TEXT, path TEXT, mime TEXT,
  size INTEGER, entity TEXT NOT NULL DEFAULT 'company', status TEXT NOT NULL, never_send INTEGER NOT NULL DEFAULT 0,
  fields TEXT, extracted TEXT, pages INTEGER, text_chars INTEGER, note TEXT, deleted INTEGER NOT NULL DEFAULT 0,
  uploaded_at TEXT, uploaded_by TEXT, confirmed_by TEXT, confirmed_at TEXT, required_slot TEXT);
CREATE TABLE IF NOT EXISTS tenders (
  id TEXT PRIMARY KEY, source TEXT NOT NULL, source_url TEXT, dedupe_key TEXT UNIQUE, kind TEXT, ref_no TEXT, title TEXT NOT NULL,
  authority TEXT, summary TEXT, region TEXT, published TEXT, deadline TEXT, booklet_price TEXT, guarantee TEXT,
  booklet_url TEXT, est_value_egp REAL, fetched_at TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS booklets (
  id TEXT PRIMARY KEY, tender_id TEXT, sha256 TEXT UNIQUE, path TEXT, filename TEXT, pages INTEGER, text_chars INTEGER,
  page_texts TEXT, conditions TEXT, allows_consortium INTEGER, injection TEXT, low_conf_pages TEXT, version INTEGER NOT NULL DEFAULT 1,
  extracted_at TEXT, uploaded_by_company TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS tender_booklets (tender_id TEXT NOT NULL, booklet_id TEXT NOT NULL, version INTEGER NOT NULL, added_at TEXT,
  PRIMARY KEY (tender_id, version));
CREATE TABLE IF NOT EXISTS matches (
  company_id TEXT NOT NULL, tender_id TEXT NOT NULL, score INTEGER, reasons TEXT, by_ai INTEGER, sector TEXT, limits TEXT,
  updated_at TEXT, PRIMARY KEY (company_id, tender_id));
CREATE TABLE IF NOT EXISTS analyses (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL, tender_id TEXT NOT NULL, booklet_id TEXT, booklet_version INTEGER,
  state TEXT NOT NULL, conds TEXT, results TEXT, overrides TEXT, suggestions TEXT, tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0,
  cost_usd REAL DEFAULT 0, calls INTEGER DEFAULT 0, stop_reason TEXT, superseded INTEGER DEFAULT 0, created_by TEXT,
  created_at TEXT, done_at TEXT);
CREATE TABLE IF NOT EXISTS drafts (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL, analysis_id TEXT NOT NULL, lang TEXT NOT NULL, state TEXT NOT NULL,
  status TEXT, sections TEXT, review TEXT, corrections INTEGER DEFAULT 0, blockers TEXT, created_by TEXT, created_at TEXT,
  approved_by TEXT, approved_at TEXT);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL, analysis_id TEXT, cond_id TEXT, kind TEXT, title TEXT, action TEXT,
  owner_id TEXT, due TEXT, done INTEGER DEFAULT 0, knockout INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, company_id TEXT, kind TEXT NOT NULL, ref_id TEXT, steps TEXT NOT NULL, step_index INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL, attempts INTEGER DEFAULT 0, next_at REAL DEFAULT 0, history TEXT, params TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS agent_runs (
  id TEXT PRIMARY KEY, company_id TEXT, agent TEXT NOT NULL, purpose TEXT, model TEXT, status TEXT, tokens_in INTEGER, tokens_out INTEGER,
  cost_usd REAL, ms INTEGER, input_summary TEXT, output_summary TEXT, error TEXT, ref TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, company_id TEXT, actor TEXT, action TEXT, detail TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY, company_id TEXT, user_id TEXT, level TEXT, text TEXT, link TEXT, read INTEGER DEFAULT 0, at TEXT);
CREATE TABLE IF NOT EXISTS source_status (source TEXT PRIMARY KEY, last_ok TEXT, last_error TEXT, failures INTEGER DEFAULT 0, last_count INTEGER);
CREATE TABLE IF NOT EXISTS security_events (id INTEGER PRIMARY KEY AUTOINCREMENT, company_id TEXT, kind TEXT, detail TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS watch_pages (
  id TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE, name TEXT, authority TEXT, added_by TEXT, enabled INTEGER NOT NULL DEFAULT 1,
  last_hash TEXT, last_checked TEXT, last_ok TEXT, last_error TEXT, found INTEGER DEFAULT 0, created_at TEXT);
CREATE TABLE IF NOT EXISTS upgrade_requests (
  id TEXT PRIMARY KEY, company_id TEXT NOT NULL, kind TEXT NOT NULL, plan TEXT, note TEXT, status TEXT NOT NULL DEFAULT 'open',
  requested_by TEXT, created_at TEXT, handled_at TEXT);
"""

# Columns added after the first release: added to an existing database on start, never dropped.
MIGRATIONS = [('companies', 'plan', "TEXT DEFAULT 'trial'"), ('companies', 'plan_since', 'TEXT'), ('companies', 'plan_ends', 'TEXT'),
              ('companies', 'extra_analyses', 'INTEGER DEFAULT 0'), ('analyses', 'billable', 'INTEGER DEFAULT 0'),
              ('tenders', 'lang', 'TEXT')]

JSON_COLS = {'sectors', 'capabilities', 'regions', 'excluded_regions', 'never_send', 'fields', 'extracted', 'raw', 'page_texts',
             'conditions', 'injection', 'low_conf_pages', 'reasons', 'limits', 'results', 'overrides', 'suggestions', 'sections',
             'review', 'blockers', 'steps', 'history', 'params', 'conds'}


def now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime('%Y-%m-%d %H:%M')


def today() -> str:
    return datetime.now().strftime('%Y-%m-%d')


def new_id(prefix: str) -> str:
    return f'{prefix}_{int(time.time() * 1000):x}{secrets.token_hex(3)}'


def connect(path: Path | None = None) -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None or path is not None:
            p = path or settings.data_dir / 'app.db'
            p.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(str(p), check_same_thread=False, isolation_level=None)
            _conn.row_factory = sqlite3.Row
            _conn.execute('PRAGMA journal_mode=WAL')
            _conn.execute('PRAGMA foreign_keys=ON')
            _conn.executescript(SCHEMA)
            for table, col, decl in MIGRATIONS:
                if col not in {r[1] for r in _conn.execute(f'PRAGMA table_info({table})')}:
                    _conn.execute(f'ALTER TABLE {table} ADD COLUMN {col} {decl}')
            # companies registered before plans existed start their trial now
            _conn.execute("UPDATE companies SET plan = 'trial' WHERE plan IS NULL")
            _conn.execute("UPDATE companies SET plan_since = date('now'), plan_ends = date('now', '+14 day') WHERE plan = 'trial' AND plan_ends IS NULL")
            _conn.execute("UPDATE analyses SET billable = 1 WHERE billable = 0 AND state IN ('done','stopped_budget')")
        return _conn


def _decode(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k, v in d.items():
        if k in JSON_COLS and isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except ValueError:
                pass
    return d


def _encode(v):
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v


def _params(args: tuple):
    return args[0] if len(args) == 1 and isinstance(args[0], dict) else args      # one dict = named parameters


def q(sql: str, *args) -> list[dict]:
    with _lock:
        return [_decode(r) for r in connect().execute(sql, _params(args)).fetchall()]


def one(sql: str, *args) -> dict | None:
    with _lock:
        return _decode(connect().execute(sql, _params(args)).fetchone())


def run(sql: str, *args) -> int:
    with _lock:
        return connect().execute(sql, tuple(_encode(a) for a in args)).rowcount


def insert(table: str, row: dict) -> dict:
    cols = ', '.join(row)
    with _lock:
        connect().execute(f'INSERT INTO {table} ({cols}) VALUES ({", ".join("?" * len(row))})', tuple(_encode(v) for v in row.values()))
    return row


def update(table: str, key: str, key_val, patch: dict) -> None:
    if not patch:
        return
    sets = ', '.join(f'{k} = ?' for k in patch)
    with _lock:
        connect().execute(f'UPDATE {table} SET {sets} WHERE {key} = ?', (*[_encode(v) for v in patch.values()], key_val))


def audit(company_id: str | None, actor: str, action: str, detail: str = '') -> None:
    insert('audit', {'company_id': company_id, 'actor': actor, 'action': action, 'detail': detail, 'at': now()})


def notify(company_id: str, level: str, text: str, link: str | None = None, user_id: str | None = None) -> None:
    insert('notifications', {'id': new_id('n'), 'company_id': company_id, 'user_id': user_id, 'level': level, 'text': text,
                             'link': link, 'read': 0, 'at': now()})


def security(company_id: str | None, kind: str, detail: str) -> None:
    insert('security_events', {'company_id': company_id, 'kind': kind, 'detail': detail, 'at': now()})
