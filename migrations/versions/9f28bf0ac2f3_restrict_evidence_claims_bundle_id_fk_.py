"""restrict evidence_claims bundle_id fk ondelete

Revision ID: 9f28bf0ac2f3
Revises: e1b4c8d9f012
Create Date: 2026-12-20 23:50:55.893051

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "9f28bf0ac2f3"
down_revision = "e1b4c8d9f012"
branch_labels = None
depends_on = None

FK_NAME = "fk_evidence_claims_bundle_id_evidence_bundles"
NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}


def _find_bundle_fks(bind):
    inspector = sa.inspect(bind)
    return [
        fk
        for fk in inspector.get_foreign_keys("evidence_claims")
        if fk.get("constrained_columns") == ["bundle_id"]
        and fk.get("referred_table") == "evidence_bundles"
    ]


def upgrade():
    bind = op.get_bind()
    bundle_fks = _find_bundle_fks(bind)
    if not bundle_fks:
        raise RuntimeError(
            "Expected foreign key on evidence_claims.bundle_id -> evidence_bundles.id"
        )

    is_sqlite_unnamed = (
        bind.dialect.name == "sqlite"
        and any(fk.get("name") is None for fk in bundle_fks)
    )
    batch_kwargs = (
        {"naming_convention": NAMING_CONVENTION} if is_sqlite_unnamed else {}
    )

    with op.batch_alter_table("evidence_claims", **batch_kwargs) as batch_op:
        for fk in bundle_fks:
            name = fk.get("name") or (FK_NAME if is_sqlite_unnamed else None)
            if not name:
                raise RuntimeError(
                    f"Cannot drop unnamed FK on dialect {bind.dialect.name}: {fk!r}"
                )
            batch_op.drop_constraint(name, type_="foreignkey")
        batch_op.create_foreign_key(
            FK_NAME,
            "evidence_bundles",
            ["bundle_id"],
            ["id"],
            ondelete="RESTRICT",
        )


def downgrade():
    raise RuntimeError(
        "Fail-closed: refusing to restore ON DELETE CASCADE on "
        "evidence_claims.bundle_id. Create a forward migration if schema "
        "changes are required."
    )