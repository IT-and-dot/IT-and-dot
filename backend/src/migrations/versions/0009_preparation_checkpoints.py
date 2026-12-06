"""Save fragment extraction results across preparation attempts."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "preparation_checkpoints",
        sa.Column("job_id", sa.BigInteger(), sa.ForeignKey("processing_jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("claims", JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("preparation_checkpoints")
