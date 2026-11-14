"""이수 이력 동기화 — 두 클라이언트 저장소가 course_history 로 수렴하는지 검증."""
from app.models.course import CourseHistory
from app.models.user_sync import GradeHistoryItem, GradeHistorySemester
from app.services import user_sync_service as svc

from .conftest import make_course


def _history_course_ids(db, student):
    return {
        h.course_id
        for h in db.query(CourseHistory).filter(
            CourseHistory.student_id == student.id, CourseHistory.status == "done"
        )
    }


def test_학수번호_토큰이_course_history로_반영된다(db, student):
    make_course(db, "10611", name="ICT개론")
    svc.replace_completed_codes(db, student.user_id, ["10611"])
    stats = svc.rebuild_course_history(db, student)
    db.commit()

    assert _history_course_ids(db, student) == {"10611-01"}
    assert stats["resolved"] == 1 and stats["unresolved"] == 0


def test_학수번호가_없는_과목은_이름으로_매칭된다(db, student):
    make_course(db, "99999", name="캡스톤디자인")
    svc.replace_completed_codes(db, student.user_id, ["@n:캡스톤디자인"])
    svc.rebuild_course_history(db, student)
    db.commit()

    assert _history_course_ids(db, student) == {"99999-01"}


def test_매칭되지_않는_토큰은_집계에서_빠지고_보고된다(db, student):
    """강의 DB에 없는 입력 — 조용히 무시하지 않고 개수를 돌려준다."""
    make_course(db, "10611", name="ICT개론")
    svc.replace_completed_codes(db, student.user_id, ["10611", "00000", "@n:없는과목"])
    stats = svc.rebuild_course_history(db, student)
    db.commit()

    assert stats["resolved"] == 1
    assert stats["unresolved"] == 2
    assert set(stats["unresolved_tokens"]) == {"00000", "@n:없는과목"}
    assert svc.unresolved_count(db, student) == 2


def test_체크_해제하면_course_history에서도_빠진다(db, student):
    make_course(db, "10611", name="ICT개론")
    make_course(db, "10612", name="자료구조")

    svc.replace_completed_codes(db, student.user_id, ["10611", "10612"])
    svc.rebuild_course_history(db, student)
    db.commit()
    assert len(_history_course_ids(db, student)) == 2

    svc.replace_completed_codes(db, student.user_id, ["10611"])
    svc.rebuild_course_history(db, student)
    db.commit()
    assert _history_course_ids(db, student) == {"10611-01"}


def test_학기별_이력도_course_history로_합쳐진다(db, student):
    """체크리스트와 학기 이력 두 원본이 하나의 집계로 수렴해야 한다."""
    make_course(db, "10611", name="ICT개론")
    make_course(db, "20202", name="선형대수학")

    svc.replace_completed_codes(db, student.user_id, ["10611"])
    sem = GradeHistorySemester(user_id=student.user_id, semester_key="2025-1")
    db.add(sem)
    db.flush()
    db.add(GradeHistoryItem(semester_id=sem.id, code="20202", name="선형대수학",
                            credits=3.0, grade="A0"))
    db.commit()

    svc.rebuild_course_history(db, student)
    db.commit()
    assert _history_course_ids(db, student) == {"10611-01", "20202-01"}


def test_F학점은_이수로_보지_않는다(db, student):
    make_course(db, "30303", name="재수강과목")
    sem = GradeHistorySemester(user_id=student.user_id, semester_key="2025-1")
    db.add(sem)
    db.flush()
    db.add(GradeHistoryItem(semester_id=sem.id, code="30303", name="재수강과목",
                            credits=3.0, grade="F"))
    db.commit()

    svc.rebuild_course_history(db, student)
    db.commit()
    assert _history_course_ids(db, student) == set()


def test_수강중_상태는_재계산에도_보존된다(db, student):
    """사용자 입력이 아닌 in_progress 행을 파생 재계산이 지우면 안 된다."""
    make_course(db, "40404", name="수강중과목")
    db.add(CourseHistory(student_id=student.id, course_id="40404-01", status="in_progress"))
    db.commit()

    svc.replace_completed_codes(db, student.user_id, [])
    svc.rebuild_course_history(db, student)
    db.commit()

    rows = db.query(CourseHistory).filter(CourseHistory.student_id == student.id).all()
    assert [(r.course_id, r.status) for r in rows] == [("40404-01", "in_progress")]


def test_분반이_여러개면_가장_낮은_분반을_대표로_쓴다(db, student):
    make_course(db, "50505", division=3, name="분반과목")
    make_course(db, "50505", division=1, name="분반과목")
    make_course(db, "50505", division=2, name="분반과목")

    svc.replace_completed_codes(db, student.user_id, ["50505"])
    svc.rebuild_course_history(db, student)
    db.commit()
    assert _history_course_ids(db, student) == {"50505-01"}


def test_토큰_해석은_쿼리를_반복하지_않는다(db, student):
    """토큰이 많아도 쿼리 수가 늘지 않아야 한다 (학수번호 1회 + 과목명 1회)."""
    from sqlalchemy import event

    for i in range(20):
        make_course(db, f"6{i:04d}", name=f"과목{i}")

    counter = {"n": 0}

    def _count(conn, cursor, statement, params, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["n"] += 1

    event.listen(db.get_bind(), "before_cursor_execute", _count)
    try:
        tokens = [f"6{i:04d}" for i in range(20)] + ["@n:과목1", "@n:과목2"]
        resolved, unresolved = svc.resolve_tokens(db, tokens)
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", _count)

    assert len(resolved) == 22 and not unresolved
    assert counter["n"] <= 2, f"토큰 해석에 SELECT {counter['n']}회 — 배치 조회가 깨졌다"
