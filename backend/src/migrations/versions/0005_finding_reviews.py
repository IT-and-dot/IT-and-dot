"""Store the history of expert decisions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

review_decision = postgresql.ENUM(
    "accepted", "rejected", "edited", name="review_decision", create_type=False,
)


def upgrade() -> None:
    review_decision.create(op.get_bind(), checkfirst=False)
    op.create_table(
        "finding_reviews",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("finding_id", sa.BigInteger(), sa.ForeignKey("findings.id"), nullable=False),
        sa.Column("decision", review_decision, nullable=False),
        sa.Column("edited_proposal", sa.Text()),
        sa.Column("comment", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "(decision = 'edited') = (edited_proposal IS NOT NULL)",
            name="reviews_edited_proposal",
        ),
    )
    op.create_index("ix_finding_reviews_finding_created", "finding_reviews", ["finding_id", "created_at"])


def downgrade() -> None:
    op.drop_table("finding_reviews")
    review_decision.drop(op.get_bind(), checkfirst=False)
