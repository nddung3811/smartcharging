from migrations.versions import f03600000011_add_optimization_runs as migration
from src.db.models.verified_decision import OptimizationRun, VerifiedOffer


def test_m9_migration_adds_optimization_audit_and_offer_link() -> None:
    assert migration.revision == "f03600000011"
    assert migration.down_revision == "f03600000010"
    assert {
        "input_snapshot",
        "input_hash",
        "network_snapshot_version",
        "objective_version",
        "duration_ms",
        "error_code",
        "solver_metadata",
        "result_summary",
    } <= set(OptimizationRun.__table__.columns.keys())
    assert "optimization_run_id" in VerifiedOffer.__table__.columns
