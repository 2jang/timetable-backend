"""테스트 공통 픽스처.

MySQL 없이 돌 수 있도록 in-memory SQLite 를 쓴다. 테스트 대상은 추천 로직과
파싱·동기화 규칙이라 DB 엔진에 의존하지 않는다.
(엔진별 차이가 걸리는 마이그레이션은 이 스위트의 범위가 아니다.)
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base, Course, CourseSchedule, Student, User


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autocommit=False, autoflush=False)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def student(db):
    user = User(id=1, username="tester", name="테스터", hashed_password="x")
    db.add(user)
    db.flush()
    s = Student(
        id="22017079",
        user_id=user.id,
        college="지능형SW융합대학",
        department="컴퓨터SW",
        major=None,
        grade=3,
        admission_type="normal",
    )
    db.add(s)
    db.commit()
    return s


def make_course(
    db,
    subject_code,
    division=1,
    name="테스트과목",
    course_type="major_required",
    credits=3,
    belong_dept="컴퓨터SW",
    slots=(("mon", 1, 2),),
    target_grade=None,
    grade_limits=None,
    semester="2026-1",
    room_name="미래관 103",
):
    """강의 1개 + 스케줄 생성. slots=() 면 스케줄 없는 강의."""
    course = Course(
        course_id=f"{subject_code}-{division:02d}",
        subject_code=subject_code,
        division=division,
        name=name,
        professor="김교수",
        credits=credits,
        course_type=course_type,
        target_grade=target_grade,
        belong_dept=belong_dept,
        offering_dept=belong_dept,
        semester=semester,
        grade_limits=grade_limits,
    )
    db.add(course)
    db.flush()
    for day, sp, ep in slots:
        db.add(
            CourseSchedule(
                course_id=course.course_id,
                day=day,
                start_period=sp,
                end_period=ep,
                room_name=room_name,
            )
        )
    db.commit()
    return course


@pytest.fixture()
def recommend_request():
    from app.schemas.timetable import RecommendRequest

    def _make(**kw):
        base = dict(
            start_hour=9,
            time_preference="any",
            target_credits=12,
            plan_period="single",
            plan_count=1,
        )
        base.update(kw)
        return RecommendRequest(**base)

    return _make
