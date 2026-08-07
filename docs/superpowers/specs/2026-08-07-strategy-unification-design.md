# Strategy Development Unification Design

**Date:** 2026-08-07
**Status:** Draft for review
**Author:** Claude (brainstormed with user)

## Goals

Unify strategy authoring and evaluation in TradeCraft around the terminal-driven workflow, while preserving QuantGen's strengths (backtesting, WFO, optimization, equity curve, regime overlay, KPI strip). One source of truth for strategies. One gallery for picking verified strategies. One evaluate surface for testing them.

## Non-goals

- Not merging `strategies/` and `backend/app/services/strategies/`. The folder audit (2026-08-07) decided they are orthogonal: the engine plugin tree and the Coach/path tree respectively. This design reads only from the engine tree.
- Not adding a prompt-textbox "Generate Strategy" button back into the UI. That was the brittle path. The terminal is the authoring UI.
- Not changing the terminal itself. The existing global `TerminalHost` in `Layout.tsx` runs Claude Code. This design reuses it as-is.
- Not changing the Coach's path normalization. It already resolves `"strategies/<file>.py"` to file stems correctly via `_resolve_strategy` (`backend/app/services/coach/journal.py:156`).

## What this design commits to

- One entry URL: `/quantgen` becomes the home. `/strategy-lab` redirects there.
- A gallery of *verified* strategies at the top of `/quantgen`, populated from `backend/app/services/strategies/`.
- A 5-step verification harness that runs on every new/changed file in that directory.
- A smoke runner that keeps card metrics fresh without expensive recompute.
- A split-button "Run" with three modes per card: Single Backtest / Walk-Forward Optimization / Optimize.
- Edit detection for files changed outside the terminal.

## Architecture

Three layers, one direction of data flow.

```
┌─────────────────────────────────────────────────────────────┐
│  AUTHORING  (the terminal — Claude Code, anywhere in app)   │
│  ─────────────────────────────────────────────────────────  │
│  User talks to Claude Code → Claude writes a .py file       │
│  under backend/app/services/strategies/                     │
└─────────────────────────────────────────────────────────────┘
                          │
                          │ file appears/changes
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  VERIFICATION  (the harness — backend service)              │
│  ─────────────────────────────────────────────────────────  │
│  Watches backend/app/services/strategies/                   │
│  Runs 5-step harness per file → stores JSON verdict         │
│  Storage: filesystem hash + small SQLite table of verdicts   │
└─────────────────────────────────────────────────────────────┘
                          │
                          │ verdict + smoke metrics
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  EVALUATION  (the gallery + QuantGen — frontend)            │
│  ─────────────────────────────────────────────────────────  │
│  /quantgen shows gallery (verified/failed cards)            │
│  Pick → split-button Run (Backtest/WFO/Optimize)            │
│  Results: equity curve, drawdown, regime overlay, KPIs      │
└─────────────────────────────────────────────────────────────┘
```

### Key boundaries

- **Authoring doesn't know about verification or evaluation.** Claude Code writes files. Nothing else.
- **Verification doesn't know about evaluation.** It produces a verdict per file and stores it. The gallery reads it.
- **Evaluation doesn't write files.** It reads files via the verification verdict store. Backtest output is read-only from the engine plugin tree.

### Why SQLite (separate from PostgreSQL)

The existing PostgreSQL DB is for trade journal and Coach data — it shouldn't carry build metadata for a different concern. Verdicts are small (per file: hash, status, timestamp, reasons list, smoke metrics). A separate SQLite keeps blast radius small.

### Why a filesystem watcher (not polling)

Polling would mean N requests every refresh. The watcher emits one event per file change, the harness runs once per event, verdict is written, gallery re-fetches via SSE push. Near-zero overhead when nothing is happening.

## Components & contracts

### Verification harness (`backend/app/services/strategy_harness/`)

Five files:

| File | Responsibility |
|---|---|
| `verifier.py` | Runs the 5-step harness on a single file. Returns a `Verdict` dataclass. |
| `invariants.py` | The rotation/risk rules from `strategy_lab_learnings.md`. Pure functions, easy to unit-test. |
| `smoke.py` | Fast backtest runner: AAPL on fixed 1-year window. Returns Return/Sharpe/MaxDD only. |
| `watcher.py` | Filesystem watcher using `watchfiles`. On change → `verifier.run(file)` → write verdict. Background task. |
| `store.py` | SQLite CRUD for verdicts: hash, status, reasons, smoke metrics, timestamp. |

