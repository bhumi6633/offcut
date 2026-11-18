"""Material specifications and rectangular sheets."""

from alembic import op

revision = "0001_stock"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE materials (
            id uuid PRIMARY KEY,
            grade varchar(80) NOT NULL CHECK (grade <> ''),
            thickness_mm numeric(9,3) NOT NULL CHECK (thickness_mm > 0 AND thickness_mm <= 1000),
            UNIQUE (grade, thickness_mm)
        )
    """)
    op.execute("""
        CREATE TABLE stock (
            id uuid PRIMARY KEY,
            code varchar(64) NOT NULL UNIQUE CHECK (code <> ''),
            material_id uuid NOT NULL REFERENCES materials(id),
            width_mm double precision NOT NULL CHECK (width_mm > 0 AND width_mm <= 1000000),
            height_mm double precision NOT NULL CHECK (height_mm > 0 AND height_mm <= 1000000),
            location varchar(120),
            notes varchar(1000),
            status varchar(16) NOT NULL DEFAULT 'available' CHECK (status IN ('available', 'archived')),
            revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX stock_material_status ON stock (material_id, status, code)")


def downgrade():
    op.drop_table("stock")
    op.drop_table("materials")
