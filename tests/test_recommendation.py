"""추천 엔진 — 필수 조건이 실제로 지켜지는지 검증한다."""
from app.models.course import CourseHistory
from app.services import recommendation_engine as engine

from .conftest import make_course


def _plan(result):
    assert result["plans"], f"플랜이 비었음. warnings={result['diagnostics']['warnings']}"
    return result["plans"][0]


def _subject_codes(plan):
    return [c["subject_code"] for c in plan["courses"]]


# ---------------------------------------------------------------------------
# 필수 조건
# ---------------------------------------------------------------------------

def test_같은_과목의_복수_분반은_하나만_선택된다(db, student, recommend_request):
    """동일 subject_code 의 다른 분반이 한 시간표에 같이 들어가면 안 된다."""
    for div, day in ((1, "mon"), (2, "tue"), (3, "wed")):
        make_course(db, "10611", division=div, name="ICT개론", slots=((day, 1, 2),))

    plan = _plan(engine.create_recommendation(student, recommend_request(), db))
    codes = _subject_codes(plan)
    assert codes.count("10611") == 1, f"같은 과목이 중복 선택됨: {codes}"


def test_시간이_겹치는_과목은_함께_선택되지_않는다(db, student, recommend_request):
    make_course(db, "A001", name="과목A", slots=(("mon", 1, 2),))
    make_course(db, "A002", name="과목B", slots=(("mon", 2, 3),))   # 2교시 충돌
    make_course(db, "A003", name="과목C", slots=(("tue", 1, 2),))

    plan = _plan(engine.create_recommendation(student, recommend_request(), db))

    slots = set()
    for c in plan["courses"]:
        for s in c["schedule"]:
            for p in range(s["start_period"], s["end_period"] + 1):
                key = (s["day"], p)
                assert key not in slots, f"시간 충돌 발생: {key}"
                slots.add(key)


def test_이미_이수한_과목은_제외된다(db, student, recommend_request):
    done = make_course(db, "B001", name="이수한과목", slots=(("mon", 1, 2),))
    make_course(db, "B002", name="안들은과목", slots=(("tue", 1, 2),))
    db.add(CourseHistory(student_id=student.id, course_id=done.course_id, status="done"))
    db.commit()

    plan = _plan(engine.create_recommendation(student, recommend_request(), db))
    assert "B001" not in _subject_codes(plan)


def test_클라이언트가_보낸_이수과목도_제외된다(db, student, recommend_request):
    """체크리스트에서 이수 표시한 과목 — 학수번호와 과목명 양쪽으로 제외."""
    make_course(db, "C001", name="코드로제외", slots=(("mon", 1, 2),))
    make_course(db, "C002", name="이름으로제외", slots=(("tue", 1, 2),))
    make_course(db, "C003", name="남는과목", slots=(("wed", 1, 2),))

    req = recommend_request(
        completed_subject_codes=["C001"],
        completed_course_names=["이름으로제외"],
    )
    plan = _plan(engine.create_recommendation(student, req, db))
    codes = _subject_codes(plan)
    assert "C001" not in codes and "C002" not in codes
    assert "C003" in codes


def test_학년별_정원이_0이면_제외된다(db, student, recommend_request):
    """student.grade == 3 — 3학년 정원이 0인 과목은 추천 대상이 아니다."""
    make_course(db, "D001", name="3학년정원0", slots=(("mon", 1, 2),),
                grade_limits={"1": 30, "3": 0})
    make_course(db, "D002", name="3학년정원있음", slots=(("tue", 1, 2),),
                grade_limits={"3": 20})

    plan = _plan(engine.create_recommendation(student, recommend_request(), db))
    codes = _subject_codes(plan)
    assert "D001" not in codes
    assert "D002" in codes


def test_수강학년을_초과하는_과목은_제외된다(db, student, recommend_request):
    make_course(db, "E001", name="4학년과목", slots=(("mon", 1, 2),), target_grade=4)
    make_course(db, "E002", name="3학년과목", slots=(("tue", 1, 2),), target_grade=3)

    plan = _plan(engine.create_recommendation(student, recommend_request(), db))
    codes = _subject_codes(plan)
    assert "E001" not in codes
    assert "E002" in codes


def test_스케줄이_없는_과목은_제외된다(db, student, recommend_request):
    make_course(db, "F001", name="스케줄없음", slots=())
    make_course(db, "F002", name="스케줄있음", slots=(("mon", 1, 2),))

    plan = _plan(engine.create_recommendation(student, recommend_request(), db))
    assert "F001" not in _subject_codes(plan)


# ---------------------------------------------------------------------------
# 학과 일치 — 필수 조건이며 사용자가 켤 때만 완화된다
# ---------------------------------------------------------------------------

