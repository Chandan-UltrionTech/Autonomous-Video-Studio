"""CP2 foundations: compound asset library, transfers, workspaces, tools, skill executions, experiments, candidates.

Additive. ``library_versions.asset_id`` becomes nullable so compound versions need no single media row; existing rows
keep their asset binding (legacy kind=media) and immutability triggers are re-created. Legacy media versions are
exposed as compound components by ``production_assets.library.backfill_legacy_media`` (reads existing verified
objects without rewriting them).
"""
import sqlalchemy as sa
from alembic import op

revision = "0020_cp2_foundations"
down_revision = "0019_library_versions"
branch_labels = None
depends_on = None

S36, NOW = sa.String(36), sa.String(40)


def _ws():
    return sa.Column("workspace_id", S36, sa.ForeignKey("workspaces.id"), nullable=False, index=True)


def _sqlite_immutable(table, key_cols):
    cond = " OR ".join(f"{c}=NEW.{c}" for c in key_cols)
    op.execute(f"""CREATE TRIGGER immutable_{table}_replace BEFORE INSERT ON {table}
                WHEN EXISTS(SELECT 1 FROM {table} WHERE {cond})
                BEGIN SELECT RAISE(ABORT, 'immutable {table}'); END""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER immutable_{table}_{action} BEFORE {action} ON {table}
                    BEGIN SELECT RAISE(ABORT, 'immutable {table}'); END""")


