"""login attempts (sign-in throttling)

Revision ID: a41c7e2d9b10
Revises: 06b8dafa63c8
Create Date: 2026-12-14 01:30:00

"""
from alembic import op
import sqlalchemy as sa


revision = 'a41c7e2d9b10'
down_revision = '06b8dafa63c8'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'login_attempts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(length=80), nullable=False),
        sa.Column('address', sa.String(length=45), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('login_attempts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_login_attempts_username'), ['username'], unique=False)
        batch_op.create_index(batch_op.f('ix_login_attempts_address'), ['address'], unique=False)
        batch_op.create_index(batch_op.f('ix_login_attempts_created_at'), ['created_at'], unique=False)


def downgrade():
    op.drop_table('login_attempts')
