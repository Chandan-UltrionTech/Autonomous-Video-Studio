"""Add multi-platform delivery, cost intelligence, skills lifecycle, durable outbox, and capacity lease tables."""

import sqlalchemy as sa
from alembic import op

revision = "0011_production_readiness"
down_revision = "0010_multi_agent_langgraph"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_profiles",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("surface", sa.String(40), nullable=False),
        sa.Column("spec_version", sa.String(32), nullable=False),
        sa.Column("effective_date", sa.String(40), nullable=False),
        sa.Column("last_verified_at", sa.String(40), nullable=False),
        sa.Column("source_urls", sa.JSON(), nullable=False),
        sa.Column("accepted_constraints", sa.JSON(), nullable=False),
        sa.Column("recommended_output", sa.JSON(), nullable=False),
        sa.Column("cover_rules", sa.JSON(), nullable=False),
        sa.Column("safe_zone_rules", sa.JSON(), nullable=False),
        sa.Column("account_requirements", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("profile_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("platform", "surface", "spec_version"),
    )
    op.create_index("ix_platform_profiles_platform", "platform_profiles", ["platform"])
    op.create_index("ix_platform_profiles_surface", "platform_profiles", ["surface"])
    op.create_index("ix_platform_profiles_status", "platform_profiles", ["status"])

    op.create_table(
        "production_targets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("platform_profile_id", sa.String(64), sa.ForeignKey("platform_profiles.id"), nullable=False),
        sa.Column("profile_snapshot", sa.JSON(), nullable=False),
        sa.Column("profile_snapshot_hash", sa.String(64), nullable=False),
        sa.Column("publish_account_id", sa.String(36), sa.ForeignKey("publish_accounts.id"), nullable=True),
        sa.Column("export_only", sa.Boolean(), nullable=False),
        sa.Column("desired_metadata", sa.JSON(), nullable=False),
        sa.Column("selection_order", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_production_targets_workspace_id", "production_targets", ["workspace_id"])
    op.create_index("ix_production_targets_job_id", "production_targets", ["job_id"])
    op.create_index("ix_production_targets_platform_profile_id", "production_targets", ["platform_profile_id"])
    op.create_index("ix_production_targets_publish_account_id", "production_targets", ["publish_account_id"])
    op.create_index("ix_production_targets_status", "production_targets", ["status"])

    op.create_table(
        "output_plans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("source_contract_hash", sa.String(64), nullable=False),
        sa.Column("creative_plan_hash", sa.String(64), nullable=True),
        sa.Column("targets_hash", sa.String(64), nullable=False),
        sa.Column("plan_json", sa.JSON(), nullable=False),
        sa.Column("immutable_digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("job_id"),
    )
    op.create_index("ix_output_plans_workspace_id", "output_plans", ["workspace_id"])
    op.create_index("ix_output_plans_job_id", "output_plans", ["job_id"])
    op.create_index("ix_output_plans_immutable_digest", "output_plans", ["immutable_digest"])

    op.create_table(
        "delivery_sets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("source_version_id", sa.String(36), sa.ForeignKey("versions.id"), nullable=False),
        sa.Column("set_number", sa.Integer(), nullable=False),
        sa.Column("manifest_json", sa.JSON(), nullable=False),
        sa.Column("manifest_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("job_id", "set_number"),
    )
    op.create_index("ix_delivery_sets_workspace_id", "delivery_sets", ["workspace_id"])
    op.create_index("ix_delivery_sets_job_id", "delivery_sets", ["job_id"])
    op.create_index("ix_delivery_sets_source_version_id", "delivery_sets", ["source_version_id"])
    op.create_index("ix_delivery_sets_manifest_sha256", "delivery_sets", ["manifest_sha256"])
    op.create_index("ix_delivery_sets_status", "delivery_sets", ["status"])

    op.create_table(
        "delivery_variants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("delivery_set_id", sa.String(36), sa.ForeignKey("delivery_sets.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("source_version_id", sa.String(36), sa.ForeignKey("versions.id"), nullable=False),
        sa.Column("target_id", sa.String(36), sa.ForeignKey("production_targets.id"), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("surface", sa.String(40), nullable=False),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("publish_accounts.id"), nullable=True),
        sa.Column("profile_snapshot_hash", sa.String(64), nullable=False),
        sa.Column("adaptation_strategy", sa.String(32), nullable=False),
        sa.Column("render_fingerprint", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(120), nullable=False),
        sa.Column("media_sha256", sa.String(64), nullable=False),
        sa.Column("cover_storage_key", sa.String(120), nullable=True),
        sa.Column("cover_sha256", sa.String(64), nullable=True),
        sa.Column("captions_storage_key", sa.String(120), nullable=True),
        sa.Column("captions_sha256", sa.String(64), nullable=True),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("fps", sa.Float(), nullable=False),
        sa.Column("codec", sa.String(32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("audio_attributes", sa.JSON(), nullable=False),
        sa.Column("qa_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("metadata_sha256", sa.String(64), nullable=False),
        sa.Column("publish_eligible", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("delivery_set_id", "target_id"),
    )
    op.create_index("ix_delivery_variants_workspace_id", "delivery_variants", ["workspace_id"])
    op.create_index("ix_delivery_variants_delivery_set_id", "delivery_variants", ["delivery_set_id"])
    op.create_index("ix_delivery_variants_job_id", "delivery_variants", ["job_id"])
    op.create_index("ix_delivery_variants_source_version_id", "delivery_variants", ["source_version_id"])
    op.create_index("ix_delivery_variants_target_id", "delivery_variants", ["target_id"])
    op.create_index("ix_delivery_variants_platform", "delivery_variants", ["platform"])
    op.create_index("ix_delivery_variants_account_id", "delivery_variants", ["account_id"])
    op.create_index("ix_delivery_variants_render_fingerprint", "delivery_variants", ["render_fingerprint"])
    op.create_index("ix_delivery_variants_media_sha256", "delivery_variants", ["media_sha256"])
    op.create_index("ix_delivery_variants_status", "delivery_variants", ["status"])

    op.create_table(
        "delivery_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("delivery_set_id", sa.String(36), sa.ForeignKey("delivery_sets.id"), nullable=False),
        sa.Column("variant_id", sa.String(36), sa.ForeignKey("delivery_variants.id"), nullable=False),
        sa.Column("target_id", sa.String(36), sa.ForeignKey("production_targets.id"), nullable=False),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("publish_accounts.id"), nullable=True),
        sa.Column("asset_hash", sa.String(64), nullable=False),
        sa.Column("metadata_hash", sa.String(64), nullable=False),
        sa.Column("source_version_hash", sa.String(64), nullable=False),
        sa.Column("schedule_hash", sa.String(64), nullable=False),
        sa.Column("reviewer_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column("comments", sa.Text(), nullable=False),
        sa.Column("release", sa.JSON(), nullable=True),
        sa.Column("revoked_at", sa.String(40), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("variant_id", "idempotency_key"),
    )
    op.create_index("ix_delivery_approvals_workspace_id", "delivery_approvals", ["workspace_id"])
    op.create_index("ix_delivery_approvals_delivery_set_id", "delivery_approvals", ["delivery_set_id"])
    op.create_index("ix_delivery_approvals_variant_id", "delivery_approvals", ["variant_id"])
    op.create_index("ix_delivery_approvals_target_id", "delivery_approvals", ["target_id"])
    op.create_index("ix_delivery_approvals_account_id", "delivery_approvals", ["account_id"])

    op.add_column(
        "publications",
        sa.Column("delivery_variant_id", sa.String(36), sa.ForeignKey("delivery_variants.id"), nullable=True),
        inline_references=True,
    )
    op.add_column(
        "publications",
        sa.Column("outbox_message_id", sa.String(36), nullable=True),
    )
    op.create_index("ix_publications_delivery_variant_id", "publications", ["delivery_variant_id"])

    op.create_table(
        "price_cards",
        sa.Column("id", sa.String(96), primary_key=True),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("capability", sa.String(40), nullable=False),
        sa.Column("tariff_unit", sa.String(40), nullable=False),
        sa.Column("input_micro_usd", sa.BigInteger(), nullable=True),
        sa.Column("output_micro_usd", sa.BigInteger(), nullable=True),
        sa.Column("cached_read_micro_usd", sa.BigInteger(), nullable=True),
        sa.Column("cached_write_micro_usd", sa.BigInteger(), nullable=True),
        sa.Column("fixed_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("region", sa.String(40), nullable=False),
        sa.Column("tier", sa.String(40), nullable=False),
        sa.Column("effective_from", sa.String(40), nullable=False),
        sa.Column("effective_until", sa.String(40), nullable=True),
        sa.Column("source_url", sa.String(500), nullable=False),
        sa.Column("verified_at", sa.String(40), nullable=False),
        sa.Column("verified_status", sa.String(32), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_price_cards_provider", "price_cards", ["provider"])
    op.create_index("ix_price_cards_model", "price_cards", ["model"])
    op.create_index("ix_price_cards_capability", "price_cards", ["capability"])
    op.create_index("ix_price_cards_effective_from", "price_cards", ["effective_from"])

    op.create_table(
        "production_quotes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("quote_hash", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("request_snapshot", sa.JSON(), nullable=False),
        sa.Column("targets_snapshot", sa.JSON(), nullable=False),
        sa.Column("model_policy_snapshot", sa.JSON(), nullable=False),
        sa.Column("tariff_snapshot", sa.JSON(), nullable=False),
        sa.Column("low_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("expected_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("conservative_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("shared_expected_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("incremental_expected_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("unknown_components", sa.JSON(), nullable=False),
        sa.Column("assumptions", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(32), nullable=False),
        sa.Column("ceiling_micro_usd", sa.BigInteger(), nullable=True),
        sa.Column("authorization_status", sa.String(32), nullable=False),
        sa.Column("authorized_by", sa.String(36), nullable=True),
        sa.Column("authorized_at", sa.String(40), nullable=True),
        sa.Column("expires_at", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_production_quotes_workspace_id", "production_quotes", ["workspace_id"])
    op.create_index("ix_production_quotes_project_id", "production_quotes", ["project_id"])
    op.create_index("ix_production_quotes_quote_hash", "production_quotes", ["quote_hash"])
    op.create_index("ix_production_quotes_request_hash", "production_quotes", ["request_hash"])
    op.create_index("ix_production_quotes_authorization_status", "production_quotes", ["authorization_status"])

    op.create_table(
        "workspace_budgets",
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("daily_cap_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )

    op.create_table(
        "budget_reservations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("quote_id", sa.String(36), sa.ForeignKey("production_quotes.id"), nullable=True),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("reserved_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("committed_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("settled_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("released_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "idempotency_key"),
    )
    op.create_index("ix_budget_reservations_workspace_id", "budget_reservations", ["workspace_id"])
    op.create_index("ix_budget_reservations_project_id", "budget_reservations", ["project_id"])
    op.create_index("ix_budget_reservations_job_id", "budget_reservations", ["job_id"])
    op.create_index("ix_budget_reservations_quote_id", "budget_reservations", ["quote_id"])
    op.create_index("ix_budget_reservations_status", "budget_reservations", ["status"])

    op.create_table(
        "budget_movements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("reservation_id", sa.String(36), sa.ForeignKey("budget_reservations.id"), nullable=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("movement_type", sa.String(32), nullable=False),
        sa.Column("amount_micro_usd", sa.BigInteger(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "idempotency_key"),
    )
    op.create_index("ix_budget_movements_workspace_id", "budget_movements", ["workspace_id"])
    op.create_index("ix_budget_movements_reservation_id", "budget_movements", ["reservation_id"])
    op.create_index("ix_budget_movements_job_id", "budget_movements", ["job_id"])
    op.create_index("ix_budget_movements_movement_type", "budget_movements", ["movement_type"])

    op.create_table(
        "billable_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("operation_id", sa.String(36), sa.ForeignKey("provider_operations.id"), nullable=True),
        sa.Column("target_id", sa.String(36), nullable=True),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model", sa.String(160), nullable=True),
        sa.Column("stage", sa.String(40), nullable=False),
        sa.Column("provider_request_id", sa.String(200), nullable=True),
        sa.Column("event_key", sa.String(160), nullable=False),
        sa.Column("usage_metrics", sa.JSON(), nullable=False),
        sa.Column("cost_micro_usd", sa.BigInteger(), nullable=True),
        sa.Column("cost_basis", sa.String(32), nullable=False),
        sa.Column("tariff_version", sa.String(64), nullable=True),
        sa.Column("reconciliation_version", sa.Integer(), nullable=False),
        sa.Column("allocation_scope", sa.String(32), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "event_key"),
    )
    op.create_index("ix_billable_events_workspace_id", "billable_events", ["workspace_id"])
    op.create_index("ix_billable_events_project_id", "billable_events", ["project_id"])
    op.create_index("ix_billable_events_job_id", "billable_events", ["job_id"])
    op.create_index("ix_billable_events_operation_id", "billable_events", ["operation_id"])
    op.create_index("ix_billable_events_target_id", "billable_events", ["target_id"])
    op.create_index("ix_billable_events_provider", "billable_events", ["provider"])
    op.create_index("ix_billable_events_stage", "billable_events", ["stage"])
    op.create_index("ix_billable_events_state", "billable_events", ["state"])
    op.create_index("ix_billable_events_created_at", "billable_events", ["created_at"])

    op.create_table(
        "skill_packages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(1024), nullable=False),
        sa.Column("scope", sa.String(24), nullable=False),
        sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("license", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("active_version_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "slug"),
    )
    op.create_index("ix_skill_packages_workspace_id", "skill_packages", ["workspace_id"])
    op.create_index("ix_skill_packages_slug", "skill_packages", ["slug"])
    op.create_index("ix_skill_packages_status", "skill_packages", ["status"])

    op.create_table(
        "skill_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("package_id", sa.String(36), sa.ForeignKey("skill_packages.id"), nullable=False),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("version_label", sa.String(32), nullable=False),
        sa.Column("package_sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(120), nullable=False),
        sa.Column("frontmatter", sa.JSON(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("file_manifest", sa.JSON(), nullable=False),
        sa.Column("has_scripts", sa.Boolean(), nullable=False),
        sa.Column("execution_policy", sa.String(32), nullable=False),
        sa.Column("security_warnings", sa.JSON(), nullable=False),
        sa.Column("compatible_providers", sa.JSON(), nullable=False),
        sa.Column("supported_roles", sa.JSON(), nullable=False),
        sa.Column("approval_status", sa.String(24), nullable=False),
        sa.Column("approved_by", sa.String(36), nullable=True),
        sa.Column("approved_at", sa.String(40), nullable=True),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("package_id", "version_number"),
    )
    op.create_index("ix_skill_versions_package_id", "skill_versions", ["package_id"])
    op.create_index("ix_skill_versions_workspace_id", "skill_versions", ["workspace_id"])
    op.create_index("ix_skill_versions_package_sha256", "skill_versions", ["package_sha256"])

    op.create_table(
        "skill_role_assignments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("package_id", sa.String(36), sa.ForeignKey("skill_packages.id"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("skill_versions.id"), nullable=False),
        sa.Column("role", sa.String(40), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "project_id", "package_id", "role"),
    )
    op.create_index("ix_skill_role_assignments_workspace_id", "skill_role_assignments", ["workspace_id"])
    op.create_index("ix_skill_role_assignments_project_id", "skill_role_assignments", ["project_id"])
    op.create_index("ix_skill_role_assignments_package_id", "skill_role_assignments", ["package_id"])
    op.create_index("ix_skill_role_assignments_role", "skill_role_assignments", ["role"])

    op.create_table(
        "outbox_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("operation_type", sa.String(48), nullable=False),
        sa.Column("aggregate_id", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_at", sa.String(40), nullable=False),
        sa.Column("lease_owner", sa.String(36), nullable=True),
        sa.Column("lease_until", sa.String(40), nullable=True),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "operation_type", "idempotency_key"),
    )
    op.create_index("ix_outbox_messages_workspace_id", "outbox_messages", ["workspace_id"])
    op.create_index("ix_outbox_messages_operation_type", "outbox_messages", ["operation_type"])
    op.create_index("ix_outbox_messages_aggregate_id", "outbox_messages", ["aggregate_id"])
    op.create_index("ix_outbox_messages_status", "outbox_messages", ["status"])
    op.create_index("ix_outbox_messages_next_at", "outbox_messages", ["next_at"])

    op.create_table(
        "resource_leases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=True),
        sa.Column("resource_kind", sa.String(32), nullable=False),
        sa.Column("resource_key", sa.String(120), nullable=False),
        sa.Column("holder_id", sa.String(64), nullable=False),
        sa.Column("lease_until", sa.String(40), nullable=False),
        sa.Column("heartbeat_at", sa.String(40), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("resource_kind", "resource_key"),
    )
    op.create_index("ix_resource_leases_workspace_id", "resource_leases", ["workspace_id"])
    op.create_index("ix_resource_leases_resource_kind", "resource_leases", ["resource_kind"])
    op.create_index("ix_resource_leases_resource_key", "resource_leases", ["resource_key"])
    op.create_index("ix_resource_leases_holder_id", "resource_leases", ["holder_id"])
    op.create_index("ix_resource_leases_lease_until", "resource_leases", ["lease_until"])


def downgrade() -> None:
    op.drop_index("ix_resource_leases_lease_until", table_name="resource_leases")
    op.drop_index("ix_resource_leases_holder_id", table_name="resource_leases")
    op.drop_index("ix_resource_leases_resource_key", table_name="resource_leases")
    op.drop_index("ix_resource_leases_resource_kind", table_name="resource_leases")
    op.drop_index("ix_resource_leases_workspace_id", table_name="resource_leases")
    op.drop_table("resource_leases")

    op.drop_index("ix_outbox_messages_next_at", table_name="outbox_messages")
    op.drop_index("ix_outbox_messages_status", table_name="outbox_messages")
    op.drop_index("ix_outbox_messages_aggregate_id", table_name="outbox_messages")
    op.drop_index("ix_outbox_messages_operation_type", table_name="outbox_messages")
    op.drop_index("ix_outbox_messages_workspace_id", table_name="outbox_messages")
    op.drop_table("outbox_messages")

    op.drop_index("ix_skill_role_assignments_role", table_name="skill_role_assignments")
    op.drop_index("ix_skill_role_assignments_package_id", table_name="skill_role_assignments")
    op.drop_index("ix_skill_role_assignments_project_id", table_name="skill_role_assignments")
    op.drop_index("ix_skill_role_assignments_workspace_id", table_name="skill_role_assignments")
    op.drop_table("skill_role_assignments")

    op.drop_index("ix_skill_versions_package_sha256", table_name="skill_versions")
    op.drop_index("ix_skill_versions_workspace_id", table_name="skill_versions")
    op.drop_index("ix_skill_versions_package_id", table_name="skill_versions")
    op.drop_table("skill_versions")

    op.drop_index("ix_skill_packages_status", table_name="skill_packages")
    op.drop_index("ix_skill_packages_slug", table_name="skill_packages")
    op.drop_index("ix_skill_packages_workspace_id", table_name="skill_packages")
    op.drop_table("skill_packages")

    op.drop_index("ix_billable_events_created_at", table_name="billable_events")
    op.drop_index("ix_billable_events_state", table_name="billable_events")
    op.drop_index("ix_billable_events_stage", table_name="billable_events")
    op.drop_index("ix_billable_events_provider", table_name="billable_events")
    op.drop_index("ix_billable_events_target_id", table_name="billable_events")
    op.drop_index("ix_billable_events_operation_id", table_name="billable_events")
    op.drop_index("ix_billable_events_job_id", table_name="billable_events")
    op.drop_index("ix_billable_events_project_id", table_name="billable_events")
    op.drop_index("ix_billable_events_workspace_id", table_name="billable_events")
    op.drop_table("billable_events")

    op.drop_index("ix_budget_movements_movement_type", table_name="budget_movements")
    op.drop_index("ix_budget_movements_job_id", table_name="budget_movements")
    op.drop_index("ix_budget_movements_reservation_id", table_name="budget_movements")
    op.drop_index("ix_budget_movements_workspace_id", table_name="budget_movements")
    op.drop_table("budget_movements")

    op.drop_index("ix_budget_reservations_status", table_name="budget_reservations")
    op.drop_index("ix_budget_reservations_quote_id", table_name="budget_reservations")
    op.drop_index("ix_budget_reservations_job_id", table_name="budget_reservations")
    op.drop_index("ix_budget_reservations_project_id", table_name="budget_reservations")
    op.drop_index("ix_budget_reservations_workspace_id", table_name="budget_reservations")
    op.drop_table("budget_reservations")

    op.drop_table("workspace_budgets")

    op.drop_index("ix_production_quotes_authorization_status", table_name="production_quotes")
    op.drop_index("ix_production_quotes_request_hash", table_name="production_quotes")
    op.drop_index("ix_production_quotes_quote_hash", table_name="production_quotes")
    op.drop_index("ix_production_quotes_project_id", table_name="production_quotes")
    op.drop_index("ix_production_quotes_workspace_id", table_name="production_quotes")
    op.drop_table("production_quotes")

    op.drop_index("ix_price_cards_effective_from", table_name="price_cards")
    op.drop_index("ix_price_cards_capability", table_name="price_cards")
    op.drop_index("ix_price_cards_model", table_name="price_cards")
    op.drop_index("ix_price_cards_provider", table_name="price_cards")
    op.drop_table("price_cards")

    op.drop_index("ix_publications_delivery_variant_id", table_name="publications")
    op.drop_column("publications", "outbox_message_id")
    op.drop_column("publications", "delivery_variant_id")

    op.drop_index("ix_delivery_approvals_account_id", table_name="delivery_approvals")
    op.drop_index("ix_delivery_approvals_target_id", table_name="delivery_approvals")
    op.drop_index("ix_delivery_approvals_variant_id", table_name="delivery_approvals")
    op.drop_index("ix_delivery_approvals_delivery_set_id", table_name="delivery_approvals")
    op.drop_index("ix_delivery_approvals_workspace_id", table_name="delivery_approvals")
    op.drop_table("delivery_approvals")

    op.drop_index("ix_delivery_variants_status", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_media_sha256", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_render_fingerprint", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_account_id", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_platform", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_target_id", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_source_version_id", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_job_id", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_delivery_set_id", table_name="delivery_variants")
    op.drop_index("ix_delivery_variants_workspace_id", table_name="delivery_variants")
    op.drop_table("delivery_variants")

    op.drop_index("ix_delivery_sets_status", table_name="delivery_sets")
    op.drop_index("ix_delivery_sets_manifest_sha256", table_name="delivery_sets")
    op.drop_index("ix_delivery_sets_source_version_id", table_name="delivery_sets")
    op.drop_index("ix_delivery_sets_job_id", table_name="delivery_sets")
    op.drop_index("ix_delivery_sets_workspace_id", table_name="delivery_sets")
    op.drop_table("delivery_sets")

    op.drop_index("ix_output_plans_immutable_digest", table_name="output_plans")
    op.drop_index("ix_output_plans_job_id", table_name="output_plans")
    op.drop_index("ix_output_plans_workspace_id", table_name="output_plans")
    op.drop_table("output_plans")

    op.drop_index("ix_production_targets_status", table_name="production_targets")
    op.drop_index("ix_production_targets_publish_account_id", table_name="production_targets")
    op.drop_index("ix_production_targets_platform_profile_id", table_name="production_targets")
    op.drop_index("ix_production_targets_job_id", table_name="production_targets")
    op.drop_index("ix_production_targets_workspace_id", table_name="production_targets")
    op.drop_table("production_targets")

    op.drop_index("ix_platform_profiles_status", table_name="platform_profiles")
    op.drop_index("ix_platform_profiles_surface", table_name="platform_profiles")
    op.drop_index("ix_platform_profiles_platform", table_name="platform_profiles")
    op.drop_table("platform_profiles")
