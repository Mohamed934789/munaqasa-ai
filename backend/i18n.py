"""Two languages without two code paths. A user-facing message the server writes (a label, an error, a step note, a
notification) carries both languages in one string: L('عربي', 'English') → 'عربي␞English'. The page shows the half
that matches its language; agents and Word exports take the half they need with pick(). Content the companies and
the authorities wrote (titles, booklet text, documents) is never translated — it is shown as written."""
from __future__ import annotations

SEP = '␞'                      # ␞ — never appears in real text


def L(ar: str, en: str) -> str:
    return f'{ar}{SEP}{en}'


def pick(s, lang: str = 'ar'):
    """The half of a two-language string for `lang`; any other value is returned unchanged."""
    if not isinstance(s, str) or SEP not in s:
        return s
    a, e = s.split(SEP, 1)
    return e if lang == 'en' else a


def ar(s):
    return pick(s, 'ar')


def en(s):
    return pick(s, 'en')


def labels(d: dict, lang: str = 'ar') -> dict:
    return {k: pick(v, lang) for k, v in d.items()}
