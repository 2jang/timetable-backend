"""reviews 정식 등록 + 이수 이력 동기화 테이블

`reviews` 는 그동안 Base.metadata.create_all() 로만 생성돼 마이그레이션 이력에
없었다. 이 리비전에서 정식 편입한다. 이미 테이블이 있는 기존 환경(운영 DB)에서도
안전하도록 존재 여부를 확인한 뒤 생성한다.

Revision ID: 0006_reviews_user_sync
Revises: 0005_index_balance_area
Create Date: 2026-09-22
"""
import sqlalchemy as sa
from alembic import op

revision = "0006_reviews_user_sync"
down_revision = "0005_index_balance_area"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    # ── reviews — 기존 환경에는 이미 존재할 수 있다 ──────────────────
    if not _has_table("reviews"):
        op.create_table(
            "reviews",
            sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
            sa.Column("course", sa.String(length=150), nullable=False),
            sa.Column("professor", sa.String(length=100), nullable=False),
            sa.Column("stars", sa.Integer(), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("author", sa.String(length=100), nullable=False, server_default="익명"),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_reviews_course", "reviews", ["course"])

    # ── 필수과목 체크리스트 이수 토큰 ──────────────────────────────
    if not _has_table("completed_course_entries"):
        op.create_table(
            "completed_course_entries",
            sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("code", sa.String(length=120), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("user_id", "code", name="uq_user_completed_code"),
        )
        op.create_index(
            "ix_completed_course_entries_user_id", "completed_course_entries", ["user_id"]
        )

    # ── 학기별 수강 이력 ──────────────────────────────────────────
    if not _has_table("grade_history_semesters"):
        op.create_table(
            "grade_history_semesters",
            sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("semester_key", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("user_id", "semester_key", name="uq_user_semester_key"),
        )
        op.create_index(
            "ix_grade_history_semesters_user_id", "grade_history_semesters", ["user_id"]
        )

    if not _has_table("grade_history_items"):
        op.create_table(
            "grade_history_items",
            sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
            sa.Column("semester_id", sa.Integer(), nullable=False),
            sa.Column("code", sa.String(length=30), nullable=True),
            sa.Column("name", sa.String(length=150), nullable=False),
            sa.Column("category", sa.String(length=60), nullable=True),
            sa.Column("credits", sa.Float(), nullable=False, server_default="3"),
            sa.Column("grade", sa.String(length=5), nullable=True),
            sa.Column("grade_point", sa.Float(), nullable=True),
            sa.ForeignKeyConstraint(
                ["semester_id"], ["grade_history_semesters.id"], ondelete="CASCADE"
            ),
        )
        op.create_index(
            "ix_grade_history_items_semester_id", "grade_history_items", ["semester_id"]
        )


def downgrade() -> None:
    for table in ("grade_history_items", "grade_history_semesters", "completed_course_entries"):
        if _has_table(table):
            op.drop_table(table)
    # reviews 는 이 리비전 이전부터 데이터가 있을 수 있어 되돌리지 않는다.
