"""Strategy verification harness.

Watches backend/app/services/strategies/ and runs a 5-step verification
harness on every .py file change. Verdicts are stored in SQLite and
exposed via /api/harness/*.
"""

# Imports are lazy so partial-install states (during incremental Phase 1
# rollout) don't break module load. Consumers should access symbols via
# explicit submodule imports, e.g.
#     from app.services.strategy_harness.verifier import verify_file