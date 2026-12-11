"""user tags on documents

Revision ID: 20261211_0015
Revises: 20261211_0014
"""

from alembic import op
import sqlalchemy as sa

revision = "20261211_0015"
down_revision = "20261211_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("documents")}
    if "tags" not in existing:
        with op.batch_alter_table("documents") as batch:
            batch.add_column(sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.drop_column("tags")
