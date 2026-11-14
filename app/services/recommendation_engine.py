import json
import random
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session, selectinload

from app.core.category import (
    ELECTIVE_TYPES,
    REQUIRED_TYPES,
    course_type_label,
    grad_category_of,
)
from app.core.period import PERIOD_START_TIME, PERIOD_END_TIME, DAY_KR, DAY_KR_SHORT
from app.models.course import Course, CourseSchedule, CourseHistory
from app.models.student import Student
from app.models.timetable import (
    TimetableRecommendation, RecommendationPlan, PlanCourse, SavedTimetable
)
from app.schemas.timetable import RecommendRequest

SEMESTER = "2026-1"

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat"]

# 전공 계열 course_type — 학과 필터 대상 (교양은 전체 공유)
MAJOR_TYPES = {"major_required", "major_elective", "major_basic"}
# 학과 전공 후보가 이 수치 미만이면 "학과 강의 데이터 부족" 으로 보고 경고한다.
# (예전에는 이 기준으로 조용히 전체 전공까지 넓혔다 — 지금은 알리기만 한다)
MIN_MAJOR_SUBJECTS = 5
# 학과 매칭 시 떼어내는 접미사
_DEPT_SUFFIXES = ("전공", "학부", "학과", "대학", "과")


def _normalize_dept(name: Optional[str]) -> str:
    """학과/전공명 정규화 — 공백 제거 + 접미사(전공/학부/학과/대학/과) 반복 제거 + 소문자."""
    if not name:
        return ""
    s = re.sub(r"\s+", "", str(name))
    changed = True
    while changed:
        changed = False
        for suf in _DEPT_SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf):
                s = s[: -len(suf)]
                changed = True
    return s.lower()


def _student_dept_keys(student: Student) -> set[str]:
    """학생의 학과·전공을 정규화한 키 집합."""
    keys = set()
    for v in (getattr(student, "department", None), getattr(student, "major", None)):
        n = _normalize_dept(v)
        if len(n) >= 2:
            keys.add(n)
    return keys


@lru_cache(maxsize=1)
def _dept_affiliations() -> dict[str, set[str]]:
    """전공/학부 이름 → 같은 소속으로 볼 수 있는 이름 집합.

    seed/data/uni_data.json 의 단과대 → 학부 → 전공 트리를 근거로 만든다.
    추측(문자열 유사도)보다 실제 학사 구조를 우선 쓰기 위한 것.
    """
    path = Path(__file__).resolve().parent.parent.parent / "seed" / "data" / "uni_data.json"
    table: dict[str, set[str]] = {}

    def link(a: str, b: str) -> None:
        ka, kb = _normalize_dept(a), _normalize_dept(b)
        if len(ka) < 2 or len(kb) < 2:
            return
        table.setdefault(ka, set()).add(kb)
        table.setdefault(kb, set()).add(ka)

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return table

    for _college, value in raw.items():
        if isinstance(value, list):
            continue  # 학부 계층이 없는 단과대 — 연결할 상위가 없다
        for dept_name, majors in (value or {}).items():
            for major in majors or []:
                link(dept_name, major)   # 학부 ↔ 소속 전공
    return table


def _dept_key_matches(course_key: str, student_key: str) -> bool:
    """학과명 두 개가 같은 소속을 가리키는지.

    완전 일치, 또는 한쪽이 다른 쪽의 **접두사**일 때만 같은 소속으로 본다.

    접두사로 제한하는 이유 — 실제 학과명 94종으로 검사해 보면 임의 부분문자열
    매칭은 서로 다른 학과를 32쌍이나 연결했고, 그 대부분이 접미사 포함이었다.

        경영       ⊂ 관광경영 / 외식경영 / 호텔경영     ← 별개 전공, 오연결
        데이터과학부 ⊂ AI데이터과학부                   ← 별개 학부, 오연결
        작곡과     ⊂ 아트앤테크놀로지작곡과            ← 별개 학과, 오연결

    반면 정상적인 학부→전공 관계는 접두사 형태로 나타난다.

        컴퓨터(학부) ⊂ 컴퓨터SW                        ← 같은 소속, 유지해야 함
        경제(학부)   ⊂ 경제금융                        ← 같은 소속, 유지해야 함

    타 학과 과목을 잘못 넣는 쪽이 후보를 조금 놓치는 쪽보다 해롭다는 판단.
    """
    if not course_key or not student_key:
        return False
    if course_key == student_key:
        return True
    # 1순위 — 학사 구조상 같은 소속으로 등록된 쌍 (학부 ↔ 전공)
    if course_key in _dept_affiliations().get(student_key, ()):
        return True
    # 2순위 — 트리에 없는 표기(야간·구과정 등)를 위한 접두사 규칙
    shorter, longer = sorted((course_key, student_key), key=len)
    return longer.startswith(shorter)