### Verdict shape

```python
@dataclass
class Verdict:
    path: str                      # "backend/app/services/strategies/<name>.py"
    file_hash: str                 # sha256 of contents — change detector
    status: Literal["verified", "failed"]
    reasons: list[str]             # ["TAKE_PROFIT = 999.0", "TIME_STOP_DAYS = 9999"]
    smoke_metrics: SmokeMetrics | None  # populated only on verified
    built_at: datetime

@dataclass
class SmokeMetrics:
    return_pct: float
    sharpe: float
    max_dd_pct: float
    smoke_run_at: datetime
```

### REST contract

Three new endpoints under `/api/harness/`:

| Method | Path | Returns |
|---|---|---|
| `GET` | `/api/harness/verdicts` | `list[Verdict]` — full gallery data |
| `POST` | `/api/harness/reverify/{path}` | `Verdict` — re-runs the harness on the named file |
| `GET` | `/api/harness/events` | `text/event-stream` — SSE push of `verdict_changed` events |
| `GET` | `/api/harness/status` | `{running: bool, last_event_at: datetime, files_watched: int}` — heartbeat |

Existing endpoint `GET /api/strategy-lab/strategy-classes` continues to exist (StepLibrary uses it for the saved-strategies list and DriftAlertStrip uses it for live drift detection) but is supplemented by `/api/harness/verdicts` for any UI that needs verification status. Step 3 of the rollout moves both consumers to `/api/harness/verdicts` and removes the `/strategy-classes` endpoint.

### Frontend components

| File | Change |
|---|---|
| `frontend/src/pages/QuantGen/Home.tsx` (REPLACES existing) | The current `Home.tsx` is a framer-motion landing page. Replace it with the gallery: cards from `/api/harness/verdicts`. Split-button per card. Loading state while WFO runs. |
| `frontend/src/pages/QuantGen/Builder.tsx` | Strip authoring (textarea + Generate Strategy button + Monaco write-back loop). Keep evaluate panels. Becomes the evaluate surface Home picks into. Reads `?strategy=` query param to pre-select. |
| `frontend/src/pages/StrategyLab/Redirect.tsx` (NEW) | 5-line redirect component: `navigate('/quantgen', { replace: true })`. |
| `frontend/src/pages/StrategyLab/index.tsx` | Step 3 only: becomes a thin redirect. The wizard components (`StepSidebar`, `StepLibrary`, `StepBacktest`, `StepDeploy`) are left in place but unused — they get cleaned up in a follow-up. |
| `frontend/src/App.tsx` | `/strategy-lab` route → `<StrategyLabRedirect />`. `/quantgen` route → `<QuantGenHome />` (default). `/quantgen/build` stays, reads query param. |
| `frontend/src/pages/QuantGen/index.tsx` | Routes `/quantgen` → Home, `/quantgen/build` → Builder, `/quantgen/library` → Library, `/quantgen/dashboard` → Dashboard. |
| `frontend/src/components/shared/DriftAlertStrip.tsx` | Step 3 only: switch from `/api/strategy-lab/strategy-classes` to `/api/harness/verdicts`. Add harness health signal to the drift strip (heartbeat from `/api/harness/status`). |

**Removed entirely at Step 3:** The textarea + Generate Strategy button + Monaco write-back loop in Builder.tsx (~600 lines). The README inside the empty state. The redirect guide banner.

### Wiring for "edited outside terminal" detection

`watcher.py` computes the hash on every event. It doesn't care *how* the file changed — only that the hash changed. So:

- Saved from a Claude Code terminal session → watcher picks it up → verdict updated → card refreshes via SSE.
- Edited with `vim` → watcher picks it up → card flips to a yellow "Re-verify" state.

The "Re-verify" UX: yellow border, button reads "Re-verify", click → POST `/api/harness/reverify/{path}` → verdict refreshes.

### Smoke runner behavior

- Triggered by the watcher after a verified verdict is written.
- Runs once per file change. Idempotent (a fast hash check prevents re-runs if the file is the same).
- Cancellable: a flag in `watcher.py` aborts in-flight smoke runs when a new event arrives.
- Capped: a global `asyncio.Semaphore(2)` prevents more than 2 concurrent smoke runs.

## Data flow

