<h1 align="center">Indian Equity Analyzer</h1>

<p align="center">
  <strong>A deterministic, five-pillar fundamental analysis engine for NIFTY 500 stocks.</strong><br/>
  Built from scratch in Python — explicit weights, explicit cuts, no black-box scoring.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white"/>
  <img src="https://img.shields.io/badge/CLI-Typer-009485?style=flat-square"/>
  <img src="https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white"/>
  <img src="https://img.shields.io/badge/Data-NSE%20%7C%20BSE%20%7C%20Screener%20%7C%20Yahoo%20%7C%20RBI-720E9E?style=flat-square"/>
  <img src="https://img.shields.io/badge/AI-Gemini%20(controlled)-4285F4?style=flat-square&logo=googlegemini&logoColor=white"/>
</p>

---

## About this project

A Python package that fetches data for any NIFTY 500 stock from six public sources, normalises it, runs a five-pillar scoring framework, and produces a reproducible attractiveness score plus a rating (Strong Buy / Buy / Hold / Avoid / High Risk).

Built as a personal project to internalise fundamental equity analysis — not to compete with paid platforms (Screener.in Premium, TIKR, Trendlyne). The differentiator is **explicitness**: every weight is in a YAML file, every penalty is in code, every assumption is documented.

---

## The question this answers

> **"Is this Indian stock attractive on its own merits today — and what specifically is and isn't priced in?"**

Most retail screening tools answer this with a single number ("score: 7.4") and no explanation. The few that show methodology hide the weights inside a paid tier. The result: retail investors either trust a black box or build their own spreadsheets.

Indian Equity Analyzer is the spreadsheet, formalised. Every score is the deterministic output of:
- 6 raw data sources fetched, gzipped, and timestamped (provenance preserved)
- TTM alignment + corporate-action adjustment
- A scoring framework with weights you can read in [`defaults.yaml`](defaults.yaml)
- Per-pillar sub-scores so you can see *why* a stock got the score it did

---

## Who this is for

- **Retail investors learning fundamental analysis** — see the math instead of a vendor's opinion
- **Students / junior analysts** — a working reference implementation of Indian-equity scoring with real connector code (Screener.in scraping, NSE shareholding parsing, RBI G-Sec yields for DCF)
- **Anyone curious why "Indian quality stocks" all seem to be at 50/100 right now** — the system surfaces this conclusion explicitly rather than hiding it

---

## Product decisions

Decisions I made and would defend.

### 1. The Competitive / Moat pillar is intentionally disabled (weight = 0)

The framework has five pillars, but only four currently contribute to the score:

| Pillar | Weight |
|---|---:|
| Fundamental | 40% |
| Valuation | 25% |
| Risk (inverted) | 25% |
| Forecasting & Momentum | 10% |
| **Competitive / Moat** | **0% (disabled)** |

**Why disabled:** Moat is the hardest pillar to quantify from public data. The available signals (relative scale, margin superiority, ROCE stability) don't differentiate well between strong and weak Indian moats — they look similar for both. Surfacing this as 20% of the score would inject noise that *feels* like signal. Better to ship four pillars that work than five where one lies.

**What this looks like in code:** [`defaults.yaml`](defaults.yaml) sets `competitive: 0.00` with redistribution to Fundamental (+10pp), Valuation (+5pp), Risk (+5pp). The pillar still runs and logs its sub-scores — only the contribution to the combined score is zeroed.

### 2. The system produces "Absolute Attractiveness" — not "rank everything against everything"

A stock gets a high score only if it clears absolute thresholds for fundamentals, risk, valuation, and forecast — not because it's better than other stocks in the same screen.

**Consequence:** in a fully priced market, the system correctly outputs **zero BUY ratings**. Many HOLDs. That is the right answer when no stock has a real margin of safety. Most retail tools force a top-N list regardless of market conditions and call the #1 stock a "BUY," which is misleading.

