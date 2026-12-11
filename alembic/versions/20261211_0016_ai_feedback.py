"""user feedback on AI answers

Revision ID: 20261211_0016
Revises: 20261211_0015
"""

from alembic import op
import sqlalchemy as sa

revision = "20261211_0016"
down_revision = "20261211_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "ai_feedback" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "ai_feedback",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("verdict", sa.String(10), nullable=False),
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=True),
        sa.Column("case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=True),
        sa.Column("source_document_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_feedback_id", "ai_feedback", ["id"])
    op.create_index("ix_ai_feedback_user_id", "ai_feedback", ["user_id"])
    op.create_index("ix_ai_feedback_document_id", "ai_feedback", ["document_id"])
    op.create_index("ix_ai_feedback_case_id", "ai_feedback", ["case_id"])


def downgrade() -> None:
    op.drop_table("ai_feedback")