### Happy path: "I want a new strategy"

```
User clicks "AI Terminal" in top bar
  → existing global TerminalHost opens, Claude Code session starts
  → user types: "make me an RSI divergence strategy on SPY"
  → Claude Code writes backend/app/services/strategies/rsi_divergence.py
  → file appears → watchfiles event fires
  → verifier.run(file):
      step 1: ast.parse(path)                                  ✓
      step 2: importlib spec_from_file_location                ✓
      step 3: short backtest on AAPL/1y                        ✓ returns 14.2% return, 0.91 sharpe, -8% dd
      step 4: invariants.holding_score_dynamic                 ✓ returns True
      step 5: invariants.risk_bounds                           ✓ returns []
  → verdict written: status=verified, smoke_metrics=SmokeMetrics(...)
  → SSE event "verdict_changed" pushed to frontend
  → card appears with green ✓ Verified badge + smoke metrics
  → user clicks card's "▶ Run" → picks "Walk-Forward Optimization"
  → frontend navigates to /quantgen/build?strategy=rsi_divergence
  → Builder.tsx loads file, shows WFO config, runs WFO
  → equity curve + KPIs render
```

### Failure path: invariants violated

```
Claude Code writes backend/app/services/strategies/broken_rotation.py
  → verifier.step 4: invariants.holding_score_dynamic
                            → reads source, finds "return 1.0" literal → False
     step 5: invariants.risk_bounds
                            → finds TAKE_PROFIT = 999.0 → ["TAKE_PROFIT must be < 1.0"]
  → verdict written: status=failed, reasons=[...]
  → card renders red ✗ Failed badge with reasons listed
  → split-button is replaced by single button: "Fix in terminal →"
  → clicking it opens the terminal with the file already loaded
  → "Run Backtest" / WFO / Optimize actions are NOT shown — you can't test broken code
```

### Push model: how the gallery learns about changes

**Choice: Server-Sent Events.** A single `EventSource` per session, sends a `verdict_changed` event with the affected path. Frontend re-fetches only that one card. No global re-render. Latency feels instant.

Polling every 5s was considered and rejected — constant 1 req/sec for an active user, plus up-to-5s stale data. SSE is one connection, idle until change.

SSE endpoint: `GET /api/harness/events` (text/event-stream). The watcher publishes events to an in-process pub/sub; the SSE handler subscribes.

### What happens when the smoke runner crashes

Possible causes: missing data for the smoke ticker, missing database columns, malformed strategy class. We need this to NOT take down the verifier.

- `smoke.py` wraps its work in `try/except Exception`.
- On failure: `verdict.smoke_metrics = None`, but `status` stays `verified` if invariants passed.
- The card renders with a "Smoke run unavailable" placeholder where the metrics would go.
- The error is logged to `backend/logs/strategy_harness.log` for the user to inspect via the AI Terminal (`cat logs/strategy_harness.log`).

The verifier never blocks the gallery from showing a "verified" card even when smoke fails.

### What happens when the watcher dies

The watcher is a single background task in the FastAPI process. If it crashes:

- Next file change won't be detected.
- Gallery stays stale until restart.

Mitigation: a small heartbeat. `GET /api/harness/status` reports `{last_event_at: datetime, files_watched: int}`. Frontend's Command Center drift strip already polls health endpoints — we add `harness` to that list. If `last_event_at` is more than 60s old AND no recent file mtime change, show "Strategy harness unhealthy" in the strip.

The watcher itself is restarted automatically by FastAPI's lifespan handler if it dies (wrap it in a `while not shutdown: try: ... except: restart` loop).

### What happens to the existing `engine.py` in `strategies/`

Untouched. It continues to serve as the StrategyEngine that `strategy_lab_orchestrator.py` calls. The Coach continues to use `strategies/<file>.py` paths. The gallery only reads from `backend/app/services/strategies/`. Two trees, two purposes — neither is orphaned.

## Testing strategy

Three layers, three test styles.

**Unit tests** (`backend/tests/strategy_harness/`):

- `test_invariants.py` — each rule in isolation: feed it a synthetic `.py` source string, assert pass/fail. 8-12 tests. Pure functions, fast.
- `test_verifier.py` — mock the smoke runner, assert the verdict is built correctly. 5-6 tests.
- `test_store.py` — SQLite CRUD with a tempdir-backed DB. 4-5 tests.

