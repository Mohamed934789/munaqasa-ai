"""Accounts: one company account per registration, then the company's own users with roles. No demo accounts exist."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from fastapi import HTTPException, Request

from . import db
from .i18n import L, ar
from .config import settings

ROLES = {
    'admin': {'label': L('مدير الحساب', 'Account admin'), 'perms': {'read', 'upload', 'analyze', 'draft', 'manage_users', 'export_internal', 'billing', 'delete'}},
    'officer': {'label': L('موظف عطاءات', 'Bid officer'), 'perms': {'read', 'upload', 'analyze', 'draft', 'export_internal'}},
    'approver': {'label': L('معتمد', 'Approver'), 'perms': {'read', 'approve', 'export_final', 'export_internal'}},
    'viewer': {'label': L('مشاهد', 'Viewer'), 'perms': {'read'}},
}
SESSION_DAYS = 7
# Browsers share cookies across ports of one host: a per-port name keeps two copies of the app (or another app on
# 127.0.0.1) from replacing each other's sign-in.
COOKIE = f'tsid_{settings.port}'


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, 240_000)
    return f'pbkdf2$240000${salt.hex()}${dk.hex()}'


def check_password(pw: str, stored: str) -> bool:
    try:
        _, n, salt, dk = stored.split('$')
        got = hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), int(n))
        return hmac.compare_digest(got.hex(), dk)
    except ValueError:
        return False


def new_session(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    db.insert('sessions', {'token': token, 'user_id': user_id, 'expires_at': time.time() + SESSION_DAYS * 86400})
    return token


def end_session(token: str | None) -> None:
    if token:
        db.run('DELETE FROM sessions WHERE token = ?', token)


def current_user(request: Request) -> dict:
    """FastAPI dependency: the signed-in user with their company, or 401."""
    tsid = request.cookies.get(COOKIE)
    if not tsid:
        raise HTTPException(401, L('سجّل الدخول أولًا', 'Please sign in'))
    s = db.one('SELECT * FROM sessions WHERE token = ?', tsid)
    if not s or s['expires_at'] < time.time():
        raise HTTPException(401, L('انتهت الجلسة — سجّل الدخول مرة أخرى', 'Your session ended — sign in again'))
    u = db.one('SELECT * FROM users WHERE id = ?', s['user_id'])
    c = db.one('SELECT * FROM companies WHERE id = ?', u['company_id']) if u else None
    if not u or not c or c['status'] != 'active':
        raise HTTPException(401, L('الحساب غير متاح', 'This account is not available'))
    u.pop('pw_hash', None)
    u['company'] = c
    return u


def can(user: dict, perm: str) -> bool:
    return perm in ROLES.get(user['role'], {}).get('perms', set())


def require(user: dict, perm: str) -> None:
    if not can(user, perm):
        raise HTTPException(403, L(f'دورك ({ar(ROLES[user["role"]]["label"])}) لا يملك هذه الصلاحية', f'Your role ({ROLES[user["role"]]["label"].split(chr(0x241e))[-1]}) cannot do this'))


def owned(table: str, row_id: str, user: dict) -> dict:
    """Tenant isolation: another company's object is answered exactly like a missing one, and the attempt is logged."""
    row = db.one(f'SELECT * FROM {table} WHERE id = ?', row_id)
    if not row:
        raise HTTPException(404, L('غير موجود', 'Not found'))
    if row.get('company_id') != user['company_id']:
        db.security(user['company_id'], 'cross-tenant', f'{user["email"]} → {table}/{row_id}')
        db.audit(user['company_id'], user['name'], 'محاولة وصول مرفوضة', f'{table}/{row_id}')
        raise HTTPException(404, L('غير موجود', 'Not found'))
    return row