def test_타학과_전공은_기본적으로_추천되지_않는다(db, student, recommend_request):
    make_course(db, "G001", name="타학과전공", belong_dept="간호학과",
                course_type="major_elective", slots=(("mon", 1, 2),))
    make_course(db, "G002", name="교양", belong_dept="교양",
                course_type="core_general", slots=(("tue", 1, 2),))

    result = engine.create_recommendation(student, recommend_request(), db)
    codes = _subject_codes(_plan(result))
    assert "G001" not in codes, "타 학과 전공이 추천됨"
    assert "G002" in codes, "교양은 학과와 무관하게 추천돼야 함"


def test_후보가_부족해도_조용히_넓히지_않고_경고한다(db, student, recommend_request):
    """예전에는 전공 후보 5개 미만이면 전체 학과로 자동 확대했다."""
    make_course(db, "H001", name="타학과전공", belong_dept="간호학과",
                course_type="major_elective", slots=(("mon", 1, 2),))
    make_course(db, "H002", name="내학과전공", belong_dept="컴퓨터SW",
                course_type="major_required", slots=(("tue", 1, 2),))

    result = engine.create_recommendation(student, recommend_request(), db)
    codes = _subject_codes(_plan(result))
    assert "H001" not in codes

    warn_codes = {w["code"] for w in result["diagnostics"]["warnings"]}
    assert "MAJOR_POOL_SMALL" in warn_codes, "후보 부족 사실이 보고되지 않음"


def test_사용자가_허용하면_타학과까지_넓힌다(db, student, recommend_request):
    make_course(db, "I001", name="타학과전공", belong_dept="간호학과",
                course_type="major_elective", slots=(("mon", 1, 2),))

    result = engine.create_recommendation(
        student, recommend_request(allow_other_departments=True), db
    )
    assert "I001" in _subject_codes(_plan(result))
    assert "department_match" in result["diagnostics"]["constraints"]["relaxed"]


# ---------------------------------------------------------------------------
# 학과명 매칭 — 서로 다른 학과를 연결하면 안 된다
# ---------------------------------------------------------------------------

def test_학부_전공_관계는_같은_소속으로_본다():
    m = engine._dept_key_matches
    assert m(engine._normalize_dept("컴퓨터학부"), engine._normalize_dept("컴퓨터SW전공"))
    assert m(engine._normalize_dept("스포츠과학부"), engine._normalize_dept("레저스포츠전공"))
    assert m(engine._normalize_dept("전기전자공학부"), engine._normalize_dept("전기공학전공"))


def test_서로_다른_학과는_연결되지_않는다():
    """접미사 포함으로 잘못 이어지던 실제 사례들."""
    m = engine._dept_key_matches
    n = engine._normalize_dept
    for a, b in [
        ("경영전공", "관광경영전공"),
        ("경영전공", "외식경영전공"),
        ("경영전공", "호텔경영전공"),
        ("데이터과학부", "AI데이터과학부"),
        ("작곡과", "아트앤테크놀로지작곡과"),
        ("자유전공학부", "글로벌자유전공학부"),
        ("행정학전공", "소방행정학과"),
    ]:
        assert not m(n(a), n(b)), f"서로 다른 학과가 연결됨: {a} ~ {b}"
        assert not m(n(b), n(a)), f"서로 다른 학과가 연결됨: {b} ~ {a}"


# ---------------------------------------------------------------------------
# 진단 정보
# ---------------------------------------------------------------------------

def test_목표학점_미달이면_원인과_함께_보고한다(db, student, recommend_request):
    """미달해도 플랜을 버리지 않는다 — 버리면 프론트가 조건을 몰래 풀게 된다."""
    make_course(db, "J001", name="유일한과목", slots=(("mon", 1, 2),), credits=3)

    result = engine.create_recommendation(student, recommend_request(target_credits=18), db)
    plan = _plan(result)

    assert plan["meets_target"] is False
    assert plan["shortfall_credits"] == 15
    assert "TARGET_CREDITS_SHORTFALL" in {w["code"] for w in result["diagnostics"]["warnings"]}


def test_후보_퍼널이_기록된다(db, student, recommend_request):
    make_course(db, "K001", name="과목", slots=(("mon", 1, 2),))
    result = engine.create_recommendation(student, recommend_request(), db)
    funnel = result["diagnostics"]["candidate_funnel"]
    for key in ("semester_total", "with_schedule", "after_completed_excluded",
                "after_target_grade", "after_enrollment_quota", "major_in_department"):
        assert key in funnel


def test_공강요일_조건이_지켜진다(db, student, recommend_request):
    make_course(db, "L001", name="월요일과목", slots=(("mon", 1, 2),))
    make_course(db, "L002", name="화요일과목", slots=(("tue", 1, 2),))

    result = engine.create_recommendation(student, recommend_request(free_days=["mon"]), db)
    plan = _plan(result)
    days = {s["day"] for c in plan["courses"] for s in c["schedule"]}
    assert "mon" not in days
