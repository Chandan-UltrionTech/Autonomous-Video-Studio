"""Link standalone intelligence charges to durable reservations."""

import sqlalchemy as sa
from alembic import op

revision = "0018_intelligence_finance"
down_revision = "0017_intelligence_operations"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("budget_reservations") as batch:
        batch.add_column(sa.Column("intelligence_operation_id", sa.String(36), nullable=True))
        batch.create_foreign_key("fk_reservation_intelligence", "intelligence_operations", ["intelligence_operation_id"], ["id"])
        batch.create_unique_constraint("uq_reservation_intelligence", ["intelligence_operation_id"])
    with op.batch_alter_table("provider_operations") as batch:
        batch.add_column(sa.Column("reservation_id", sa.String(36), nullable=True))
        batch.create_foreign_key("fk_provider_reservation", "budget_reservations", ["reservation_id"], ["id"])
        batch.create_index("ix_provider_operations_reservation_id", ["reservation_id"])


def downgrade():
    with op.batch_alter_table("provider_operations") as batch:
        batch.drop_index("ix_provider_operations_reservation_id")
        batch.drop_constraint("fk_provider_reservation", type_="foreignkey")
        batch.drop_column("reservation_id")
    with op.batch_alter_table("budget_reservations") as batch:
        batch.drop_constraint("uq_reservation_intelligence", type_="unique")
        batch.drop_constraint("fk_reservation_intelligence", type_="foreignkey")
        batch.drop_column("intelligence_operation_id")
