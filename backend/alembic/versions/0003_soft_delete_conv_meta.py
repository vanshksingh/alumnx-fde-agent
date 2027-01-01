"""Add deleted_at to conversations so analytics preserves category & sentiment on delete.

Revision ID: 0003_soft_delete_conv_meta
Revises: 0002_preserve_token_logs
Create Date: 2027-01-01
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_soft_delete_conv_meta"
down_revision: Union[str, None] = "0002_preserve_token_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    cols = {c["name"] for c in insp.get_columns("conversations")}
    if "deleted_at" not in cols:
        op.add_column(
            "conversations",
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
    idx_names = {ix["name"] for ix in insp.get_indexes("conversations")}
    if "ix_conversations_deleted_at" not in idx_names:
        op.create_index("ix_conversations_deleted_at", "conversations", ["deleted_at"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    idx_names = {ix["name"] for ix in insp.get_indexes("conversations")}
    if "ix_conversations_deleted_at" in idx_names:
        op.drop_index("ix_conversations_deleted_at", table_name="conversations")
    cols = {c["name"] for c in insp.get_columns("conversations")}
    if "deleted_at" in cols:
        op.drop_column("conversations", "deleted_at")