def _course_dept_matches(course: Course, dept_keys: set[str]) -> bool:
    """전공 과목이 학생 학과에 속하는지 — belong_dept / offering_dept 기준 매칭."""
    if not dept_keys:
        return True  # 학과 정보가 없으면 필터하지 않음
    for field in (course.belong_dept, course.offering_dept):
        n = _normalize_dept(field)
        if len(n) < 2:
            continue
        for k in dept_keys:
            if _dept_key_matches(n, k):
                return True
    return False


def _make_rec_id() -> str:
    return f"REC-{datetime.utcnow().strftime('%Y%m%d')}-{random.randint(100, 999)}"


def _make_plan_id(idx: int) -> str:
    return f"PLAN-{idx:03d}"


def _get_slots(schedules) -> set:
    slots = set()
    for s in schedules:
        for p in range(s.start_period, s.end_period + 1):
            slots.add((s.day, p))
    return slots


def _has_conflict(slots: set, candidate_slots: set) -> bool:
    return bool(slots & candidate_slots)


def _gap_score(candidate_slots: set, occupied: set, preference: str) -> int:
    """연강/공강 선호 점수.
    compact(연강): 기존 수업과 같은 요일에서 바로 앞/뒤 교시면 가산 → 수업이 붙음.
    spread(공강): 붙는 걸 감점 → 수업이 흩어져 공강이 생김.
    any: 항상 0 → 기존 동작(첫 유효 후보 선택)과 동일.
    """
    if preference == "any" or not occupied:
        return 0
    adjacency = 0
    for (day, p) in candidate_slots:
        if (day, p - 1) in occupied or (day, p + 1) in occupied:
            adjacency += 1
    return adjacency if preference == "compact" else -adjacency


def _violates_free_days(candidate_slots: set, free_days: list) -> bool:
    return any(day in free_days for day, _ in candidate_slots)


def _passes_time_preference(schedules, time_preference: str, start_hour: int) -> bool:
    for s in schedules:
        if PERIOD_START_TIME[s.start_period] < f"{start_hour:02d}:00":
            return False
    if time_preference == "morning":
        return all(s.end_period <= 5 for s in schedules)
    if time_preference == "afternoon":
        return all(s.start_period >= 3 for s in schedules)
    return True


def _passes_grade_limit(course: Course, student_grade: int) -> bool:
    """학년별 제한인원이 명시된 경우, 본인 학년 정원이 0이면 제외."""
    if not course.grade_limits:
        return True
    limit = course.grade_limits.get(str(student_grade))
    if limit is None:
        return True
    return limit > 0


def _course_to_dict(course: Course) -> dict:
    schedule = []
    for s in course.schedules:
        room = s.room_name
        if not room and s.room:
            room = f"{s.room.building.name} {s.room.name}" if s.room.building else s.room.name
        schedule.append({
            "day": s.day,
            "start_period": s.start_period,
            "end_period": s.end_period,
            "start_time": PERIOD_START_TIME.get(s.start_period, ""),
            "end_time": PERIOD_END_TIME.get(s.end_period, ""),
            "room": room,
        })

    primary_room = schedule[0]["room"] if schedule else None

    return {
        "course_id": course.course_id,
        "subject_code": course.subject_code,
        "division": course.division,
        "name": course.name,
        "professor": course.professor,
        "credits": course.credits,
        "type": course.course_type,
        "type_label": course_type_label(course.course_type),
        "schedule": schedule,
        "room": primary_room,
        "balance_area": course.balance_area,
        "balance_area_num": course.balance_area_num,
    }


