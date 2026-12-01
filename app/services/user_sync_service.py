"""사용자 이수 이력 동기화.

클라이언트에는 이수 정보가 두 곳에 나뉘어 있다.

  1. 필수과목 체크리스트  (localStorage: sw_completed_courses_v1)
       → completed_course_entries 테이블 (원본 그대로 보존)
  2. 학기별 수강 이력      (localStorage: sw_grade_history_v1_*)
       → grade_history_semesters / grade_history_items 테이블

두 저장소를 **원본(source of truth)** 으로 두고, 졸업요건 분석이 사용하는
`course_history` 는 두 원본에서 매번 다시 계산하는 **파생 상태**로 취급한다.
이렇게 해야 입력 경로가 둘이어도 서버 집계가 한 곳으로 수렴한다.

토큰 형식
  "10611"            학수번호(subject_code)
  "@n:캡스톤디자인"   학수번호가 없는 과목 — 과목명으로 매칭
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

from sqlalchemy.orm import Session

from app.models.course import Course, CourseHistory
from app.models.student import Student
from app.models.user_sync import (
    CompletedCourseEntry,
    GradeHistoryItem,
    GradeHistorySemester,
)

NAME_PREFIX = "@n:"

# 학점으로 인정하지 않는 성적 — course_history 파생에서 제외
NON_CREDIT_GRADES = {"F", "NP", "W"}


# ---------------------------------------------------------------------------
# 토큰 해석
# ---------------------------------------------------------------------------

def _split_tokens(tokens: Iterable[str]) -> tuple[set[str], set[str]]:
    """토큰 목록을 (학수번호 집합, 과목명 집합) 으로 분리."""
    codes: set[str] = set()
    names: set[str] = set()
    for raw in tokens:
        if not isinstance(raw, str):
            continue
        t = raw.strip()
        if not t:
            continue
        if t.startswith(NAME_PREFIX):
            n = t[len(NAME_PREFIX):].strip()
            if n:
                names.add(n)
        else:
            codes.add(t)
    return codes, names


def resolve_tokens(db: Session, tokens: Iterable[str]) -> tuple[dict[str, str], list[str]]:
    """토큰 → course_id 매핑.

    같은 과목의 분반이 여러 개면 가장 낮은 분반을 대표로 쓴다.
    course_history 는 (student_id, course_id) 복합 PK 라 분반 하나를 골라야 하는데,
    졸업요건 집계에 쓰이는 값(학점·교과구분)은 분반과 무관하므로 대표 1개로 충분하다.

    반환: ({원본 토큰: course_id}, 해석 실패한 원본 토큰 목록)
    """
    token_list = [t.strip() for t in tokens if isinstance(t, str) and t.strip()]
    codes, names = _split_tokens(token_list)

    # 쿼리 2회로 일괄 해석 (토큰 수만큼 쿼리하지 않는다)
    by_code: dict[str, Course] = {}
    if codes:
        for c in db.query(Course).filter(Course.subject_code.in_(codes)).all():
            cur = by_code.get(c.subject_code)
            if cur is None or (c.division or 0) < (cur.division or 0):
                by_code[c.subject_code] = c

    by_name: dict[str, Course] = {}
    if names:
        for c in db.query(Course).filter(Course.name.in_(names)).all():
            cur = by_name.get(c.name)
            if cur is None or (c.division or 0) < (cur.division or 0):
                by_name[c.name] = c

    resolved: dict[str, str] = {}
    unresolved: list[str] = []
    for t in token_list:
        if t.startswith(NAME_PREFIX):
            course = by_name.get(t[len(NAME_PREFIX):].strip())
        else:
            course = by_code.get(t)
        if course is not None:
            resolved[t] = course.course_id
        else:
            unresolved.append(t)
    return resolved, unresolved


# ---------------------------------------------------------------------------
# 원본 저장소 읽기/쓰기
# ---------------------------------------------------------------------------

def get_completed_codes(db: Session, user_id: int) -> list[str]:
    rows = (
        db.query(CompletedCourseEntry)
        .filter(CompletedCourseEntry.user_id == user_id)
        .order_by(CompletedCourseEntry.id)
        .all()
    )
    return [r.code for r in rows]


def replace_completed_codes(db: Session, user_id: int, codes: Iterable[str]) -> list[str]:
    """체크리스트 토큰을 통째로 교체. 반환: 정규화된 저장 결과."""
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in codes:
        if not isinstance(raw, str):
            continue
        t = raw.strip()
        if not t or t in seen:
            continue
        seen.add(t)
        normalized.append(t)

    db.query(CompletedCourseEntry).filter(CompletedCourseEntry.user_id == user_id).delete(
        synchronize_session=False
    )
    for code in normalized:
        db.add(CompletedCourseEntry(user_id=user_id, code=code))
    # SessionLocal 은 autoflush=False 다. 뒤이어 rebuild_course_history() 가
    # 이 행들을 다시 조회하므로 명시적으로 flush 해야 보인다.
    db.flush()
    return normalized


def get_grade_history(db: Session, user_id: int) -> list[dict]:
    semesters = (
        db.query(GradeHistorySemester)
        .filter(GradeHistorySemester.user_id == user_id)
        .order_by(GradeHistorySemester.semester_key)
        .all()
    )
    return [
        {
            "id": s.id,
            "semKey": s.semester_key,
            "courses": [
                {
                    "id": it.id,
                    "code": it.code,
                    "name": it.name,
                    "category": it.category,
                    "credits": it.credits,
                    "grade": it.grade,
                    "gradePoint": it.grade_point,
                }
                for it in s.items
            ],
        }
        for s in semesters
    ]


def replace_grade_history(db: Session, user_id: int, semesters: Iterable) -> int:
    """학기별 수강 이력을 통째로 교체. 반환: 저장된 과목 수."""
    db.query(GradeHistorySemester).filter(
        GradeHistorySemester.user_id == user_id
    ).delete(synchronize_session=False)
    db.flush()

    item_count = 0
    for sem in semesters:
        sem_key = (getattr(sem, "semKey", None) or "").strip()
        if not sem_key:
            continue
        row = GradeHistorySemester(user_id=user_id, semester_key=sem_key)
        db.add(row)
        db.flush()
        for c in getattr(sem, "courses", None) or []:
            name = (getattr(c, "name", None) or "").strip()
            if not name:
                continue
            db.add(
                GradeHistoryItem(
                    semester_id=row.id,
                    code=(getattr(c, "code", None) or None),
                    name=name,
                    category=(getattr(c, "category", None) or None),
                    credits=float(getattr(c, "credits", 3.0) or 0.0),
                    grade=(getattr(c, "grade", None) or None),
                    grade_point=getattr(c, "gradePoint", None),
                )
            )
            item_count += 1
    db.flush()   # autoflush=False — 파생 재계산이 방금 쓴 행을 보게 한다
    return item_count


# ---------------------------------------------------------------------------
# course_history 파생
# ---------------------------------------------------------------------------

def _collect_source_tokens(db: Session, user_id: int) -> list[str]:
    """두 원본 저장소에서 이수 토큰을 모은다."""
    tokens: list[str] = list(get_completed_codes(db, user_id))

    rows = (
        db.query(GradeHistoryItem)
        .join(GradeHistorySemester, GradeHistoryItem.semester_id == GradeHistorySemester.id)
        .filter(GradeHistorySemester.user_id == user_id)
        .all()
    )
    for it in rows:
        # F/NP/W 는 학점 미인정 — 이수로 보지 않는다
        if (it.grade or "").upper() in NON_CREDIT_GRADES:
            continue
        if it.code and it.code.strip():
            tokens.append(it.code.strip())
        elif it.name:
            tokens.append(f"{NAME_PREFIX}{it.name.strip()}")
    return tokens


def rebuild_course_history(db: Session, student: Student) -> dict:
    """두 원본 저장소로부터 course_history(status='done') 를 다시 계산한다.

    - 사용자가 직접 넣지 않은 `in_progress` 행은 건드리지 않는다.
    - 해석하지 못한 토큰 수를 함께 반환해, 집계에서 빠진 양을 UI가 알 수 있게 한다.
    """
    tokens = _collect_source_tokens(db, student.user_id)
    resolved, unresolved = resolve_tokens(db, tokens)
    target_ids = set(resolved.values())

    existing = (
        db.query(CourseHistory)
        .filter(CourseHistory.student_id == student.id)
        .all()
    )
    existing_done = {h.course_id for h in existing if h.status == "done"}
    protected = {h.course_id for h in existing if h.status != "done"}

    to_add = target_ids - existing_done - protected
    to_remove = existing_done - target_ids

    for course_id in to_add:
        db.add(CourseHistory(student_id=student.id, course_id=course_id, status="done"))

    if to_remove:
        (
            db.query(CourseHistory)
            .filter(
                CourseHistory.student_id == student.id,
                CourseHistory.status == "done",
                CourseHistory.course_id.in_(to_remove),
            )
            .delete(synchronize_session=False)
        )

    return {
        "resolved": len(target_ids),
        "unresolved": len(unresolved),
        "unresolved_tokens": unresolved[:20],  # 응답 비대화 방지
        "added": len(to_add),
        "removed": len(to_remove),
        "synced_at": datetime.utcnow(),
    }


def unresolved_count(db: Session, student: Student) -> int:
    """졸업요건 분석에서 빠진 항목 수 — 응답에 붙여 UI가 표시할 수 있게 한다."""
    tokens = _collect_source_tokens(db, student.user_id)
    _, unresolved = resolve_tokens(db, tokens)
    return len(unresolved)