def upgrade():
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        op.execute("DROP TRIGGER immutable_library ON library_versions")
        op.alter_column("library_versions", "asset_id", existing_type=S36, nullable=True)
        op.add_column("library_versions", sa.Column("kind", sa.String(32), nullable=False, server_default=sa.text("'media'")))
        op.add_column("library_versions", sa.Column("manifest_digest", sa.String(64)))
        op.execute("""CREATE TRIGGER immutable_library BEFORE UPDATE OR DELETE ON library_versions
                    FOR EACH ROW EXECUTE FUNCTION avs_library_readonly()""")
    else:
        for name in ("immutable_library_replace", "immutable_library_UPDATE", "immutable_library_DELETE"):
            op.execute(f"DROP TRIGGER IF EXISTS {name}")
        with op.batch_alter_table("library_versions", recreate="always") as batch:
            batch.alter_column("asset_id", existing_type=S36, nullable=True)
            batch.add_column(sa.Column("kind", sa.String(32), nullable=False, server_default=sa.text("'media'")))
            batch.add_column(sa.Column("manifest_digest", sa.String(64)))
        op.execute("""CREATE TRIGGER immutable_library_replace BEFORE INSERT ON library_versions
                    WHEN EXISTS(SELECT 1 FROM library_versions WHERE id=NEW.id OR asset_id=NEW.asset_id
                        OR (workspace_id=NEW.workspace_id AND family_id=NEW.family_id AND number=NEW.number))
                    BEGIN SELECT RAISE(ABORT, 'immutable library version'); END""")
        for action in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER immutable_library_{action} BEFORE {action} ON library_versions
                        BEGIN SELECT RAISE(ABORT, 'immutable library version'); END""")

    op.add_column("skill_versions", sa.Column("lifecycle_state", sa.String(16)))
    op.add_column("skill_versions", sa.Column("source_ref", sa.JSON()))

    op.create_table(
        "asset_blobs", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("sha256", sa.String(64), nullable=False), sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("mime", sa.String(80), nullable=False), sa.Column("backend", sa.String(16), nullable=False),
        sa.Column("object_key", sa.String(400), nullable=False), sa.Column("variant", sa.String(32), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, index=True), sa.Column("created_at", NOW, nullable=False),
        sa.Column("verified_at", NOW), sa.UniqueConstraint("workspace_id", "sha256", "variant"))
    op.create_table(
        "asset_version_components", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("library_version_id", S36, sa.ForeignKey("library_versions.id"), nullable=False, index=True),
        sa.Column("blob_id", S36, sa.ForeignKey("asset_blobs.id"), nullable=False, index=True),
        sa.Column("relative_path", sa.String(200), nullable=False), sa.Column("role", sa.String(24), nullable=False),
        sa.Column("format", sa.String(16), nullable=False), sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False), sa.UniqueConstraint("library_version_id", "relative_path"))
    op.create_table(
        "asset_version_dependencies", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("from_version_id", S36, sa.ForeignKey("library_versions.id"), nullable=False, index=True),
        sa.Column("to_version_id", S36, sa.ForeignKey("library_versions.id"), nullable=False, index=True),
        sa.Column("relationship", sa.String(24), nullable=False), sa.Column("required", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("from_version_id", "to_version_id", "relationship"))
    op.create_table(
        "asset_version_manifests",
        sa.Column("library_version_id", S36, sa.ForeignKey("library_versions.id"), primary_key=True), _ws(),
        sa.Column("kind", sa.String(32), nullable=False, index=True), sa.Column("schema_version", sa.String(16), nullable=False),
        sa.Column("manifest_digest", sa.String(64), nullable=False), sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("compatibility", sa.JSON(), nullable=False), sa.Column("license_snapshot", sa.JSON(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False), sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("executable", sa.Boolean(), nullable=False),
        sa.Column("review_state", sa.String(16), nullable=False, index=True), sa.Column("created_at", NOW, nullable=False))
    op.create_table(
        "production_asset_bindings", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("job_id", S36, sa.ForeignKey("jobs.id"), nullable=False, index=True),
        sa.Column("production_run_id", S36, index=True), sa.Column("scene_id", sa.String(80)),
        sa.Column("library_version_id", S36, sa.ForeignKey("library_versions.id"), nullable=False, index=True),
        sa.Column("purpose", sa.String(120), nullable=False), sa.Column("destination", sa.String(200), nullable=False),
        sa.Column("dependency_hash", sa.String(64), nullable=False), sa.Column("created_at", NOW, nullable=False),
        sa.UniqueConstraint("job_id", "library_version_id", "destination"))
    op.create_table(
        "artifact_transfers", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("operation_key", sa.String(160), nullable=False), sa.Column("workspace_session_id", S36, index=True),
        sa.Column("connection_fingerprint", sa.String(64), nullable=False),
        sa.Column("blob_id", S36, sa.ForeignKey("asset_blobs.id")), sa.Column("library_version_id", S36),
        sa.Column("source_sha256", sa.String(64), nullable=False), sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("mime", sa.String(80), nullable=False), sa.Column("provider_id", sa.String(40), nullable=False),
        sa.Column("provider_file_id", sa.String(240)), sa.Column("provider_session_id", sa.String(240)),
        sa.Column("turn_id", sa.String(240)), sa.Column("destination", sa.String(300), nullable=False),
        sa.Column("state", sa.String(24), nullable=False, index=True), sa.Column("receipt", sa.JSON(), nullable=False),
        sa.Column("consumed_evidence", sa.JSON(), nullable=False), sa.Column("created_at", NOW, nullable=False),
        sa.Column("updated_at", NOW, nullable=False), sa.UniqueConstraint("workspace_id", "operation_key"))
    op.create_table(
        "workspace_sessions", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("job_id", S36, sa.ForeignKey("jobs.id"), nullable=False, index=True),
        sa.Column("production_run_id", S36), sa.Column("attempt_ref", sa.String(120), nullable=False),
        sa.Column("provider_id", sa.String(40), nullable=False), sa.Column("provider_session_id", sa.String(240)),
        sa.Column("provider_environment_id", sa.String(240)), sa.Column("policy_hash", sa.String(64), nullable=False),
        sa.Column("policy", sa.JSON(), nullable=False), sa.Column("capability_snapshot", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(24), nullable=False, index=True), sa.Column("current_checkpoint_id", S36),
        sa.Column("lease_owner", sa.String(64)), sa.Column("fence", sa.Integer(), nullable=False),
        sa.Column("turns_used", sa.Integer(), nullable=False), sa.Column("tool_calls_used", sa.Integer(), nullable=False),
        sa.Column("compute_seconds", sa.Float(), nullable=False), sa.Column("known_turn_ids", sa.JSON(), nullable=False),
        sa.Column("error", sa.JSON()), sa.Column("created_at", NOW, nullable=False),
        sa.Column("updated_at", NOW, nullable=False), sa.Column("expires_at", NOW),
        sa.UniqueConstraint("workspace_id", "job_id", "attempt_ref"))
    op.create_index("ix_workspace_sessions_provider", "workspace_sessions", ["provider_id", "provider_session_id"])
    op.create_table(
        "workspace_turns", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("session_id", S36, sa.ForeignKey("workspace_sessions.id"), nullable=False, index=True),
        sa.Column("sequence", sa.Integer(), nullable=False), sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False), sa.Column("provider_turn_id", sa.String(240)),
        sa.Column("task_sha256", sa.String(64), nullable=False), sa.Column("state", sa.String(32), nullable=False, index=True),
        sa.Column("event_cursor", sa.String(240)), sa.Column("usage", sa.JSON(), nullable=False),
        sa.Column("outputs", sa.JSON(), nullable=False), sa.Column("error", sa.JSON()),
        sa.Column("created_at", NOW, nullable=False), sa.Column("updated_at", NOW, nullable=False),
        sa.UniqueConstraint("session_id", "sequence"), sa.UniqueConstraint("session_id", "idempotency_key"))
    op.create_table(
        "workspace_checkpoints", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("session_id", S36, sa.ForeignKey("workspace_sessions.id"), nullable=False, index=True),
        sa.Column("turn_id", S36), sa.Column("blob_id", S36, sa.ForeignKey("asset_blobs.id")),
        sa.Column("sha256", sa.String(64), nullable=False), sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("created_at", NOW, nullable=False))
    op.create_table(
        "tool_definitions", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("name", sa.String(100), nullable=False), sa.Column("version", sa.String(32), nullable=False),
        sa.Column("schema_digest", sa.String(64), nullable=False), sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("source", sa.String(300), nullable=False), sa.Column("permissions", sa.JSON(), nullable=False),
        sa.Column("classification", sa.String(16), nullable=False), sa.Column("data_policy", sa.String(40), nullable=False),
        sa.Column("destinations", sa.JSON(), nullable=False), sa.Column("cost_model", sa.JSON(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False), sa.Column("max_bytes", sa.Integer(), nullable=False),
        sa.Column("sandbox_required", sa.Boolean(), nullable=False),
        sa.Column("approval_status", sa.String(24), nullable=False, index=True), sa.Column("approved_by", S36),
        sa.Column("definition", sa.JSON(), nullable=False), sa.Column("created_at", NOW, nullable=False),
        sa.UniqueConstraint("workspace_id", "name", "version"))
    op.create_table(
        "tool_invocations", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("job_id", S36, sa.ForeignKey("jobs.id"), nullable=False, index=True),
        sa.Column("production_run_id", S36), sa.Column("role", sa.String(40), nullable=False),
        sa.Column("call_id", sa.String(128), nullable=False),
        sa.Column("tool_definition_id", S36, sa.ForeignKey("tool_definitions.id"), nullable=False),
        sa.Column("tool_name", sa.String(100), nullable=False), sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("policy_hash", sa.String(64), nullable=False), sa.Column("fence", sa.Integer()),
        sa.Column("status", sa.String(24), nullable=False, index=True), sa.Column("result", sa.JSON()),
        sa.Column("usage", sa.JSON(), nullable=False), sa.Column("error_code", sa.String(60)),
        sa.Column("created_at", NOW, nullable=False), sa.Column("updated_at", NOW, nullable=False),
        sa.UniqueConstraint("workspace_id", "call_id"))
    op.create_table(
        "skill_executions", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("job_id", S36, sa.ForeignKey("jobs.id"), index=True),
        sa.Column("skill_version_id", S36, sa.ForeignKey("skill_versions.id"), nullable=False, index=True),
        sa.Column("package_sha256", sa.String(64), nullable=False), sa.Column("script_path", sa.String(240), nullable=False),
        sa.Column("script_sha256", sa.String(64), nullable=False), sa.Column("argv", sa.JSON(), nullable=False),
        sa.Column("input_hashes", sa.JSON(), nullable=False), sa.Column("environment_digest", sa.String(120), nullable=False),
        sa.Column("isolation", sa.String(40), nullable=False), sa.Column("output_hashes", sa.JSON(), nullable=False),
        sa.Column("exit_status", sa.Integer(), nullable=False), sa.Column("duration_seconds", sa.Float(), nullable=False),
        sa.Column("evidence_state", sa.String(16), nullable=False), sa.Column("scene_bindings", sa.JSON(), nullable=False),
        sa.Column("created_at", NOW, nullable=False))
    op.create_table(
        "experiments", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("production_run_id", S36, sa.ForeignKey("production_runs.id"), nullable=False, index=True),
        sa.Column("experiment_key", sa.String(128), nullable=False), sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("concept_id", sa.String(64)), sa.Column("scene_id", sa.String(80)),
        sa.Column("input_hash", sa.String(64), nullable=False), sa.Column("policy_hash", sa.String(64), nullable=False),
        sa.Column("operation_id", S36), sa.Column("parent_id", S36), sa.Column("runtime_candidate", sa.String(40)),
        sa.Column("status", sa.String(32), nullable=False, index=True), sa.Column("output_refs", sa.JSON(), nullable=False),
        sa.Column("evaluation_refs", sa.JSON(), nullable=False), sa.Column("cost_usd", sa.Float()),
        sa.Column("duration_ms", sa.Integer()), sa.Column("disposition", sa.String(24)),
        sa.Column("created_at", NOW, nullable=False), sa.Column("updated_at", NOW, nullable=False),
        sa.UniqueConstraint("production_run_id", "experiment_key"))
    op.create_table(
        "production_candidates", sa.Column("id", S36, primary_key=True), _ws(),
        sa.Column("production_run_id", S36, sa.ForeignKey("production_runs.id"), nullable=False, index=True),
        sa.Column("job_id", S36, sa.ForeignKey("jobs.id"), nullable=False, index=True),
        sa.Column("iteration", sa.Integer(), nullable=False), sa.Column("parent_candidate_id", S36),
        sa.Column("source_manifest_sha256", sa.String(64), nullable=False),
        sa.Column("video_sha256", sa.String(64), nullable=False), sa.Column("video_storage_key", sa.String(160)),
        sa.Column("stem_hashes", sa.JSON(), nullable=False), sa.Column("scene_hashes", sa.JSON(), nullable=False),
        sa.Column("runtime", sa.String(40), nullable=False), sa.Column("technical_qa", sa.JSON(), nullable=False),
        sa.Column("evaluations", sa.JSON(), nullable=False), sa.Column("costs", sa.JSON(), nullable=False),
        sa.Column("disposition", sa.String(24), nullable=False, index=True), sa.Column("created_at", NOW, nullable=False),
        sa.UniqueConstraint("production_run_id", "iteration"))
    op.create_table(
        "best_candidate_pointers",
        sa.Column("production_run_id", S36, sa.ForeignKey("production_runs.id"), primary_key=True), _ws(),
        sa.Column("candidate_id", S36, sa.ForeignKey("production_candidates.id"), nullable=False),
        sa.Column("fence", sa.Integer(), nullable=False), sa.Column("reason", sa.JSON(), nullable=False),
        sa.Column("updated_at", NOW, nullable=False))

    if dialect == "postgresql":
        op.execute("""CREATE FUNCTION avs_asset_readonly() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'immutable asset version metadata'; END; $$""")
        for table in ("asset_version_components", "asset_version_dependencies", "asset_version_manifests"):
            guard = "UPDATE OR DELETE"
            if table == "asset_version_manifests":
                # review_state is the only mutable field (quarantine -> available/rejected).
                op.execute("""CREATE FUNCTION avs_manifest_guard() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN IF TG_OP = 'DELETE' OR NEW.manifest_digest <> OLD.manifest_digest OR NEW.manifest::text <> OLD.manifest::text
                    THEN RAISE EXCEPTION 'immutable asset manifest'; END IF; RETURN NEW; END; $$""")
                op.execute(f"CREATE TRIGGER immutable_{table} BEFORE {guard} ON {table} FOR EACH ROW EXECUTE FUNCTION avs_manifest_guard()")
            else:
                op.execute(f"CREATE TRIGGER immutable_{table} BEFORE {guard} ON {table} FOR EACH ROW EXECUTE FUNCTION avs_asset_readonly()")
    else:
        _sqlite_immutable("asset_version_components", ["id"])
        _sqlite_immutable("asset_version_dependencies", ["id"])
        op.execute("""CREATE TRIGGER immutable_asset_version_manifests_UPDATE BEFORE UPDATE ON asset_version_manifests
                    WHEN NEW.manifest_digest <> OLD.manifest_digest OR NEW.manifest <> OLD.manifest
                    BEGIN SELECT RAISE(ABORT, 'immutable asset manifest'); END""")
        op.execute("""CREATE TRIGGER immutable_asset_version_manifests_DELETE BEFORE DELETE ON asset_version_manifests
                    BEGIN SELECT RAISE(ABORT, 'immutable asset manifest'); END""")


def downgrade():
    dialect = op.get_bind().dialect.name
    for table in ("best_candidate_pointers", "production_candidates", "experiments", "skill_executions",
                  "tool_invocations", "tool_definitions", "workspace_checkpoints", "workspace_turns"):
        op.drop_table(table)
    op.drop_index("ix_workspace_sessions_provider", table_name="workspace_sessions")
    for table in ("workspace_sessions", "artifact_transfers", "production_asset_bindings", "asset_version_manifests",
                  "asset_version_dependencies", "asset_version_components", "asset_blobs"):
        op.drop_table(table)
    if dialect == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS avs_asset_readonly()")
        op.execute("DROP FUNCTION IF EXISTS avs_manifest_guard()")
    op.drop_column("skill_versions", "source_ref")
    op.drop_column("skill_versions", "lifecycle_state")
    # Compound versions have no media row; refuse a lossy downgrade instead of deleting immutable history.
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM library_versions WHERE asset_id IS NULL")).scalar():
        raise RuntimeError("Compound library versions exist; downgrade would discard immutable history.")
    if dialect == "postgresql":
        op.execute("DROP TRIGGER immutable_library ON library_versions")
        op.drop_column("library_versions", "manifest_digest")
        op.drop_column("library_versions", "kind")
        op.alter_column("library_versions", "asset_id", existing_type=S36, nullable=False)
        op.execute("""CREATE TRIGGER immutable_library BEFORE UPDATE OR DELETE ON library_versions
                    FOR EACH ROW EXECUTE FUNCTION avs_library_readonly()""")
    else:
        for name in ("immutable_library_replace", "immutable_library_UPDATE", "immutable_library_DELETE"):
            op.execute(f"DROP TRIGGER IF EXISTS {name}")
        with op.batch_alter_table("library_versions", recreate="always") as batch:
            batch.drop_column("manifest_digest")
            batch.drop_column("kind")
            batch.alter_column("asset_id", existing_type=S36, nullable=False)
        op.execute("""CREATE TRIGGER immutable_library_replace BEFORE INSERT ON library_versions
                    WHEN EXISTS(SELECT 1 FROM library_versions WHERE id=NEW.id OR asset_id=NEW.asset_id
                        OR (workspace_id=NEW.workspace_id AND family_id=NEW.family_id AND number=NEW.number))
                    BEGIN SELECT RAISE(ABORT, 'immutable library version'); END""")
        for action in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER immutable_library_{action} BEFORE {action} ON library_versions
                        BEGIN SELECT RAISE(ABORT, 'immutable library version'); END""")
