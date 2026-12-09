"""add cases, case documents and extracted case facts

Revision ID: 20261210_0013
Revises: 20260915_0012
"""

from alembic import op
import sqlalchemy as sa

revision = "20261210_0013"
down_revision = "20260915_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if "cases" not in existing:
        op.create_table(
            "cases",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_cases_id", "cases", ["id"])
        op.create_index("ix_cases_user_id", "cases", ["user_id"])
    if "case_documents" not in existing:
        op.create_table(
            "case_documents",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
            sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
            sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("case_id", "document_id", name="uq_case_documents_pair"),
        )
        op.create_index("ix_case_documents_id", "case_documents", ["id"])
        op.create_index("ix_case_documents_case_id", "case_documents", ["case_id"])
        op.create_index("ix_case_documents_document_id", "case_documents", ["document_id"])
    if "case_facts" not in existing:
        op.create_table(
            "case_facts",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
            sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
            sa.Column("key", sa.String(40), nullable=False),
            sa.Column("value", sa.String(200), nullable=False),
            sa.Column("unit", sa.String(20), nullable=False, server_default=""),
            sa.Column("quote", sa.Text(), nullable=False),
            sa.Column("page", sa.Integer(), nullable=True),
            sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("text_matched", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("value_checked", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_case_facts_id", "case_facts", ["id"])
        op.create_index("ix_case_facts_case_id", "case_facts", ["case_id"])
        op.create_index("ix_case_facts_document_id", "case_facts", ["document_id"])


def downgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    for table in ("case_facts", "case_documents", "cases"):
        if table in existing:
            op.drop_table(table)
