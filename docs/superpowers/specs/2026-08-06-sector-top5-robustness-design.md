# Sector Scanner Top-5 Rotation — Robustness Tightening Design

**Date:** 2026-08-06
**Status:** Approved (brainstorming)
**Goal:** Reduce start-date sensitivity of the Sector Scanner Top-5 Rotation strategy so it delivers consistent value regardless of when it starts and prevailing market conditions.

## Background

The 100-run batch report (`docs/reports/batch_Sector Scanner Top-5 Rotation_20260805_174907.html`) shows all runs positive (mean CAGR 35.97%, mean Sharpe 0.90, mean PF 1.68) but with extreme dispersion:

- CAGR: mean 35.97%, median 34.64%, min 13.55%, max 73.19%, **stdev 10.92%**
- Final value ($100k start): mean $3.38M, median $1.79M, min $236k, max $23.98M (a **100× spread**)
- Sharpe: min 0.51, max 1.39; 26 runs below 0.8
- Win rate ~50% (a coin flip); 14 runs with PF < 1.4

The dispersion is driven almost entirely by whether a run starts into a bull or bear market. The strategy is a pure, unhedged momentum strategy with no regime awareness, no trailing/take-profit/time exits, momentum-concentrated sizing, a very loose vol filter, and zero modeled transaction costs.

## Design Decisions (from brainstorming)

| Concern | Decision |
|---|---|
| Primary goal | Reduce start-date sensitivity |
| Regime handling | Composite regime signal (trend + breadth + volatility) |
| Bear behavior | Partial de-risk (30–50% exposure, keep top momentum names) |
| Exits | All three: trailing stop + take-profit + time stop (plus hard stop backstop) |
| Sizing | Volatility-targeted (risk-parity) |
| Entry filters | Tighter vol (5%→3%) + stock-level trend gate (close > SMA200) + sector-filter fix |
| Costs | Add per-trade cost model to the adapter |

## Architecture

Changes live in two files, cleanly separated:

1. **`backend/app/services/strategies/sector_scanner_top5_rotation.py`** — the strategy. Owns the composite regime signal, entry filters, and sizing intent (volatility).
2. **`backend/app/services/strategy_backtest_adapter.py`** — the execution engine. Owns exit mechanics (trailing/take-profit/time-stop), the cost model, and applies the exposure multiplier. These are generic rotation features and belong in the adapter, not the strategy.

## Section 1 — Composite Regime Signal

Replace the current binary `SPY < SMA200 → bear_exposure=1.0` (which is disabled) with a **continuous regime score in [0,1]** computed each trading day from three independent signals:

| Signal | Definition | Risk-on signal |
|---|---|---|
| Trend | SPY close vs SMA(200) and SMA(50) | Above both |
| Breadth | % of candidate universe above their own 200-day MA | High % |
| Volatility | SPY 20-day realized vol (annualized) | Low vol |

**Combination** (weighted composite, not a hard rule):

```
regime_score = w_trend * trend_score + w_breadth * breadth_score + w_vol * vol_score
```

Each sub-score normalized to [0,1] (e.g., `vol_score = 1 - min(realized_vol / vol_ceiling, 1)`).

**Exposure mapping** (partial de-risk):

```
exposure = 1.0    if regime_score >= 0.60   (risk-on)
exposure = 0.5    if 0.40 <= regime_score < 0.60   (partial)
exposure = 0.30   if regime_score < 0.40    (risk-off)
```

The exposure multiplier scales total equity deployed (all positions × exposure), keeping the top momentum names but cutting capital at risk. Weights (`w_trend`, `w_breadth`, `w_vol`) and thresholds are tunable parameters for the batch harness.

## Section 2 — Exit Mechanics (adapter)

Turn on the existing-but-disabled exits in `RotationConfig` and add peak-based trailing logic:

| Parameter | Value | Why |
|---|---|---|
| `hard_stop_loss` | 0.20 | Backstop for catastrophic drops |
| `trailing_stop` | 0.15 | Lock in gains — sell if it falls 15% from peak |
| `take_profit` | 0.40 | Bank a big winner early |
| `time_stop_days` | 90 | Don't hold stale positions forever |
| `min_hold_days` | 14 | Keep (rotation floor) |
| `exit_priority` | `["hard_stop_loss", "trailing_stop", "take_profit", "time_stop"]` | Hard stop first, then trailing, then TP, then time |

