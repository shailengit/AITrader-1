# Design: TradeCraft — Single-Workflow Strategy Lab

**Date:** 2026-08-10
**Branch:** `consolidate-single-workflow` (experiment worktree at `../AITrader-Lab-Experiment`)
**Status:** Approved design — basis for implementation plan

## 1. Goal

Consolidate the current multi-tool TradeCraft app into a **single closed-loop workflow** that a
user drives end-to-end with Claude Code from inside the app's terminal:

1. **Ideate** a strategy (plain English, via the `strategy-crafter` skill).
2. **Create & verify** it (skill generates a Strategy ABC subclass; harness verifies it).
3. **Run a batch** of backtests over random date windows ending yesterday.
4. **Read performance** from an HTML report that includes the **full trade ledger** (which stocks
   were bought/sold, when, at what price, and why).
5. **Learn** — Claude Code reads the performance ledger, adjusts parameters, and re-runs the
   **identical** date windows for an apples-to-apples A/B comparison.
6. **Deploy** the winner to Alpaca **paper** trading with a UI button.

The experiment must not disturb the current working app (hence the git worktree).

## 2. New git tree

- Created via `git worktree add -b consolidate-single-workflow ../AITrader-Lab-Experiment`
  from `main` (`5e0060c`).
- The main app at `AITrader-1` is untouched. The experiment lives entirely in the worktree.
- Cleanup / merge decision happens after the experiment proves out.

## 3. Navigation surface (4 destinations)

The Command Center's 8-tool grid collapses to a single workflow.

| Surface | Route | Role | Replaces |
|---|---|---|---|
| **Command Center** | `/` | Dashboard: regime, live Alpaca P&L, learn-loop status, quick nav. Coach (trade/P&L review) and Hypotheses fold in as panels. | `/`, `/coach`, `/hypotheses` |
| **Strategy Lab** | `/strategy-lab` | **The one workflow page.** Harness gallery of verified strategies → Run Batch → Report → Deploy to Paper. | `/quantgen` gallery/Builder, `/strategy-lab` |
| **AI Terminal** | floating (everywhere) | Claude Code in a panel; drives the `strategy-crafter` skill end-to-end. | `/terminal` (already a stub) |
| **Coach** (panel) | — | Deployed-strategy P&L + trade review. | `/coach` |

**Demoted / folded:**
- **Markov** → panel inside Command Center. Its regime signal already feeds strategies
  (`REGIME_W_TREND/BREADTH/VOL`); a standalone "Markov Trader" page is redundant.
- **Earnings** → a screening criterion inside the batch protocol (not a top-level page).
- **Welcome** → unreachable dead page; remove.

## 4. Hard cuts (dead / fragile code)

**Frontend:**
- `pages/StrategyLab/index.tsx`, `StepBacktest.tsx`, `StepLibrary.tsx`, `StepDeploy.tsx` —
  unreferenced; only `Redirect.tsx` is routed. Delete all but `Redirect.tsx` (or re-point to the
  new Strategy Lab).
- `pages/Welcome.tsx` — routed but linked nowhere. Remove route + file.
- Legacy QuantGen Builder authoring loop: Monaco editor, `Generate` prompt, `saveStrategy`,
  `strategyPrompt`, and its calls to `/api/quantgen/strategy-catalog`, `/api/quantgen/run`,
  `/api/optimize`, `/strategies`. `Builder.tsx` is either deleted or reduced to a thin
  "open the harness gallery" shell.
- `pages/Markov/*` and `pages/EarningsCalendar.tsx` — demote to panels or remove as pages.

**Backend:**
- `routers/quantgen.py` legacy endpoints: `/api/quantgen/run`, `/api/optimize`,
  `/api/quantgen/strategy-catalog` (points at deleted `backend/strategies/catalog` → returns empty),
  and the `STRATEGY_CATALOG_DIR` constant, and the `../strategies` relative-path list/save/delete
  handlers that are now dangling.
- WFO + legacy code-gen services no longer used by a live flow: `strategy_runner.py`,
  `continuous_wfo.py`, `wfo_historical.py`, `wfo_metrics.py`, `optimization_runner.py`,
  `true_wfo_implementation.py`, `indicator_extractor.py`, `indicator_detector.py`,
  `signal_extractor.py` (verify each import before deleting).
- `routers/strategy_lab.py` (28 KB) + `strategy_lab_*.py` services — **verify first**: mounted and
  tagged "AI Strategy Builder", but its only live caller (`lib/strategyLab.ts`) is used by dead
  `StepDeploy.tsx`. If confirmed orphaned, remove; otherwise migrate the deploy path it holds.

> **Rule:** every removal is gated on a grep confirming no live importer. Delete in small,
> individually-committed steps.

## 5. The closed-loop learning protocol (core)

A **paired A/B experiment harness**. The batch is the screener: random start dates are the
screening/ranking dates, so the standalone date-screener dissolves into this flow.

```
[BATCH A] N runs: N random start dates (uniform over a range, e.g. last 5 yr, min window length)
          → date-manifest.json pins the exact N start dates (seeded, reproducible)
          → each run writes performance-ledger.json (metrics + FULL trade list)
          → report_A.html (includes trade ledger)
   learn:  Claude Code (terminal + strategy-crafter skill) reads ledger, edits params.json
[BATCH B] re-run the SAME manifest dates with new params.json → report_B.html
          → paired_ab_diff.html: per-window Δ, aggregate summary, "helped vs hurt"
          → ab_diff.json (machine-readable) → agent proposes next refinement
```

### 5.1 Batch runner — `backend/app/services/batch_runner.py`

