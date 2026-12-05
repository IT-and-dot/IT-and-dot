"""Create comparison runs and their evidence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

finding_kind = postgresql.ENUM(
    "numeric_value", "measurement_units", "date_or_duration", "terminology",
    "revision_reference", "requirement_logic", "drawing", "photograph",
    name="finding_kind", create_type=False,
)
finding_outcome = postgresql.ENUM(
    "conflict", "compatible", "revision_changed", "insufficient_data",
    name="finding_outcome", create_type=False,
)
severity = postgresql.ENUM("low", "medium", "high", name="severity_level", create_type=False)


def upgrade() -> None:
    for enum in (finding_kind, finding_outcome, severity):
        enum.create(op.get_bind(), checkfirst=False)

    op.create_table(
        "comparisons",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("project_id", sa.BigInteger(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("analysis_date", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.Column("ruleset_version", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_comparisons_project_created", "comparisons", ["project_id", "created_at", "id"])
    op.create_table(
        "comparison_documents",
        sa.Column("comparison_id", sa.BigInteger(), sa.ForeignKey("comparisons.id"), primary_key=True),
        sa.Column("document_id", sa.BigInteger(), sa.ForeignKey("documents.id"), primary_key=True),
    )
    op.create_index("ix_comparison_documents_document_id", "comparison_documents", ["document_id"])
    op.create_foreign_key(
        "fk_processing_jobs_comparison_id", "processing_jobs", "comparisons", ["comparison_id"], ["id"],
    )

    op.create_table(
        "findings",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("comparison_id", sa.BigInteger(), sa.ForeignKey("comparisons.id"), nullable=False),
        sa.Column("kind", finding_kind, nullable=False),
        sa.Column("outcome", finding_outcome, nullable=False),
        sa.Column("severity", severity),
        sa.Column("rule_code", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("proposed_change", sa.Text()),
        sa.Column("requires_expert", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("cause_hypothesis", sa.Text()),
        sa.CheckConstraint(
            "outcome <> 'conflict' OR (severity IS NOT NULL AND "
            "(proposed_change IS NOT NULL OR requires_expert))",
            name="findings_conflict_resolution",
        ),
    )
    op.create_index("ix_findings_comparison_kind_severity", "findings", ["comparison_id", "kind", "severity"])
    op.create_table(
        "finding_evidence",
        sa.Column("finding_id", sa.BigInteger(), sa.ForeignKey("findings.id"), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("claim_id", sa.BigInteger(), sa.ForeignKey("claims.id")),
        sa.Column("direct_fragment_id", sa.BigInteger(), sa.ForeignKey("document_fragments.id")),
        sa.Column("highlight_regions", postgresql.JSONB()),
        sa.CheckConstraint("position > 0", name="evidence_position"),
        sa.CheckConstraint(
            "(claim_id IS NOT NULL) <> (direct_fragment_id IS NOT NULL)",
            name="evidence_exactly_one_source",
        ),
    )
    op.create_index("ix_finding_evidence_claim_id", "finding_evidence", ["claim_id"])
    op.create_index("ix_finding_evidence_direct_fragment_id", "finding_evidence", ["direct_fragment_id"])


def downgrade() -> None:
    op.drop_table("finding_evidence")
    op.drop_table("findings")
    op.drop_constraint("fk_processing_jobs_comparison_id", "processing_jobs", type_="foreignkey")
    op.drop_table("comparison_documents")
    op.drop_table("comparisons")
    for enum in (severity, finding_outcome, finding_kind):
        enum.drop(op.get_bind(), checkfirst=False)
