"""add_executor_backtest_runs_table

Revision ID: dc205f9bf01d
Revises: fab7e3d8d3fc
Create Date: 2026-05-11 17:39:26.297516

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'dc205f9bf01d'
down_revision: Union[str, Sequence[str], None] = 'fab7e3d8d3fc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create executor_backtest_runs table."""
    op.create_table(
        'executor_backtest_runs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('strategy_name', sa.String(length=50), nullable=False),
        sa.Column('params_json', sa.Text(), nullable=True),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('timeframe', sa.String(length=5), nullable=False),
        sa.Column('start_date', sa.String(length=10), nullable=False),
        sa.Column('end_date', sa.String(length=10), nullable=False),
        sa.Column('results_json', sa.Text(), nullable=True),
        sa.Column('claude_analysis', sa.Text(), nullable=True, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade() -> None:
    """Drop executor_backtest_runs table."""
    op.drop_table('executor_backtest_runs')
