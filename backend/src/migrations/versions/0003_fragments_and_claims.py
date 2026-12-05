"""Create document fragments and claims."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

fragment_kind = postgresql.ENUM(
    "text", "table", "drawing", "photograph", "other_image",
    name="fragment_kind", create_type=False,
)
claim_modality = postgresql.ENUM(
    "required", "permitted", "prohibited", name="claim_modality", create_type=False,
)


def upgrade() -> None:
    for enum in (fragment_kind, claim_modality):
        enum.create(op.get_bind(), checkfirst=False)

    op.create_table(
        "document_fragments",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("document_id", sa.BigInteger(), sa.ForeignKey("documents.id"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("kind", fragment_kind, nullable=False),
        sa.Column("section_label", sa.Text()),
        sa.Column("page_number", sa.Integer()),
        sa.Column("line_start", sa.Integer()),
        sa.Column("line_end", sa.Integer()),
        sa.Column("source_text", sa.Text()),
        sa.Column("image_s3_key", sa.Text()),
        sa.Column("page_region", postgresql.JSONB()),
        sa.UniqueConstraint("document_id", "ordinal"),
        sa.CheckConstraint("ordinal > 0", name="fragments_ordinal"),
        sa.CheckConstraint("page_number > 0", name="fragments_page_number"),
        sa.CheckConstraint("line_start > 0", name="fragments_line_start"),
        sa.CheckConstraint("source_text IS NOT NULL OR image_s3_key IS NOT NULL", name="fragments_have_content"),
        sa.CheckConstraint(
            "line_end IS NULL OR (line_start IS NOT NULL AND line_end >= line_start)",
            name="fragments_line_range",
        ),
        sa.CheckConstraint("page_region IS NULL OR page_number IS NOT NULL", name="fragments_region_has_page"),
    )
    op.create_table(
        "claims",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("fragment_id", sa.BigInteger(), sa.ForeignKey("document_fragments.id"), nullable=False),
        sa.Column("entity", sa.Text(), nullable=False),
        sa.Column("attribute", sa.Text(), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("unit", sa.Text()),
        sa.Column("modality", claim_modality),
        sa.Column("conditions", sa.Text()),
        sa.Column("quote", sa.Text(), nullable=False),
    )
    op.create_index("ix_claims_fragment_id", "claims", ["fragment_id"])


def downgrade() -> None:
    op.drop_table("claims")
    op.drop_table("document_fragments")
    for enum in (claim_modality, fragment_kind):
        enum.drop(op.get_bind(), checkfirst=False)