**Key fix:** trailing stop measures drawdown from **peak** (`(peak − price)/peak`), not from entry. With trailing 15% < hard stop 20%, the trailing stop fires first and the hard stop becomes a true gap-down backstop. Rotation (dropped from top 5 after min-hold) remains the primary exit; the new stops are additional exits that fire before rotation.

## Section 3 — Volatility-Targeted Sizing (adapter)

Replace momentum-score sizing with **risk-parity**:

```
weight_i = (1 / vol_i) / Σ(1 / vol_j)     for the new entries being bought
```

- Volatility measure: **60-day realized vol** (annualized), more stable than the current 14-day.
- The strategy exposes each stock's vol on the `Signal` (new `risk`/vol field); the adapter sizes by it.
- New `sizing_method` option, e.g. `"vol_targeted"`, uses `1/vol` weights instead of `score` weights.
- The Section 1 exposure multiplier still scales total capital on top of these weights.
- Complementary to the Section 4 vol filter: the filter caps *which* stocks qualify; sizing differentiates *how much* of each.

## Section 4 — Entry / Universe Filters (strategy)

1. **Tighter volatility filter:** `MAX_VOLATILITY` 0.05 → **0.03** (3% daily std ≈ 48% annualized).
2. **Stock-level trend gate:** require `close > SMA(200)` as a hard requirement (distinct from the market-level regime signal).
3. **Sector-filter fix:** always `min_perf = max(0, sector_3m * 0.5)` (remove the `min_perf = 0` when `sector_3m > 0.20`), so a stock must beat half its sector's momentum regardless of sector heat.

Net effect: fewer, higher-quality candidates, less churn, lower cost drag.

## Section 5 — Transaction Cost Model (adapter)

- Add a configurable `cost_bps` (default **15 bps** = 0.15% per side) applied to every buy and sell: `cost = trade_value × cost_bps`, deducted from cash.
- Expose as a tunable parameter (sweep 0 / 10 / 20 bps) so results are judged realistically and cost-sensitivity is visible.
- Generic realism feature; applies uniformly to all strategies.

## Section 6 — Reporting & Validation

**Reporting fixes:**
1. Add **max drawdown** as a sortable column in the run table (already computed, currently hidden).
2. Add a **dispersion metric** to the batch summary: coefficient of variation (stdev/mean) of CAGR across the 100 runs, plus the p10–p90 CAGR range. The tightening is judged by whether this *narrows* vs baseline.

**Validation plan:**
1. **Baseline re-run:** re-run the current strategy through the same 100-run harness (with the cost model on) to get current dispersion numbers, apples-to-apples.
2. **A/B the tightened strategy** through the same harness.
3. **Success criteria:** tightened version must show (a) narrower CAGR distribution (lower stdev / tighter p10–p90), (b) higher minimum Sharpe (no runs below ~0.7), (c) acceptable CAGR (not a huge give-up vs baseline). Tune regime weights/thresholds and exit levels until these hold.
4. **Sensitivity sweeps:** sweep cost bps (0/10/20) and regime thresholds to confirm results aren't fragile to parameter choice.

## Files Touched

- `backend/app/services/strategies/sector_scanner_top5_rotation.py` — regime signal, entry filters, vol exposure on signals.
- `backend/app/services/strategy_backtest_adapter.py` — peak-based trailing stop, take-profit/time-stop wiring, vol-targeted sizing, cost model, exposure multiplier.
- `backend/scripts/run_sector_batch.py` — add max-drawdown column, dispersion summary, cost/regime sweep parameters.
- `backend/app/services/run_viewer_generator.py` — render max-drawdown column and dispersion summary.

## Out of Scope

- Survivorship bias and historical market-cap look-ahead (data-dependent; requires historical metadata, not available in current DB). Flagged as known inflators; not addressed in this pass.
- Short-side / delisting handling.
