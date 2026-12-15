"""Add LangGraph multi-agent production runs, agent runs, creative artifacts, scene tasks, and dependencies."""

import sqlalchemy as sa
from alembic import op

revision = "0010_multi_agent_langgraph"
down_revision = "0009_studio_completion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "production_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("parent_run_id", sa.String(36), nullable=True),
        sa.Column("graph_name", sa.String(64), nullable=False),
        sa.Column("graph_version", sa.String(32), nullable=False),
        sa.Column("workflow_engine", sa.String(32), nullable=False),
        sa.Column("thread_id", sa.String(160), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("current_node", sa.String(64), nullable=True),
        sa.Column("feature_flags", sa.JSON(), nullable=False),
        sa.Column("model_policy", sa.JSON(), nullable=False),
        sa.Column("budget_snapshot", sa.JSON(), nullable=False),
        sa.Column("checkpoint_meta", sa.JSON(), nullable=False),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "thread_id"),
    )
    op.create_index("ix_production_runs_workspace_id", "production_runs", ["workspace_id"])
    op.create_index("ix_production_runs_project_id", "production_runs", ["project_id"])
    op.create_index("ix_production_runs_job_id", "production_runs", ["job_id"])
    op.create_index("ix_production_runs_thread_id", "production_runs", ["thread_id"])
    op.create_index("ix_production_runs_status", "production_runs", ["status"])

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("production_run_id", sa.String(36), sa.ForeignKey("production_runs.id"), nullable=False),
        sa.Column("agent_id", sa.String(64), nullable=False),
        sa.Column("agent_version", sa.String(32), nullable=False),
        sa.Column("scene_id", sa.String(80), nullable=True),
        sa.Column("node_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(40), nullable=True),
        sa.Column("model", sa.String(200), nullable=True),
        sa.Column("reasoning_effort", sa.String(32), nullable=True),
        sa.Column("skill_versions", sa.JSON(), nullable=False),
        sa.Column("input_hashes", sa.JSON(), nullable=False),
        sa.Column("output_artifact_ids", sa.JSON(), nullable=False),
        sa.Column("tool_calls", sa.JSON(), nullable=False),
        sa.Column("usage", sa.JSON(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("actual_cost_usd", sa.Float(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_agent_runs_workspace_id", "agent_runs", ["workspace_id"])
    op.create_index("ix_agent_runs_production_run_id", "agent_runs", ["production_run_id"])
    op.create_index("ix_agent_runs_agent_id", "agent_runs", ["agent_id"])
    op.create_index("ix_agent_runs_scene_id", "agent_runs", ["scene_id"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])

    op.create_table(
        "creative_artifacts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("production_run_id", sa.String(36), sa.ForeignKey("production_runs.id"), nullable=False),
        sa.Column("agent_run_id", sa.String(36), sa.ForeignKey("agent_runs.id"), nullable=True),
        sa.Column("scene_id", sa.String(80), nullable=True),
        sa.Column("scene_key", sa.String(80), nullable=False),
        sa.Column("artifact_type", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.String(24), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(120), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("producer_agent", sa.String(64), nullable=False),
        sa.Column("parent_artifact_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("production_run_id", "artifact_type", "scene_key", "version_number"),
    )
    op.create_index("ix_creative_artifacts_workspace_id", "creative_artifacts", ["workspace_id"])
    op.create_index("ix_creative_artifacts_project_id", "creative_artifacts", ["project_id"])
    op.create_index("ix_creative_artifacts_job_id", "creative_artifacts", ["job_id"])
    op.create_index("ix_creative_artifacts_production_run_id", "creative_artifacts", ["production_run_id"])
    op.create_index("ix_creative_artifacts_agent_run_id", "creative_artifacts", ["agent_run_id"])
    op.create_index("ix_creative_artifacts_scene_id", "creative_artifacts", ["scene_id"])
    op.create_index("ix_creative_artifacts_artifact_type", "creative_artifacts", ["artifact_type"])
    op.create_index("ix_creative_artifacts_content_hash", "creative_artifacts", ["content_hash"])

    op.create_table(
        "scene_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("production_run_id", sa.String(36), sa.ForeignKey("production_runs.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("scene_id", sa.String(80), nullable=False),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("task_key", sa.String(128), nullable=False),
        sa.Column("dependency_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease_owner", sa.String(36), nullable=True),
        sa.Column("lease_until", sa.String(40), nullable=True),
        sa.Column("next_at", sa.String(40), nullable=False),
        sa.Column("output_artifact_id", sa.String(36), nullable=True),
        sa.Column("render_storage_key", sa.String(120), nullable=True),
        sa.Column("render_sha256", sa.String(64), nullable=True),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("production_run_id", "scene_id", "stage"),
    )
    op.create_index("ix_scene_tasks_workspace_id", "scene_tasks", ["workspace_id"])
    op.create_index("ix_scene_tasks_production_run_id", "scene_tasks", ["production_run_id"])
    op.create_index("ix_scene_tasks_job_id", "scene_tasks", ["job_id"])
    op.create_index("ix_scene_tasks_scene_id", "scene_tasks", ["scene_id"])
    op.create_index("ix_scene_tasks_status", "scene_tasks", ["status"])

    op.create_table(
        "artifact_dependencies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("production_run_id", sa.String(36), sa.ForeignKey("production_runs.id"), nullable=False),
        sa.Column("upstream_artifact_id", sa.String(36), sa.ForeignKey("creative_artifacts.id"), nullable=False),
        sa.Column("consumer_artifact_id", sa.String(36), sa.ForeignKey("creative_artifacts.id"), nullable=False),
        sa.Column("consumer_scene_id", sa.String(80), nullable=True),
        sa.Column("dependency_kind", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_artifact_dependencies_workspace_id", "artifact_dependencies", ["workspace_id"])
    op.create_index("ix_artifact_dependencies_production_run_id", "artifact_dependencies", ["production_run_id"])
    op.create_index("ix_artifact_dependencies_upstream_artifact_id", "artifact_dependencies", ["upstream_artifact_id"])
    op.create_index("ix_artifact_dependencies_consumer_artifact_id", "artifact_dependencies", ["consumer_artifact_id"])


def downgrade() -> None:
    op.drop_index("ix_artifact_dependencies_consumer_artifact_id", table_name="artifact_dependencies")
    op.drop_index("ix_artifact_dependencies_upstream_artifact_id", table_name="artifact_dependencies")
    op.drop_index("ix_artifact_dependencies_production_run_id", table_name="artifact_dependencies")
    op.drop_index("ix_artifact_dependencies_workspace_id", table_name="artifact_dependencies")
    op.drop_table("artifact_dependencies")

    op.drop_index("ix_scene_tasks_status", table_name="scene_tasks")
    op.drop_index("ix_scene_tasks_scene_id", table_name="scene_tasks")
    op.drop_index("ix_scene_tasks_job_id", table_name="scene_tasks")
    op.drop_index("ix_scene_tasks_production_run_id", table_name="scene_tasks")
    op.drop_index("ix_scene_tasks_workspace_id", table_name="scene_tasks")
    op.drop_table("scene_tasks")

    op.drop_index("ix_creative_artifacts_content_hash", table_name="creative_artifacts")
    op.drop_index("ix_creative_artifacts_artifact_type", table_name="creative_artifacts")
    op.drop_index("ix_creative_artifacts_scene_id", table_name="creative_artifacts")
    op.drop_index("ix_creative_artifacts_agent_run_id", table_name="creative_artifacts")
    op.drop_index("ix_creative_artifacts_production_run_id", table_name="creative_artifacts")
    op.drop_index("ix_creative_artifacts_job_id", table_name="creative_artifacts")
    op.drop_index("ix_creative_artifacts_project_id", table_name="creative_artifacts")
    op.drop_index("ix_creative_artifacts_workspace_id", table_name="creative_artifacts")
    op.drop_table("creative_artifacts")

    op.drop_index("ix_agent_runs_status", table_name="agent_runs")
    op.drop_index("ix_agent_runs_scene_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_agent_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_production_run_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_workspace_id", table_name="agent_runs")
    op.drop_table("agent_runs")

    op.drop_index("ix_production_runs_status", table_name="production_runs")
    op.drop_index("ix_production_runs_thread_id", table_name="production_runs")
    op.drop_index("ix_production_runs_job_id", table_name="production_runs")
    op.drop_index("ix_production_runs_project_id", table_name="production_runs")
    op.drop_index("ix_production_runs_workspace_id", table_name="production_runs")
    op.drop_table("production_runs")
