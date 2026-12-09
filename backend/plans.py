"""Plans and usage. A company pays for the units it understands — booklet analyses and offer drafts — never for tokens.
Search, alerts and the company file are free on every plan. Every new company starts on the free trial.
Prices (EGP / month) come from the pricing analysis of 8 Dec 2026: cost floor from measured AI cost, value ceiling from the
staff time a company saves, and competitor anchors; to be tested with the first companies. Payment is not built yet:
an upgrade is recorded as a request and the platform activates it (Paymob / Fawry come later)."""
from __future__ import annotations

from datetime import date, timedelta

from . import db
from .i18n import L

UNLIMITED = None
TRIAL_DAYS = 14
PLANS = {
    'trial': {'name': L('تجربة مجانية', 'Free trial'), 'price_egp': 0, 'period': L('14 يومًا', '14 days'),
              'analyses': 3, 'drafts': 1, 'users': 2,
              'for': L('أي شركة تريد أن تجرّب', 'Any company that wants to try'),
              'features': [L('بحث وتنبيهات بلا حد', 'Unlimited search and alerts'), L('3 تحليلات كراسات', '3 booklet analyses'),
                           L('مسودة عرض واحدة', '1 offer draft'),
                           L('مستخدمان (مُعِد ومعتمد)', '2 users (preparer + approver)')]},
    'basic': {'name': L('أساسي', 'Basic'), 'price_egp': 2500, 'period': L('شهريًا', 'per month'),
              'analyses': 10, 'drafts': 5, 'users': 2,
              'for': L('شركة صغيرة تقدّم أحيانًا', 'A small company that bids sometimes'),
              'features': [L('بحث وتنبيهات بلا حد', 'Unlimited search and alerts'), L('10 تحليلات شهريًا', '10 analyses a month'),
                           L('5 مسودات عروض', '5 offer drafts'), L('مستخدمان', '2 users')]},
    'pro': {'name': L('احترافي', 'Pro'), 'price_egp': 6000, 'period': L('شهريًا', 'per month'), 'popular': True,
            'analyses': 30, 'drafts': 12, 'users': 5,
            'for': L('شركة تقدّم على مناقصات كثيرة', 'A company that bids often'),
            'features': [L('كل مزايا الأساسي', 'Everything in Basic'), L('30 تحليلًا شهريًا', '30 analyses a month'),
                         L('12 مسودة عرض شهريًا + تصدير Word', '12 offer drafts a month + Word export'), L('5 مستخدمين وأدوار اعتماد', '5 users with approval roles')]},
    'enterprise': {'name': L('مؤسسات', 'Enterprise'), 'price_egp': None, 'price_from_egp': 15000, 'period': L('شهريًا', 'per month'),
                   'analyses': UNLIMITED, 'drafts': UNLIMITED, 'users': UNLIMITED,
                   'for': L('مجموعات وشركات قابضة', 'Groups and holdings'),
                   'features': [L('عدة شركات تابعة', 'Several subsidiaries'), L('مستخدمون بلا حد', 'Unlimited users'),
                                L('مصادر مناقصات خاصة', 'Private tender sources'), L('دعم مخصص', 'Dedicated support')]},
}
EXTRA_PACK = {'analyses': 10, 'price_egp': 800}
ANNUAL = L('الاشتراك السنوي: شهران مجانًا', 'Annual plan: two months free')


def start_trial(company_id: str) -> dict:
    return {'plan': 'trial', 'plan_since': db.today(), 'plan_ends': (date.fromisoformat(db.today()) + timedelta(days=TRIAL_DAYS)).isoformat(), 'extra_analyses': 0}


def period_start(c: dict) -> str:
    """The trial counts from its start; paid plans count per calendar month."""
    if (c.get('plan') or 'trial') == 'trial':
        return c.get('plan_since') or c.get('created_at', '')[:10]
    return db.today()[:8] + '01'


def usage(c: dict) -> dict:
    plan = PLANS.get(c.get('plan') or 'trial', PLANS['trial'])
    since = period_start(c)
    used_a = db.one("SELECT COUNT(*) n FROM analyses WHERE company_id = ? AND billable = 1 AND substr(created_at, 1, 10) >= ?", c['id'], since)['n']
    used_d = db.one("SELECT COUNT(*) n FROM drafts WHERE company_id = ? AND substr(created_at, 1, 10) >= ?", c['id'], since)['n']
    users = db.one('SELECT COUNT(*) n FROM users WHERE company_id = ?', c['id'])['n']
    lim_a = None if plan['analyses'] is None else plan['analyses'] + (c.get('extra_analyses') or 0)
    expired = (c.get('plan') or 'trial') == 'trial' and bool(c.get('plan_ends')) and c['plan_ends'] < db.today()
    return {'plan': c.get('plan') or 'trial', 'plan_name': plan['name'], 'plan_ends': c.get('plan_ends'), 'expired': expired, 'since': since,
            'analyses': {'used': used_a, 'limit': lim_a}, 'drafts': {'used': used_d, 'limit': plan['drafts']},
            'users': {'used': users, 'limit': plan['users']}}


def check(c: dict, what: str) -> None:
    """Raises PlanLimit (HTTP 402, shown to the user with an upgrade button) when the plan does not allow one more `what`."""
    u = usage(c)
    if u['expired']:
        raise PlanLimit(L('انتهت التجربة المجانية — اختاروا باقة للمتابعة. البحث والتنبيهات تبقى متاحة.',
                          'Your free trial has ended — choose a plan to continue. Search and alerts stay available.'))
    x = u[what]
    if x['limit'] is not None and x['used'] >= x['limit']:
        names = {'analyses': L('التحليلات', 'analyses'), 'drafts': L('المسودات', 'drafts'), 'users': L('المستخدمين', 'users')}[what]
        n = names.split('␞')
        raise PlanLimit(L(f'استخدمتم كل {n[0]} في باقتكم ({x["used"]}/{x["limit"]}) — رقّوا الباقة أو أضيفوا باقة إضافية.',
                          f'You have used all {n[1]} in your plan ({x["used"]}/{x["limit"]}) — upgrade or add a pack.'))


class PlanLimit(Exception):
    """A plan limit was reached; the API answers 402 with this message."""