**Integration test** (`backend/tests/test_harness_e2e.py`):

- Write a known-good `.py` file to a temp `backend/app/services/strategies/` dir.
- Start the watcher pointed at that dir.
- Wait up to 3s for the verdict.
- Assert status=verified and smoke_metrics populated.
- Repeat for a known-broken file. Assert status=failed with expected reasons.

**Frontend test** (`frontend/src/pages/QuantGen/__tests__/Home.test.tsx`):

- Mock `/api/harness/verdicts` returning 2 verified + 1 failed card.
- Assert the cards render with correct badges.
- Assert clicking a card's "Run" navigates to `/quantgen/build?strategy=<name>`.

I will NOT do Playwright E2E for this. The spec already has one for the workflow loop; adding another doubles maintenance burden for a feature with good unit + integration coverage.

## Rollout

Three steps, each independently shippable:

| Step | What ships | Risk |
|---|---|---|
| **Step 1: Verification harness** | The new `strategy_harness/` module runs in the background. Writes verdicts to SQLite. Nothing changes in the UI. The existing `/strategy-lab` and `/quantgen/build` routes are 100% untouched. | Low — purely additive |
| **Step 2: Gallery UI** | `/quantgen` shows the gallery. New route, no removal yet. Both `/strategy-lab` and `/quantgen/build` still work. Old pages keep working. | Low — additive UI |
| **Step 3: Strip & redirect** | `Builder.tsx` loses its textarea + Generate button. `/strategy-lab` becomes a 5-line redirect to `/quantgen`. Only breaking change. | Medium — UI regression for anyone who liked the textbox |

Step 1 ships today if we want it. Step 2 next. Step 3 only when you're confident you don't use the textbox flow. **No big-bang PR** — each step merges independently.

## Out of scope

Explicitly NOT in this design:

- Tests for the existing `engine.py` or `alpaca_runner.py`.
- Migration of any saved `.meta.json` files — already in the right place.
- Changing the smoke runner's choice of ticker (AAPL) or window (1 year). Hardcoded. Can swap later.
- A "sweep smoke over multiple tickers" feature — separate design conversation.
- Changing the Coach's path normalization. Already works correctly.

## Open follow-ups

Logged so we don't lose them:

1. The "Peek code" button — what does the read-only Monaco look like? Stylistic decision, defer.
2. The "Open in terminal" deep link — does Claude Code have a URL scheme that pre-loads a file? Worth checking.
3. Whether to show the canonical `strategies/` tree strategies in the gallery too — user said no, but if they change their mind it's a one-line filter change in the watcher.

## Files touched

**New:**
- `backend/app/services/strategy_harness/__init__.py`
- `backend/app/services/strategy_harness/verifier.py`
- `backend/app/services/strategy_harness/invariants.py`
- `backend/app/services/strategy_harness/smoke.py`
- `backend/app/services/strategy_harness/watcher.py`
- `backend/app/services/strategy_harness/store.py`
- `backend/app/routers/harness.py`
- `backend/tests/strategy_harness/__init__.py`
- `backend/tests/strategy_harness/test_invariants.py`
- `backend/tests/strategy_harness/test_verifier.py`
- `backend/tests/strategy_harness/test_store.py`
- `backend/tests/test_harness_e2e.py`
- `frontend/src/pages/StrategyLab/Redirect.tsx`

**Modified:**
- `frontend/src/App.tsx`
- `frontend/src/pages/QuantGen/Home.tsx` (replaces existing landing page with gallery)
- `frontend/src/pages/QuantGen/Builder.tsx` (strip authoring loop)
- `frontend/src/pages/QuantGen/index.tsx`
- `frontend/src/pages/StrategyLab/index.tsx` (becomes redirect at Step 3)
- `frontend/src/components/shared/DriftAlertStrip.tsx` (add harness health + switch to verdicts at Step 3)
- `backend/app/main.py` (register harness router + lifespan watcher)
- `backend/app/routers/strategy_lab.py` (Step 3: remove `/strategy-classes` endpoint)

**Removed at Step 3:**
- `/api/strategy-lab/strategy-classes` endpoint (replaced by `/api/harness/verdicts`)
- The `StepSidebar`, `StepLibrary`, `StepBacktest`, `StepDeploy` components in `frontend/src/pages/StrategyLab/` and `frontend/src/components/strategy-lab/` (left in place but unused — cleaned up in a follow-up)