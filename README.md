# Munaqasa AI — tender intelligence for Egyptian companies

A web app for Egyptian companies. Each company registers its own account and uploads its documents. Four OpenAI agents then:

- read the company's documents and propose their data, which the company confirms;
- find real open tenders from official sources and rank them against the company's proven activity;
- read the tender booklet condition by condition and match each condition against the company's confirmed evidence;
- write a technical-offer draft that claims nothing the documents don't prove, then review it.

There are no demo accounts and no invented tenders. The database starts empty, and tenders come only from real public sources (see *Sources*). The interface is in Arabic (RTL) and English (LTR), switched from the top bar.

## Run on Windows

1. Install **Python 3.11 or newer** (3.11.5+; 3.12 or 3.13 recommended) from <https://www.python.org/downloads/>. During setup, tick **Add python.exe to PATH**.
2. Download the repository, either with `git clone` or with **Code → Download ZIP**, and extract it.
3. Double-click **`start.bat`**.

The first run creates `.venv`, installs the pinned packages, and creates `.env` from `.env.example`. It then opens the app at <http://127.0.0.1:8010/>. If port 8010 is busy, the app says so and stops; change `PORT` in `.env`.

On Linux or macOS, run:

```
./start.sh
```

### Supported platforms

Checked on 8 December 2026 by resolving every pinned package as a ready-made wheel (no compiler needed) for each platform:

| | Python 3.11.5+ | 3.12 | 3.13 | 3.14 |
|---|---|---|---|---|
| Windows 10/11 (x64) | ✓ | ✓ | ✓ | ✓ |
| macOS, Apple silicon | ✓ | ✓ | ✓ | ✓ |
| macOS, Intel | ✓ | ✓ | ✓ | ✗ (`lxml` has no wheel yet) |
| Linux (x86-64) | ✓ | ✓ | ✓ | ✓ |

The full test suite runs on Linux with Python 3.12. Python 3.10 and 3.11.0–3.11.4 are refused by the start scripts with a clear message, because some pinned packages need 3.11.5 or newer.

## Settings in `.env`

`.env` sits next to `start.bat`. It is listed in `.gitignore` and is never committed; only `.env.example` is.

| Setting | What it does |
|---|---|
| `OPENAI_API_KEY` | The key the four agents use. Without it the app still runs: registration, uploads, manual data entry, the sources and keyword ranking work; booklet analysis and drafts stop with a clear message. |
| `OPENAI_MODEL`, `OPENAI_MODEL_FAST` | The main model, and a cheaper one for reading tender pages and ranking. |
| `PRICE_INPUT_PER_M`, `PRICE_OUTPUT_PER_M` | Your model's USD price per million tokens. Used for cost reports and budgets. If empty, cost is shown in tokens. |
| `BUDGET_PER_ANALYSIS_USD`, `MAX_TOKENS_PER_ANALYSIS`, `MAX_AI_CALLS_PER_ANALYSIS` | Limits per analysis. When one is reached the analysis stops and reports what is left. |
| `WEB_SEARCH_ENABLED`, `WEB_SEARCH_DOMAINS` | Web search by the search agent, restricted to these official domains. |
| `REFRESH_HOURS` | How often the sources are refreshed and companies alerted to new tenders that fit them (default 6). |
| `ADMIN_KEY` | The key for the platform console (below). Leave empty to turn the console off. |
| `HOST`, `PORT` | Where the app listens (default `127.0.0.1:8010`). |

After editing `.env`, restart the app.

## Folders

```
backend/            FastAPI server, the four agents, the orchestrator, the rules
  agents/           search.py · analysis.py · writer.py · review.py
  sources/          sczone.py · worldbank.py · pages.py (watched official pages)
frontend/           index.html · app.css · app.js — plain files, no build step
evaluation/         scripts that measure a real run (AI quality, load) and their stored results
tests/              pytest suite with real saved fixtures, including security probes
run.py              starts the server
start.bat/start.sh  first-run setup and start
```

## The four agents

| Agent | Code | What it does |
|---|---|---|
| Search & shortlisting | `backend/agents/search.py` | Reads changed official tender pages; code keeps only tenders whose title is actually on the page. Web-searches the official domains (code drops any other URL) and reports more official tender pages to watch. Ranks tenders for each company with reasons in Arabic and English. |
| Analysis & matching | `backend/agents/analysis.py` | Reads company documents and proposes their data for the company to confirm. Extracts every booklet condition with its verbatim text and page. Suggests evidence. |
| Proposal writing | `backend/agents/writer.py` | Writes the draft from confirmed facts only. Every paragraph cites documents and conditions. Missing facts become «للتأكيد» (to confirm) placeholders. |
| Review | `backend/agents/review.py` | Code checks references, numbers that appear in no cited document, and uncovered mandatory conditions; then a model review. One correction round, then it hands over to people. |

