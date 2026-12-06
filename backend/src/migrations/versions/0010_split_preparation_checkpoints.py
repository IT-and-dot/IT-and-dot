"""Resume extraction of split fragments after a temporary failure."""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("preparation_checkpoints", sa.Column("next_part", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("preparation_checkpoints", "next_part")
