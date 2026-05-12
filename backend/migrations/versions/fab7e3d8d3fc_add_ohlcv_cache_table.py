"""add_ohlcv_cache_table

Revision ID: fab7e3d8d3fc
Revises:
Create Date: 2026-05-11 17:19:58.798949

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fab7e3d8d3fc'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create ohlcv_cache table."""
    op.create_table(
        'ohlcv_cache',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('symbol', sa.String(length=20), nullable=False),
        sa.Column('timeframe', sa.String(length=5), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('open', sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column('high', sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column('low', sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column('close', sa.Numeric(precision=12, scale=4), nullable=False),
        sa.Column('volume', sa.BigInteger(), nullable=True),
        sa.Column('fetched_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('symbol', 'timeframe', 'timestamp', name='uq_ohlcv_symbol_tf_ts'),
    )
    op.create_index(op.f('ix_ohlcv_cache_symbol'), 'ohlcv_cache', ['symbol'], unique=False)


def downgrade() -> None:
    """Drop ohlcv_cache table."""
    op.drop_index(op.f('ix_ohlcv_cache_symbol'), table_name='ohlcv_cache')
    op.drop_table('ohlcv_cache')
