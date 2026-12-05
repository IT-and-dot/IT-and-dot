"""Queue analytics events in the transactions that record application activity."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

JOB_EVENT = """
    SELECT jsonb_build_object(
        'event_id', 'job:' || job.id,
        'project_id', COALESCE(document.project_id, comparison.project_id),
        'occurred_at', to_char(job.finished_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.MS'),
        'event_type', CASE WHEN job.document_id IS NULL THEN 'comparison' ELSE 'preparation' END,
        'status', job.status::text,
        'model', CASE
            WHEN job.document_id IS NOT NULL OR starts_with(comparison.ruleset_version, 'text-llm-')
            THEN regexp_replace(COALESCE(job.model_ref, ''), '^gpt://[^/]+/', '')
            ELSE ''
        END,
        'duration_ms', greatest(0, (extract(epoch FROM job.finished_at - job.created_at) * 1000)::bigint),
        'attempts', job.attempt_count,
        'findings', counts.findings,
        'conflicts', counts.conflicts
    ) AS payload
    FROM processing_jobs AS job
    LEFT JOIN documents AS document ON document.id = job.document_id
    LEFT JOIN comparisons AS comparison ON comparison.id = job.comparison_id
    CROSS JOIN LATERAL (
        SELECT count(*) AS findings, count(*) FILTER (WHERE outcome = 'conflict') AS conflicts
        FROM findings WHERE comparison_id = job.comparison_id
    ) AS counts
    WHERE job.finished_at IS NOT NULL
"""

REVIEW_EVENT = """
    SELECT jsonb_build_object(
        'event_id', 'review:' || review.id,
        'project_id', comparison.project_id,
        'occurred_at', to_char(review.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.MS'),
        'event_type', 'review',
        'status', review.decision::text,
        'duration_ms', greatest(0, (extract(epoch FROM review.created_at - job.finished_at) * 1000)::bigint)
    ) AS payload
    FROM finding_reviews AS review
    JOIN findings AS finding ON finding.id = review.finding_id
    JOIN comparisons AS comparison ON comparison.id = finding.comparison_id
    JOIN processing_jobs AS job ON job.comparison_id = comparison.id
"""


def upgrade() -> None:
    op.create_table(
        "analytics_outbox",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("payload", JSONB(), nullable=False),
    )
    op.execute(f"""
        CREATE FUNCTION queue_analytics_job() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO analytics_outbox (payload) {JOB_EVENT} AND job.id = NEW.id;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER analytics_job_finished AFTER UPDATE OF status ON processing_jobs
        FOR EACH ROW
        WHEN (OLD.finished_at IS NULL AND NEW.finished_at IS NOT NULL)
        EXECUTE FUNCTION queue_analytics_job();
    """)
    op.execute(f"""
        CREATE FUNCTION queue_analytics_review() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO analytics_outbox (payload) {REVIEW_EVENT} WHERE review.id = NEW.id;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER analytics_review_saved AFTER INSERT ON finding_reviews
        FOR EACH ROW EXECUTE FUNCTION queue_analytics_review();
    """)
    op.execute(f"INSERT INTO analytics_outbox (payload) {JOB_EVENT}")
    op.execute(f"INSERT INTO analytics_outbox (payload) {REVIEW_EVENT}")


def downgrade() -> None:
    op.execute("DROP TRIGGER analytics_review_saved ON finding_reviews")
    op.execute("DROP TRIGGER analytics_job_finished ON processing_jobs")
    op.execute("DROP FUNCTION queue_analytics_review()")
    op.execute("DROP FUNCTION queue_analytics_job()")
    op.drop_table("analytics_outbox")