Inputs: `(strategy, params.json, date-manifest.json, N)`.

- Generates the manifest on first run: `N` random start dates (uniform, min window enforced),
  end always = latest DB date (`/api/latest-date` semantics). Writes `date-manifest.json`.
- **Re-run guarantee:** when a manifest is passed, uses those exact dates — never regenerates.
  This is what makes batch B apples-to-apples with batch A.
- Fans out `N` independent backtests via `StrategyBacktestAdapter` (per-run isolation: one bad
  date doesn't kill the batch; each run carries a status).
- Persists per-run `performance-ledger.json` and returns batch summary.

### 5.2 Parameters — `params.json`

- Strategy overrides applied at instantiation: `RotationConfig` (take_profit, trailing_stop,
  time_stop_days, hard_stop_loss, min_hold_days) + strategy constants (ranking weights, sizing,
  MAX_HOLDINGS, MAX_SECTOR_COUNT, volatility/market-cap caps, regime weights).
- The Strategy base gains a `with_params(dict)` mechanism so the runner applies overrides without
  editing code. Batch B = same strategy file, different `params.json`.
- Defaults (empty params.json) = the strategy's own constants, so behavior is unchanged when no
  overrides are supplied.

### 5.3 Performance ledger — `performance-ledger.json`

Per run: full metrics (total_return, CAGR, sharpe, sortino, max_dd, win_rate, profit_factor,
n_trades, avg_hold, exposure) **plus the complete trade list**. The existing
`StrategyBacktestAdapter` already produces per-trade records (entry/exit date, entry/exit price,
shares, holding days, `exit_reason`, pnl, return_pct). We persist that list verbatim and render it.

Trade record shape:
```json
{ "ticker": "AAPL", "entry_date": "2023-04-12", "exit_date": "2023-08-30",
  "entry_price": 165.2, "exit_price": 181.4, "shares": 300,
  "return_pct": 9.8, "pnl_dollars": 4860.0, "holding_days": 140,
  "exit_reason": "Time Stop", "entry_reason": "Top-5 rank 2" }
```

### 5.4 Report upgrade — `run_viewer_generator.py`

- Add a **complete, sortable trade ledger** per run (not just top-3 winners/losers).
- This is the strategy-crafter Phase 5 "Trade list" requirement, which the current report omits.
- Keep hero stats, sortable run table, exit-reason breakdown; add full ledger + equity-curve
  buy/sell milestone markers.
- `_json_safe()` applied to every serialized value (NaN/Infinity guard).

### 5.5 Paired A/B diff — `paired_ab_diff.py` + HTML/JSON

- Pairs runs by identical start date across batches A and B.
- Per-window delta table: return / CAGR / Sharpe / max_dd / win_rate / profit_factor (before → after → Δ).
- Aggregate summary + a "helped vs hurt" tally.
- **Rejection rule:** the change is flagged `NO_IMPROVEMENT` if the paired mean delta is not
  positive across the batch (mean delta and its spread), so the tool surfaces truth, not prettified
  wins. Machine-readable `ab_diff.json` feeds the agent's next suggestion.

### 5.6 Deploy to paper — UI button

- A "Deploy to Paper" button in the Strategy Lab gallery for a verified strategy.
- Calls `deployments_registry` + `alpaca_runner` (existing machinery) — wires a harness-verified
  `Strategy` into the paper-trading runner, no manual class-name editing.
- Live trades then flow into Coach for review and into the learn loop.

## 6. Data flow (single loop)

```
idea → terminal (Claude Code + strategy-crafter skill) writes + verifies Strategy
     → harness Gallery shows verdict
     → Run Batch (manifest + params.json) → ledger + report_A.html
     → Learn: agent edits params.json (reads ledger + ab_diff.json)
     → Re-run same manifest → report_B.html → paired_ab_diff.html
     → Deploy to Paper (button) → live Alpaca paper trades → Coach review
     → agent learns from live data too → next params.json
```

## 7. Error handling & testing

- **Batch isolation:** per-run try/except with a status field; a failing window is marked and
  skipped, not fatal. `_json_safe()` on all outputs.
- **A/B honesty:** the rejection rule above prevents the tool from claiming improvement where the
  paired delta is flat/negative.
- **Tests:**
  - Manifest determinism (same seed → same N dates; re-run with manifest uses identical dates).
  - `with_params` override correctness (params.json actually changes behavior).
  - Ledger completeness (every recorded trade in the adapter appears in the ledger/report).
  - A/B pairing (batch B rows pair 1:1 with batch A by start date).
  - Report renders with empty / NaN / zero-trade inputs without crashing.

## 8. Keep vs lose

**Keep:** harness gallery + `/api/harness/*`, terminal + Claude Code, `strategy-crafter` skill,
`StrategyBacktestAdapter`, `Strategy` base + top-5 rotation strategies, `alpaca_runner` +
`deployments_registry`, `run_viewer_generator` (upgraded), Coach P&L, `app.db.database` engine,
screener data-service / indicator registry (as batch inputs).

**Lose:** legacy LLM-prompt Builder + WFO machinery, dead StrategyLab UI, broken
`/api/quantgen/strategy-catalog`, Markov / Earnings / Hypotheses / Welcome as top-level pages,
8-tool nav grid.

## 9. Open / deferred (not in first plan)

- Full standalone-script + Strategy-subclass identical-performance dual output (strategy-crafter
  Phase 2) is exercised by the skill, but the batch runner runs the **Strategy subclass** only.
- Live-trading (non-paper) deploy and real-money risk guardrails are out of scope for this
  experiment (paper only).