def _group_by_subject(courses: list[Course]) -> dict[str, list[Course]]:
    """같은 subject_code끼리 그룹핑 (분반 충돌 방지용)."""
    groups: dict[str, list[Course]] = {}
    for c in courses:
        groups.setdefault(c.subject_code, []).append(c)
    return groups


def _build_plan(
    required_groups: dict[str, list[Course]],
    elective_groups: dict[str, list[Course]],
    req: RecommendRequest,
    student_grade: int,
    variation: int,
    plan_idx: int,
) -> dict | None:
    free_days = req.free_days or []

    # 그룹 단위로 후보를 만듦: 같은 과목코드(다른 분반) 중 1개만 선택
    all_groups = {**elective_groups, **required_groups}
    rng = random.Random(variation * 42)

    # course_type 우선순위 — 전공필수 → 전공교양 → 전공선택 → 핵심교양 → 균형교양 → 자유선택
    _TYPE_PRIORITY = {
        "major_required": 0, "major_basic": 1, "major_elective": 2,
        "core_general": 3, "balance_general": 4, "free_general": 5,
    }
    _unmet_areas = set(req.unmet_balance_areas or [])

    def _group_priority(key: str) -> tuple:
        """tier 정렬용 우선순위. 작을수록 먼저.
        반환값은 (type_pri, area_bonus) 튜플 — Python 튜플 비교로 자연 정렬됨.
        균형교양 그룹 중 학생이 아직 미이수인 영역의 과목이면 area_bonus=-1로 상위 boost.
        """
        courses = all_groups.get(key) or []
        type_pri = min((_TYPE_PRIORITY.get(c.course_type, 9) for c in courses), default=9)
        area_bonus = 0
        if type_pri == _TYPE_PRIORITY["balance_general"] and _unmet_areas:
            for c in courses:
                an = getattr(c, "balance_area_num", None)
                if an and an in _unmet_areas:
                    area_bonus = -1   # 같은 tier 내에서 위로 올림
                    break
        return (type_pri, area_bonus)

    # tier 안에서는 셔플(플랜별 다양성), tier 순서는 우선순위 고정 — 전공이 먼저 채워짐
    group_keys = list(all_groups.keys())
    rng.shuffle(group_keys)
    group_keys.sort(key=_group_priority)

    selected: list[Course] = []
    selected_subjects: set[str] = set()
    occupied: set = set()
    total_credits = 0
    # 어떤 조건 때문에 후보가 탈락했는지 — 목표 학점 미달 시 원인 설명에 쓴다
    blocked = {"enrollment_quota": 0, "time_conflict": 0, "free_days": 0, "time_preference": 0}

    for key in group_keys:
        if total_credits >= req.target_credits:
            break
        if key in selected_subjects:
            continue

        candidates = all_groups.get(key) or []
        # 분반 후보들을 셔플하여 다양성 확보
        shuffled = list(candidates)
        rng.shuffle(shuffled)

        # 유효한 후보 중 연강/공강 선호 점수가 가장 높은 분반 선택
        # (gap_preference="any"면 점수가 모두 0 → 셔플 순서상 첫 후보가 선택됨)
        best_course = None
        best_slots = None
        best_score = None
        for course in shuffled:
            if not course.schedules:
                continue
            # 필수 조건
            if not _passes_grade_limit(course, student_grade):
                blocked["enrollment_quota"] += 1
                continue
            course_slots = _get_slots(course.schedules)
            if _has_conflict(occupied, course_slots):
                blocked["time_conflict"] += 1
                continue
            # 요청 조건 — 사용자가 건 조건. 몇 개가 이 때문에 걸러졌는지 센다
            if _violates_free_days(course_slots, free_days):
                blocked["free_days"] += 1
                continue
            if not _passes_time_preference(course.schedules, req.time_preference, req.start_hour):
                blocked["time_preference"] += 1
                continue
            # 선호 조건 — 점수로만 반영, 후보를 배제하지 않는다
            score = _gap_score(course_slots, occupied, req.gap_preference)
            if best_score is None or score > best_score:
                best_score = score
                best_course = course
                best_slots = course_slots

        if best_course is not None:
            selected.append(best_course)
            selected_subjects.add(best_course.subject_code)
            occupied.update(best_slots)
            total_credits += best_course.credits

    # 예전에는 목표 학점에 못 미치면 플랜을 통째로 버렸다. 그러면 결과가 비어
    # 프론트가 조건을 임의로 완화해 재요청하게 되고, 사용자는 자기가 건 조건이
    # 무시된 줄 모른다. 이제는 플랜을 돌려주되 미달 사실과 원인을 함께 싣는다.
    if not selected:
        return None

    actual_free_days = sorted(set(WEEKDAYS) - {day for day, _ in occupied})
    free_days_kr = [DAY_KR[d] for d in actual_free_days if d in DAY_KR]

    tag_parts = [DAY_KR_SHORT[d] for d in actual_free_days[:2] if d in DAY_KR_SHORT]
    tag = "·".join(tag_parts) + " 공강" if tag_parts else f"플랜 {plan_idx + 1}"

    reason = _generate_reason(selected, actual_free_days, req)

    breakdown: dict[str, int] = {
        "major_required": 0, "major_elective": 0,
        "general_required": 0, "general_elective": 0,
    }
    for c in selected:
        cat = grad_category_of(c.course_type)
        if cat in breakdown:
            breakdown[cat] += c.credits

    shortfall = max(0, req.target_credits - total_credits)

    return {
        "plan_id": _make_plan_id(plan_idx + 1),
        "tag": tag,
        "free_days": free_days_kr,
        "reason": reason,
        "total_credits": total_credits,
        "credit_breakdown": breakdown,
        "course_count": len(selected),
        "courses": [_course_to_dict(c) for c in selected],
        # 목표 학점 달성 여부와 미달 원인 — 조건을 조용히 풀지 않기 위한 정보
        "target_credits": req.target_credits,
        "meets_target": shortfall == 0,
        "shortfall_credits": shortfall,
        "blocked_by": {k: v for k, v in blocked.items() if v > 0},
        "_selected": selected,
    }


