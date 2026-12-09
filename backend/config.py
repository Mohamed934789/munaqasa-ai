"""Settings, read once from .env (see .env.example). Nothing secret is ever written back or logged."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent.parent
load_dotenv(BASE / '.env')


def _f(name: str) -> float | None:
    v = os.getenv(name, '').strip()
    try:
        return float(v) if v else None
    except ValueError:
        return None


def _i(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, '') or default)
    except ValueError:
        return default


@dataclass
class Settings:
    openai_api_key: str = field(default_factory=lambda: os.getenv('OPENAI_API_KEY', '').strip())
    model: str = field(default_factory=lambda: os.getenv('OPENAI_MODEL', '').strip() or 'gpt-5.5')
    model_fast: str = field(default_factory=lambda: os.getenv('OPENAI_MODEL_FAST', '').strip())
    price_in: float | None = field(default_factory=lambda: _f('PRICE_INPUT_PER_M'))
    price_out: float | None = field(default_factory=lambda: _f('PRICE_OUTPUT_PER_M'))
    # OpenAI processing tier for the long background calls (booklet, evidence, offer). 'flex' costs about half and may be
    # slower; if the model or the moment refuses it, the call is repeated on the default tier. Empty = always default.
    service_tier: str = field(default_factory=lambda: os.getenv('OPENAI_SERVICE_TIER', 'flex').strip())
    budget_usd: float = field(default_factory=lambda: _f('BUDGET_PER_ANALYSIS_USD') or 3.0)
    max_tokens: int = field(default_factory=lambda: _i('MAX_TOKENS_PER_ANALYSIS', 400_000))
    max_calls: int = field(default_factory=lambda: _i('MAX_AI_CALLS_PER_ANALYSIS', 12))
    web_search: bool = field(default_factory=lambda: os.getenv('WEB_SEARCH_ENABLED', 'true').strip().lower() in ('1', 'true', 'yes'))
    web_domains: list[str] = field(default_factory=lambda: [d.strip().lower() for d in os.getenv('WEB_SEARCH_DOMAINS', 'gov.eg,sczone.eg,etenders.gov.eg').split(',') if d.strip()])
    host: str = field(default_factory=lambda: os.getenv('HOST', '127.0.0.1'))
    port: int = field(default_factory=lambda: _i('PORT', 8010))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv('DATA_DIR', '') or BASE / 'data'))
    refresh_hours: float = field(default_factory=lambda: _f('REFRESH_HOURS') or 6.0)
    admin_key: str = field(default_factory=lambda: os.getenv('ADMIN_KEY', '').strip())

    @property
    def fast_model(self) -> str:
        return self.model_fast or self.model

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openai_api_key)


settings = Settings()
