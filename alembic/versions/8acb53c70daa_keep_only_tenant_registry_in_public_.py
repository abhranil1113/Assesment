"""keep only tenant registry in public schema

Revision ID: 8acb53c70daa
Revises: d136af115b52
Create Date: 2026-12-02 12:51:38.832711

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '8acb53c70daa'
down_revision: Union[str, None] = 'd136af115b52'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    for tbl in ("bookings", "tables"):
        exists = conn.execute(
            sa.text("SELECT to_regclass(:name)"), {"name": f"public.{tbl}"}
        ).scalar()
        if exists is not None:
            count = conn.execute(sa.text(f"SELECT COUNT(*) FROM public.{tbl}")).scalar()
            if count and count > 0:
                raise RuntimeError(
                    f"Refusing to drop non-empty public.{tbl} ({count} rows)"
                )
            op.drop_table(tbl, schema="public")


def downgrade() -> None:
    op.create_table(
        'tables',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('table_number', sa.String(length=20), nullable=False),
        sa.Column('capacity', sa.Integer(), nullable=False),
        sa.CheckConstraint('capacity > 0', name=op.f('ck_tables_capacity_positive')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_tables')),
        sa.UniqueConstraint('table_number', name='table_number'),
        schema='public',
    )
    op.create_table(
        'bookings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('table_id', sa.Integer(), nullable=False),
        sa.Column('guest_name', sa.String(length=120), nullable=False),
        sa.Column('party_size', sa.Integer(), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='confirmed', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        postgresql.ExcludeConstraint(
            (sa.column('table_id'), '='),
            (sa.text("tstzrange(starts_at, ends_at, '[)')"), '&&'),
            where=sa.text("status = 'confirmed'"),
            using='gist',
            name='excl_bookings_no_overlap',
        ),
        sa.CheckConstraint("status IN ('confirmed', 'cancelled')", name=op.f('ck_bookings_valid_status')),
        sa.CheckConstraint('ends_at > starts_at', name=op.f('ck_bookings_ends_after_starts')),
        sa.CheckConstraint('party_size > 0', name=op.f('ck_bookings_party_size_positive')),
        sa.ForeignKeyConstraint(['table_id'], ['public.tables.id'], name=op.f('fk_bookings_table_id_tables'), ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_bookings')),
        schema='public',
    )