def _generate_reason(selected: list[Course], actual_free_days: list, req: RecommendRequest) -> str:
    free_str = "·".join(DAY_KR_SHORT[d] for d in actual_free_days[:2] if d in DAY_KR_SHORT) if actual_free_days else ""
    required_cnt = sum(1 for c in selected if c.course_type in REQUIRED_TYPES)
    elective_cnt = len(selected) - required_cnt

    parts = []
    if free_str:
        parts.append(f"{free_str} 공강")
    if req.time_preference == "morning":
        parts.append("오전 집중형")
    elif req.time_preference == "afternoon":
        parts.append("오후 집중형")
    if req.gap_preference == "compact":
        parts.append("연강 위주")
    elif req.gap_preference == "spread":
        parts.append("공강 여유")
    parts.append(f"필수 {required_cnt}과목 + 선택 {elective_cnt}과목 구성")
    return ", ".join(parts)


def create_recommendation(student: Student, req: RecommendRequest, db: Session) -> dict:
    """추천 생성.

    조건을 두 층으로 나눠 적용한다.

      필수 조건 (hard) — 위반하면 절대 추천하지 않는다
        · 학과 일치 (전공 과목 한정, 교양은 전체 공유)
        · 이미 이수한 과목 제외
        · 수강 가능 학년 (target_grade)
        · 학년별 정원 0인 과목 제외
        · 시간 충돌 없음 / 스케줄 정보 존재

      요청 조건 (requested) — 사용자가 건 조건. 지키되, 이것 때문에 후보가
      줄었으면 몇 개가 걸러졌는지 알린다
        · 공강 요일 / 시간대 선호 / 시작 교시

      선호 조건 (preference) — 점수로만 반영, 결과를 막지 않는다
        · 연강·공강 선호 / 미이수 균형교양 영역 우선

    후보가 부족해도 **서버가 임의로 범위를 넓히지 않는다.** 부족한 이유를
    diagnostics 로 돌려주고, 확대 여부는 사용자가 allow_other_departments 로 정한다.
    """
    history_subjects = {
        c.subject_code
        for c in (
            db.query(Course)
            .join(CourseHistory, Course.course_id == CourseHistory.course_id)
            .filter(
                CourseHistory.student_id == student.id,
                CourseHistory.status.in_(["done", "in_progress"]),
            )
            .all()
        )
    }

    all_courses = (
        db.query(Course)
        .options(selectinload(Course.schedules))
        .filter(Course.semester == SEMESTER)
        .all()
    )

    # 클라이언트 체크리스트에서 이수 표시한 과목도 제외
    client_completed_codes = set(req.completed_subject_codes or [])
    client_completed_names = {n.strip() for n in (req.completed_course_names or []) if n and n.strip()}
    excluded_codes = history_subjects | client_completed_codes

    # ── 필수 조건을 단계별로 적용하며 후보 수를 기록 (부족 원인 설명용) ──
    funnel: dict[str, int] = {"semester_total": len(all_courses)}

    stage = [c for c in all_courses if c.schedules]
    funnel["with_schedule"] = len(stage)

    stage = [
        c for c in stage
        if c.subject_code not in excluded_codes
        and not (client_completed_names and c.name and c.name.strip() in client_completed_names)
    ]
    funnel["after_completed_excluded"] = len(stage)

    stage = [c for c in stage if c.target_grade is None or c.target_grade <= student.grade]
    funnel["after_target_grade"] = len(stage)

    stage = [c for c in stage if _passes_grade_limit(c, student.grade)]
    funnel["after_enrollment_quota"] = len(stage)

    # ── 학과 일치 (필수 조건) ──
    dept_keys = _student_dept_keys(student)
    major_all = [c for c in stage if c.course_type in MAJOR_TYPES]
    general = [c for c in stage if c.course_type not in MAJOR_TYPES]
    major_in_dept = [c for c in major_all if _course_dept_matches(c, dept_keys)]

    funnel["major_total"] = len(major_all)
    funnel["major_in_department"] = len(major_in_dept)
    funnel["general"] = len(general)

    warnings: list[dict] = []
    relaxed: list[str] = []

    if req.allow_other_departments:
        major = major_all
        relaxed.append("department_match")
        if len(major_all) > len(major_in_dept):
            warnings.append({
                "code": "OTHER_DEPARTMENT_INCLUDED",
                "message": (
                    f"사용자 요청으로 타 학과 전공과목까지 포함했습니다. "
                    f"({len(major_in_dept)}개 → {len(major_all)}개)"
                ),
            })
    else:
        major = major_in_dept
        distinct_subjects = len({c.subject_code for c in major_in_dept})
        if distinct_subjects < MIN_MAJOR_SUBJECTS:
            # 예전에는 이 지점에서 조용히 전체 전공으로 넓혔다. 추천의 유효성을
            # 해치므로, 이제는 사실만 알리고 확대 여부는 사용자가 정하게 한다.
            warnings.append({
                "code": "MAJOR_POOL_SMALL",
                "message": (
                    f"'{student.department}' 소속으로 확인된 전공 과목이 "
                    f"{distinct_subjects}개뿐입니다. 학과 강의 데이터가 부족하면 "
                    f"전공이 적게 배정될 수 있습니다."
                ),
                "suggestion": "allow_other_departments",
                "suggestion_label": "타 학과 전공과목까지 포함해 다시 추천받기",
            })

    available = major + general
    required = [c for c in available if c.course_type in REQUIRED_TYPES]
    elective = [c for c in available if c.course_type in ELECTIVE_TYPES]

    required_groups = _group_by_subject(required)
    elective_groups = _group_by_subject(elective)

    plans_data = []
    for i in range(req.plan_count):
        plan = _build_plan(required_groups, elective_groups, req, student.grade, variation=i, plan_idx=i)
        if plan:
            plans_data.append(plan)

    # ── 결과 진단: 부족하면 원인을 알린다 (조건을 임의로 풀지 않는다) ──
    if not plans_data:
        warnings.append({
            "code": "NO_PLAN",
            "message": "요청하신 조건을 모두 만족하는 과목 조합을 찾지 못했습니다.",
            "suggestion": "relax_requested_constraints",
            "suggestion_label": "공강 요일·시간대 조건을 완화해 다시 시도",
        })
    else:
        worst = min(plans_data, key=lambda p: p["total_credits"])
        if not worst["meets_target"]:
            causes = worst.get("blocked_by") or {}
            cause_label = {
                "free_days": "공강 요일 조건",
                "time_preference": "시간대·시작 교시 조건",
                "time_conflict": "시간 충돌",
                "enrollment_quota": "학년별 정원",
            }
            top = sorted(causes.items(), key=lambda kv: -kv[1])[:2]
            detail = ", ".join(f"{cause_label.get(k, k)}({v}건)" for k, v in top)
            warnings.append({
                "code": "TARGET_CREDITS_SHORTFALL",
                "message": (
                    f"목표 {req.target_credits}학점에 {worst['shortfall_credits']}학점 모자랍니다."
                    + (f" 주로 {detail} 때문에 후보가 제외됐습니다." if detail else "")
                ),
                "suggestion": "relax_requested_constraints",
                "suggestion_label": "조건을 완화해 다시 시도",
            })

    rec_id = _make_rec_id()

    # plan_id는 전역 PK이므로 rec_id를 접두사로 붙여 유일성 보장
    for i, plan_data in enumerate(plans_data):
        plan_data["plan_id"] = f"{rec_id}-P{i + 1:02d}"

    rec = TimetableRecommendation(
        recommendation_id=rec_id,
        student_id=student.id,
        params=req.model_dump(),
        status="completed",
    )
    db.add(rec)
    db.flush()

    for plan_data in plans_data:
        plan = RecommendationPlan(
            plan_id=plan_data["plan_id"],
            recommendation_id=rec_id,
            tag=plan_data["tag"],
            free_days=plan_data["free_days"],
            reason=plan_data["reason"],
            total_credits=plan_data["total_credits"],
        )
        db.add(plan)
        db.flush()
        for course in plan_data["_selected"]:
            db.add(PlanCourse(plan_id=plan_data["plan_id"], course_id=course.course_id))

    db.commit()
    db.refresh(rec)

    diagnostics = {
        "constraints": {
            # 위반 시 절대 추천하지 않는 조건
            "hard": [
                "department_match" if not req.allow_other_departments else None,
                "already_completed_excluded",
                "target_grade",
                "enrollment_quota",
                "no_time_conflict",
            ],
            # 사용자가 건 조건 — 지키되 부족하면 원인을 알린다
            "requested": {
                "free_days": req.free_days or [],
                "time_preference": req.time_preference,
                "start_hour": req.start_hour,
                "target_credits": req.target_credits,
            },
            # 점수로만 반영하는 선호
            "preferences": {
                "gap_preference": req.gap_preference,
                "unmet_balance_areas": req.unmet_balance_areas or [],
            },
            # 사용자가 명시적으로 완화한 항목
            "relaxed": relaxed,
        },
        "candidate_funnel": funnel,
        "warnings": warnings,
    }
    diagnostics["constraints"]["hard"] = [h for h in diagnostics["constraints"]["hard"] if h]

    return _serialize_recommendation(rec, plans_data, diagnostics)


