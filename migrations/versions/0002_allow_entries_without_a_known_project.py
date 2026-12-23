"""allow entries without a known project

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("submissions", "project_id", existing_type=sa.UUID(), nullable=True)
    op.create_check_constraint(
        op.f("ck_submissions_entry_is_identified"),
        "submissions",
        "project_id IS NOT NULL OR team_id IS NOT NULL",
    )
    op.create_index(
        "uq_submissions_edition_team_without_project",
        "submissions",
        ["edition_id", "team_id"],
        unique=True,
        postgresql_where=sa.text("project_id IS NULL"),
    )


def downgrade() -> None:
    # Refuses, rather than deleting rows, if any entry has no project.
    op.drop_index("uq_submissions_edition_team_without_project", table_name="submissions")
    op.drop_constraint(
        op.f("ck_submissions_entry_is_identified"), "submissions", type_="check"
    )
    op.alter_column("submissions", "project_id", existing_type=sa.UUID(), nullable=False)
