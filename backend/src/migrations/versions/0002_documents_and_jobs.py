"""Create documents and processing jobs."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

file_format = postgresql.ENUM(
    "pdf", "docx", "txt", name="document_file_format", create_type=False
)
document_kind = postgresql.ENUM(
    "normative_act", "standard", "internal_regulation", "technical_specification",
    "directive", "test_program", "instruction", "report", "other",
    name="document_kind", create_type=False,
)
job_status = postgresql.ENUM(
    "queued", "running", "succeeded", "failed", name="job_status", create_type=False
)


def upgrade() -> None:
    for enum in (file_format, document_kind, job_status):
        enum.create(op.get_bind(), checkfirst=False)

    op.create_table(
        "documents",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("project_id", sa.BigInteger(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=False),
        sa.Column("file_format", file_format, nullable=False),
        sa.Column("s3_object_key", sa.Text(), nullable=False, unique=True),
        sa.Column("title", sa.Text()),
        sa.Column("document_number", sa.Text()),
        sa.Column("kind", document_kind),
        sa.Column("revision_date", sa.Date()),
        sa.Column("effective_from", sa.Date()),
        sa.Column("effective_until", sa.Date()),
        sa.Column("supersedes_id", sa.BigInteger(), sa.ForeignKey("documents.id")),
        sa.Column("source_url", sa.Text()),
        sa.Column("retrieved_at", sa.DateTime(timezone=True)),
        sa.Column("created_for_testing", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("effective_until > effective_from", name="documents_effective_period"),
        sa.CheckConstraint("supersedes_id <> id", name="documents_no_self_replacement"),
        sa.CheckConstraint("source_url IS NULL OR retrieved_at IS NOT NULL", name="documents_source_date"),
    )
    op.create_index("ix_documents_project_uploaded", "documents", ["project_id", "uploaded_at", "id"])

    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("document_id", sa.BigInteger(), sa.ForeignKey("documents.id"), unique=True),
        sa.Column("comparison_id", sa.BigInteger(), unique=True),
        sa.Column("status", job_status, server_default="queued", nullable=False),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("model_ref", sa.Text()),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("(document_id IS NOT NULL) <> (comparison_id IS NOT NULL)", name="jobs_exactly_one_target"),
        sa.CheckConstraint("attempt_count >= 0", name="jobs_attempt_count"),
        sa.CheckConstraint("(status IN ('succeeded', 'failed')) = (finished_at IS NOT NULL)", name="jobs_finished_at"),
    )
    op.create_index("ix_processing_jobs_queue", "processing_jobs", ["status", "available_at", "id"])


def downgrade() -> None:
    op.drop_table("processing_jobs")
    op.drop_table("documents")
    for enum in (job_status, document_kind, file_format):
        enum.drop(op.get_bind(), checkfirst=False)
