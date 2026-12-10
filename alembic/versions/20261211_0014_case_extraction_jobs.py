"""background extraction status per case document; manual (lawyer-entered) case facts

Revision ID: 20261211_0014
Revises: 20261210_0013
"""

from alembic import op
import sqlalchemy as sa

revision = "20261211_0014"
down_revision = "20261210_0013"
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    existing = _columns("case_documents")
    with op.batch_alter_table("case_documents") as batch:
        if "extract_status" not in existing:
            batch.add_column(sa.Column("extract_status", sa.String(20), nullable=False, server_default="none"))
        if "extract_progress" not in existing:
            batch.add_column(sa.Column("extract_progress", sa.Integer(), nullable=False, server_default="0"))
        if "extract_error" not in existing:
            batch.add_column(sa.Column("extract_error", sa.Text(), nullable=True))
        if "extract_requested_at" not in existing:
            batch.add_column(sa.Column("extract_requested_at", sa.DateTime(timezone=True), nullable=True))
    if "ix_case_documents_extract_status" not in {
        index["name"] for index in sa.inspect(op.get_bind()).get_indexes("case_documents")
    }:
        op.create_index("ix_case_documents_extract_status", "case_documents", ["extract_status"])
    # documents whose facts were already extracted synchronously count as done
    op.execute(
        "UPDATE case_documents SET extract_status = 'done', extract_progress = 100 "
        "WHERE extract_status = 'none' AND EXISTS (SELECT 1 FROM case_facts f "
        "WHERE f.case_id = case_documents.case_id AND f.document_id = case_documents.document_id)"
    )

    if "manual" not in _columns("case_facts"):
        with op.batch_alter_table("case_facts") as batch:
            batch.add_column(sa.Column("manual", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    if "manual" in _columns("case_facts"):
        with op.batch_alter_table("case_facts") as batch:
            batch.drop_column("manual")
    existing = _columns("case_documents")
    if "ix_case_documents_extract_status" in {
        index["name"] for index in sa.inspect(op.get_bind()).get_indexes("case_documents")
    }:
        op.drop_index("ix_case_documents_extract_status", table_name="case_documents")
    with op.batch_alter_table("case_documents") as batch:
        for column in ("extract_requested_at", "extract_error", "extract_progress", "extract_status"):
            if column in existing:
                batch.drop_column(column)