Relative ranking ("of these 50 stocks, which is best right now?") is intentionally a *Layer 2* concern, not part of MVP scoring.

### 3. Deterministic core, AI only for narrative

Scoring is 100% reproducible — same data in, same score out, no randomness, no LLM in the critical path. The Gemini integration exists for **two narrow tasks**:

- Summarising annual report disclosures into one paragraph
- A "moat narrative" qualitative read (never fed back into the score)

If Gemini is unavailable, the entire scoring pipeline still works. AI is an enrichment layer, not infrastructure.

### 4. Real penalties for cash-flow reality, not just ratios

The scoring engine applies hard-coded penalties for accounting red flags that don't show up in standard ratios:

| Penalty | Threshold | Why |
|---|---|---|
| CFO < Net Profit for 2+ years | −5 points | Earnings without cash backing — classic quality flag |
| Persistent negative FCF in a mature business | −3 points | Capital sink with no reinvestment story |
| Promoter pledge > 50% | Smooth penalty up to −10 points | Liquidity / governance risk; smoothed to avoid threshold-gaming |

### 5. Data quality is a first-class output, not a hidden cleanup step

Every analysis result includes `data_completeness` (0–100) and `data_confidence` (LOW/MEDIUM/HIGH). A score derived from 60% of expected fields is flagged for the user — not silently published as if the data were complete. Completeness < 85% triggers a small confidence penalty on the combined score.

---

## What's intentionally NOT in v1

| Cut | Why |
|---|---|
| Live Competitive/Moat scoring | See Decision #1 — no reliable signal yet |
| Relative ranking ("best 5 in this sector right now") | Layer 2 concern; MVP is absolute attractiveness |
| LLMs in the scoring path | Decision #3 — determinism over flexibility |
| Real-time intraday data | Not the use case — fundamental analysis is daily-frequency at most |
| Portfolio construction / optimisation | Different problem (this is what FinRisk-Lab solves) |
| Backtesting historical recommendations | Worth doing in v2 once the framework has been live long enough to have a track record |
| Pre-built recommendations / "stock tips" | Not the product. The product is the framework, not the picks. |

---

## Five-pillar methodology

### Combined score formula

```
Combined Score = 0.40 × Fundamental Score
               + 0.25 × Valuation Score
               + 0.25 × Risk Score          (inverted: high risk → low score)
               + 0.10 × Forecast Score
               − Data-completeness penalty (if completeness < 85%)
               − Cash-flow / pledge penalties (see Decision #4)
```

### What each pillar measures

| Pillar | Inputs |
|---|---|
| **Fundamental** | Revenue growth (3y, 5y), EBITDA margin, ROE, ROCE, ROIC, CFO/PAT ratio, debt levels |
| **Valuation** | Relative valuation vs sector peers, DCF with sensitivity to WACC and terminal growth, margin of safety |
| **Risk** | Leverage, return volatility, promoter pledge, regulatory exposure, liquidity (ADTV) |
| **Forecasting & Momentum** | ARIMA/Prophet trend models on revenue + price, technical momentum signals |
| **Competitive / Moat** *(disabled)* | Relative scale, margin superiority, ROCE stability vs peers |

### Rating buckets

| Score Range | Rating |
|---|---|
| 80–100 | Strong Buy |
| 65–79 | Buy |
| 50–64 | Hold |
| 35–49 | Avoid |
| 0–34 | High Risk |

> **Expected output in a fully priced market:** zero BUY ratings, many HOLDs concentrated around 50–60. This is correct behaviour, not a bug. See Decision #2.

---

## Architecture