def get_recommendation(rec_id: str, student: Student, db: Session) -> dict | None:
    rec = db.query(TimetableRecommendation).filter(
        TimetableRecommendation.recommendation_id == rec_id,
        TimetableRecommendation.student_id == student.id,
    ).first()
    if not rec:
        return None

    plans_data = []
    for plan in rec.plans:
        courses = [pc.course for pc in plan.plan_courses]
        breakdown: dict[str, int] = {
            "major_required": 0, "major_elective": 0,
            "general_required": 0, "general_elective": 0,
        }
        for c in courses:
            cat = grad_category_of(c.course_type)
            if cat in breakdown:
                breakdown[cat] += c.credits
        plans_data.append({
            "plan_id": plan.plan_id,
            "tag": plan.tag,
            "free_days": plan.free_days or [],
            "reason": plan.reason,
            "total_credits": plan.total_credits,
            "credit_breakdown": breakdown,
            "course_count": len(courses),
            "courses": [_course_to_dict(c) for c in courses],
        })

    return {
        "recommendation_id": rec.recommendation_id,
        "status": rec.status,
        "created_at": rec.created_at,
        "plans": plans_data,
    }


def save_timetable(student: Student, rec_id: str, plan_id: str, semester: Optional[str], db: Session) -> dict:
    from fastapi import HTTPException, status as http_status

    rec = db.query(TimetableRecommendation).filter(
        TimetableRecommendation.recommendation_id == rec_id,
        TimetableRecommendation.student_id == student.id,
    ).first()
    if not rec:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail={"code": "NOT_FOUND", "message": "추천 결과를 찾을 수 없습니다."},
        )

    plan = db.query(RecommendationPlan).filter(
        RecommendationPlan.plan_id == plan_id,
        RecommendationPlan.recommendation_id == rec_id,
    ).first()
    if not plan:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail={"code": "NOT_FOUND", "message": "플랜을 찾을 수 없습니다."},
        )

    final_semester = semester or SEMESTER
    existing = db.query(SavedTimetable).filter(
        SavedTimetable.student_id == student.id,
        SavedTimetable.plan_id == plan_id,
    ).first()
    if existing:
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail={"code": "CONFLICT", "message": "이미 저장된 시간표입니다."},
        )

    tt_id = f"TT-{datetime.utcnow().strftime('%Y%m%d')}-{random.randint(100, 999)}"
    saved = SavedTimetable(
        timetable_id=tt_id,
        student_id=student.id,
        recommendation_id=rec_id,
        plan_id=plan_id,
        semester=final_semester,
    )
    db.add(saved)
    db.commit()
    db.refresh(saved)

    course_count = db.query(PlanCourse).filter(PlanCourse.plan_id == plan_id).count()

    return {
        "timetable_id": saved.timetable_id,
        "semester": saved.semester,
        "plan_id": plan_id,
        "tag": plan.tag,
        "total_credits": plan.total_credits,
        "course_count": course_count,
        "saved_at": saved.saved_at,
    }


