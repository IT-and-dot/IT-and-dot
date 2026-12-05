"""Support Markdown source documents."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE document_file_format ADD VALUE 'md'")


def downgrade() -> None:
    op.execute("ALTER TYPE document_file_format RENAME TO document_file_format_with_markdown")
    op.execute("CREATE TYPE document_file_format AS ENUM ('pdf', 'docx', 'txt')")
    op.execute(
        "ALTER TABLE documents ALTER COLUMN file_format TYPE document_file_format "
        "USING (CASE WHEN file_format::text = 'md' THEN 'txt' ELSE file_format::text END)::document_file_format"
    )
    op.execute("DROP TYPE document_file_format_with_markdown")