```
equity_analyzer/
├── ingestion/        # 6 connectors: Yahoo, Screener, NSE, BSE, MoneyControl, RBI
├── normalization/    # TTM alignment, corporate actions, currency
├── features/         # Derived metrics, peer selection by industry + market cap
├── analysis/         # Five pillar analyzers (fundamental, valuation, risk, competitive, forecasting)
├── scoring/          # Combined score + data quality + penalties
├── ranking/          # Leaderboard generation
├── screening/        # Filter engine (Screener-style AND/OR composition)
├── ai/               # Controlled Gemini integration (narrative only — not in scoring path)
├── storage/          # SQLite (default) or Postgres
├── orchestration/    # Async pipeline coordination
├── cli/              # Typer CLI
└── api/              # FastAPI app
```

### Data sources

| Source | Data Type | Primary Use |
|---|---|---|
| Yahoo Finance | Prices, basic info | Historical prices, market data |
| Screener.in | Financials, ratios | Comprehensive fundamentals |
| NSE | Shareholding, trade data | Promoter holding, pledge |
| BSE | Corporate actions | Splits, bonuses |
| RBI | G-Sec yields | Risk-free rate for DCF |
| Moneycontrol | News, financials | Secondary source / cross-check |

Raw fetches are gzipped and timestamped — full provenance preserved per analysis run.

---

## Local setup

### Prerequisites
- Python 3.10+
- A Gemini API key from [aistudio.google.com](https://aistudio.google.com/app/apikey) — free tier is sufficient (AI features only; scoring works without it)

### 1. Clone & install
```bash
git clone https://github.com/Rhythmjain12/Indian-Equity-Analyzer.git
cd Indian-Equity-Analyzer
python -m venv venv && source venv/bin/activate
pip install -e ".[dev]"
equity-analyzer init-db
```

### 2. Configure
Copy `.env.example` to `.env` and fill in:
```env
GEMINI_API_KEY=your-key-here
LOG_LEVEL=INFO
ENVIRONMENT=development
```

### 3. Run

**CLI:**
```bash
# Single stock
equity-analyzer analyze RELIANCE

# Batch — the entire NIFTY 50
equity-analyzer batch universe

# Top of leaderboard
equity-analyzer leaderboard

# Run a screening preset
equity-analyzer screen high_roce_low_debt
equity-analyzer screen value -n 10
```

**Python API:**
```python
import asyncio
from equity_analyzer import AnalysisPipeline

async def main():
    pipeline = AnalysisPipeline(use_ai=True)
    result = await pipeline.analyze_stock("RELIANCE")
    print(f"Score: {result['combined_score']} → {result['rating']['label']}")
    await pipeline.close()

asyncio.run(main())
```

**REST API:**
```bash
uvicorn equity_analyzer.api.app:app --reload
# Docs at http://localhost:8000/docs
```

### Tweaking the weights
All weights, thresholds, and penalty parameters live in [`defaults.yaml`](defaults.yaml). Edit the file, re-run the pipeline — no code change needed.

---

## Screening presets

| Preset | Description |
|---|---|
| `high_roce_low_debt` | ROCE > 15%, D/E < 0.5 |
| `value` | High upside vs DCF, low P/E |
| `quality` | High fundamental scores |
| `turnaround` | Lower scores but positive momentum |
| `low_risk` | High risk-score (i.e., low risk), low pledge |
| `small_cap_gems` | Quality small caps with growth |

---

## Status

**Built and runnable end-to-end** — batch analysis across NIFTY 50 and NIFTY Next 50 has been executed. The framework is feature-complete for what it was designed to answer.

**Not actively maintained.** Data sources (especially Screener.in scraping) can break with site redesigns; if a connector breaks, the relevant file in [`src/equity_analyzer/ingestion/`](src/equity_analyzer/ingestion/) is the entry point.

**Possible v2 directions** (intentionally not in scope right now):
- Live moat scoring once a more reliable signal is identified
- Backtesting historical leaderboard outputs against subsequent returns
- A web UI on top of the FastAPI app

---

## License

MIT.

## Disclaimer

This tool is for educational and research purposes. It does not constitute investment advice. Always consult a qualified financial advisor before making investment decisions.

---

© 2026 Rhythm Jain.
