"""Create incidents table.

Revision ID: 0001
Revises: None
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the incident management table."""

    op.create_table(
        "incidents",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
        ),
        sa.Column(
            "title",
            sa.String(length=200),
            nullable=False,
        ),
        sa.Column(
            "description",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "severity",
            sa.Enum(
                "critical",
                "high",
                "medium",
                "low",
                "info",
                name="incident_severity",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "acknowledged",
                "investigating",
                "mitigated",
                "resolved",
                "closed",
                name="incident_status",
                native_enum=False,
                create_constraint=True,
            ),
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column(
            "affected_service",
            sa.String(length=200),
            nullable=False,
        ),
        sa.Column(
            "source",
            sa.String(length=100),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "resolved_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_incidents_title_not_blank",
        ),
        sa.CheckConstraint(
            "length(trim(affected_service)) > 0",
            name="ck_incidents_service_not_blank",
        ),
        sa.CheckConstraint(
            "length(trim(source)) > 0",
            name="ck_incidents_source_not_blank",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        "ix_incidents_severity",
        "incidents",
        ["severity"],
        unique=False,
    )

    op.create_index(
        "ix_incidents_affected_service",
        "incidents",
        ["affected_service"],
        unique=False,
    )

    op.create_index(
        "ix_incidents_status_created_at",
        "incidents",
        ["status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Remove the incident management table."""

    op.drop_index(
        "ix_incidents_status_created_at",
        table_name="incidents",
    )

    op.drop_index(
        "ix_incidents_affected_service",
        table_name="incidents",
    )

    op.drop_index(
        "ix_incidents_severity",
        table_name="incidents",
    )

    op.drop_table("incidents")
