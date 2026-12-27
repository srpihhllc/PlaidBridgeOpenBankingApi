
"""add uq_credit_ledger_card_id constraint



Revision ID: 31f4dc118aa2

Revises: efd8d1b0f607

Create Date: 2026-12-27 18:24:14.833107



"""

from alembic import op

import sqlalchemy as sa





# revision identifiers, used by Alembic.

revision = '31f4dc118aa2'

down_revision = 'efd8d1b0f607'

branch_labels = None

depends_on = None





def upgrade():

    op.create_unique_constraint(

        "uq_credit_ledger_card_id", "credit_ledger", ["card_id"]

    )





def downgrade():

    op.drop_constraint(

        "uq_credit_ledger_card_id", "credit_ledger", type_="unique"

    )

