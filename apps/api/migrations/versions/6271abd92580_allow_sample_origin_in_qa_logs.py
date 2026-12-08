"""allow sample origin in qa logs

Revision ID: 6271abd92580
Revises: 4e253317da42
Create Date: 2026-12-08 23:20:41.197900

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '6271abd92580'
down_revision: Union[str, Sequence[str], None] = '4e253317da42'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Not detected by autogenerate: the check constraint declared on the model changed.
    with op.batch_alter_table('qa_logs', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_qa_logs_origin_valid'), type_='check')
        batch_op.create_check_constraint(
            op.f('ck_qa_logs_origin_valid'), "origin IN ('model', 'sample', 'reused')"
        )


def downgrade() -> None:
    """Downgrade schema."""
    # Recorded example answers are replays of a file in the repo; nothing is lost.
    op.execute("DELETE FROM qa_logs WHERE origin = 'sample'")
    with op.batch_alter_table('qa_logs', schema=None) as batch_op:
        batch_op.drop_constraint(op.f('ck_qa_logs_origin_valid'), type_='check')
        batch_op.create_check_constraint(op.f('ck_qa_logs_origin_valid'), "origin IN ('model', 'reused')")