def get_saved_timetables(student: Student, semester: Optional[str], db: Session) -> list:
    q = db.query(SavedTimetable).filter(SavedTimetable.student_id == student.id)
    if semester:
        q = q.filter(SavedTimetable.semester == semester)
    saved_list = q.order_by(SavedTimetable.saved_at.desc()).all()

    result = []
    for saved in saved_list:
        plan = saved.plan
        course_count = db.query(PlanCourse).filter(PlanCourse.plan_id == saved.plan_id).count()
        result.append({
            "timetable_id": saved.timetable_id,
            "semester": saved.semester,
            "tag": plan.tag if plan else "",
            "total_credits": plan.total_credits if plan else 0,
            "course_count": course_count,
            "saved_at": saved.saved_at,
        })
    return result


def delete_saved_timetable(student: Student, timetable_id: str, db: Session) -> dict:
    from fastapi import HTTPException, status as http_status

    saved = db.query(SavedTimetable).filter(
        SavedTimetable.timetable_id == timetable_id,
        SavedTimetable.student_id == student.id,
    ).first()
    if not saved:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail={"code": "NOT_FOUND", "message": "저장된 시간표를 찾을 수 없습니다."},
        )
    db.delete(saved)
    db.commit()
    return {"timetable_id": timetable_id}


def _serialize_recommendation(
    rec: TimetableRecommendation,
    plans_data: list,
    diagnostics: dict | None = None,
) -> dict:
    out = {
        "recommendation_id": rec.recommendation_id,
        "status": rec.status,
        "created_at": rec.created_at,
        "plans": [
            {k: v for k, v in p.items() if k != "_selected"}
            for p in plans_data
        ],
    }
    if diagnostics is not None:
        out["diagnostics"] = diagnostics
    return out