- **The orchestrator:** `backend/orchestrator.py` runs the agents. It is a durable job queue with saved steps, retries, resume after a restart and budget stops, plus the scheduler that refreshes the sources every `REFRESH_HOURS`.
- **The decisions:** `backend/rules.py` decides every status, measure and blocker. The model only extracts and suggests.
- **The model calls:** `backend/ai.py` makes every call in background mode — the request is queued at OpenAI and polled every 2 seconds, so a call of many minutes survives networks that cut silent connections — and logs each one in `agent_runs`.
- **Seeing them in the app:** the **Agents** page shows the four agents live — which one is working now, and every task each did for the company.

## Sources

| Source | How it is read |
|---|---|
| Suez Canal Economic Zone — <https://sczone.eg/ar/tenders/> | A public page read by code. Its booklets are public PDFs the analysis downloads itself. |
| World Bank procurement notices for Egypt — `search.worldbank.org/api/v2/procnotices` | The World Bank's public, documented API. Only open invitations (bids, expressions of interest) are kept. |
| Watched official tender pages | Ministries, governorates and state companies (for example `moee.gov.eg`, `ncedc.gov.eg`, `monofeya.gov.eg`). Each page is fetched only if its `robots.txt` allows it, and sent to the search agent only when its text changed since the last visit. |
| Web search | Restricted to `WEB_SEARCH_DOMAINS`. Any official tender page it finds is added to the watched pages. |
| A booklet from anywhere else | The company uploads it on the tender page. |

What the app does not do:

- it does not get past any sign-in or payment;
- it does not use providers whose terms forbid it (UNDP's `robots.txt` disallows all; EGAS's terms forbid reuse);
- it does not claim to cover all of Egypt. The government e-tenders portal (`etenders.gov.eg`) has no documented public API.

Some government sites do not answer from every network. A page that cannot be reached is reported in the platform console and retried on the next round.

## Plans

A company pays for the units it understands — booklet analyses and offer drafts — never for tokens. Search, alerts and the company file are free on every plan.

| Plan | Price | Analyses | Drafts | Users |
|---|---|---|---|---|
| Free trial | 14 days | 3 | 1 | 2 |
| Basic | EGP 2,500 / month | 10 / month | 5 / month | 2 |
| Pro | EGP 6,000 / month | 30 / month | 12 / month | 5 |
| Enterprise | from EGP 15,000 / month | unlimited | unlimited | unlimited |

- An extra pack is 10 analyses for EGP 800. An annual plan gives two months free.
- An analysis whose booklet was never read (waiting for the booklet, or failed) does not count.
- Payment is not built yet: an upgrade is recorded as a request, and the platform activates it from the console. Paymob or Fawry come later.

## The platform console

Open `/#/admin` and enter `ADMIN_KEY`. It is for the platform owner only. Companies never see tokens or cost; the console shows:

- tokens and cost per company and per agent, the shared cost of reading the sources, and the average cost per analysis;
- each company's plan and usage, with a form to activate a plan or add analyses;
- upgrade requests;
- every source and watched page with its last success, plus a form to add a page and a button to refresh now.

## Tests

```
.venv/bin/pip install -r requirements-dev.txt -c constraints.txt
.venv/bin/python -m pytest -q
```

On Windows, use `.venv\Scripts\...` instead of `.venv/bin/...`.

34 tests cover the full flow, the platform rules and security probes (every private endpoint refuses an anonymous caller, file types, path traversal, cross-company access).

The tests run on real saved data in `tests/fixtures/`: the SCZone page, a 38-page booklet, a Ministry of Electricity tender page and a World Bank API answer. A fake model transport replaces OpenAI, so the tests need no key and no network.

## Evaluation

The evaluation report, the presentation, the financial model and the project guide are kept outside the code, in the
submission folder that accompanies this repository (`03_Evaluation/EVALUATION_VALIDATION.md`,
`04_Project_Guide/PROJECT_GUIDE.md`). The scripts that produce the measurements live here:

```
python3 evaluation/evaluate_run.py <DATA_DIR>          # AI quality of a real run (read-only)
python3 evaluation/load_test.py http://127.0.0.1:<port> --email … --password …   # load test against a scratch copy
```

## Data

Everything is stored in `data/`, which is created on first run and ignored by git: a SQLite database, the uploaded files and the booklets. To start fresh, delete `data/`. A company can also close its account from **Team & plan**, which deletes all of its data.
