"""Preserve token_usage_logs when a conversation is deleted (ON DELETE SET NULL).

Revision ID: 0002_preserve_token_logs
Revises: 0001_initial_schema
Create Date: 2027-01-01
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_preserve_token_logs"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("token_usage_logs", recreate="always") as batch:
            batch.alter_column(
                "conversation_id",
                existing_type=sa.String(length=36),
                nullable=True,
            )
            # Recreate FK as ON DELETE SET NULL
            insp = sa.inspect(bind)
            for fk in insp.get_foreign_keys("token_usage_logs"):
                if fk.get("constrained_columns") == ["conversation_id"] and fk.get("name"):
                    batch.drop_constraint(fk["name"], type_="foreignkey")
            batch.create_foreign_key(
                "fk_token_usage_logs_conversation_id",
                "conversations",
                ["conversation_id"],
                ["id"],
                ondelete="SET NULL",
            )
    else:
        insp = sa.inspect(bind)
        for fk in insp.get_foreign_keys("token_usage_logs"):
            if fk.get("constrained_columns") == ["conversation_id"] and fk.get("name"):
                op.drop_constraint(fk["name"], "token_usage_logs", type_="foreignkey")
        op.alter_column(
            "token_usage_logs",
            "conversation_id",
            existing_type=sa.String(length=36),
            nullable=True,
        )
        op.create_foreign_key(
            "fk_token_usage_logs_conversation_id",
            "token_usage_logs",
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    bind = op.get_bind()
    op.execute("DELETE FROM token_usage_logs WHERE conversation_id IS NULL;")
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("token_usage_logs", recreate="always") as batch:
            insp = sa.inspect(bind)
            for fk in insp.get_foreign_keys("token_usage_logs"):
                if fk.get("constrained_columns") == ["conversation_id"] and fk.get("name"):
                    batch.drop_constraint(fk["name"], type_="foreignkey")
            batch.alter_column(
                "conversation_id",
                existing_type=sa.String(length=36),
                nullable=False,
            )
            batch.create_foreign_key(
                "fk_token_usage_logs_conversation_id",
                "conversations",
                ["conversation_id"],
                ["id"],
                ondelete="CASCADE",
            )
    else:
        insp = sa.inspect(bind)
        for fk in insp.get_foreign_keys("token_usage_logs"):
            if fk.get("constrained_columns") == ["conversation_id"] and fk.get("name"):
                op.drop_constraint(fk["name"], "token_usage_logs", type_="foreignkey")
        op.alter_column(
            "token_usage_logs",
            "conversation_id",
            existing_type=sa.String(length=36),
            nullable=False,
        )
        op.create_foreign_key(
            "fk_token_usage_logs_conversation_id",
            "token_usage_logs",
            "conversations",
            ["conversation_id"],
            ["id"],
            ondelete="CASCADE",
        )
