"""시간표 문자열 파서 — 실데이터에서 나오는 표기 형태를 고정한다."""
import pytest

from app.core.timetable_parser import TimetableParseError, parse_timetable_string


def test_단일_강의실_연속교시():
    assert parse_timetable_string("종합606(화1,2,3)") == [
        {"room": "종합606", "day": "tue", "periods": [1, 2, 3]}
    ]


def test_다중_강의실_같은요일():
    """한 과목이 요일·강의실을 나눠 쓰는 경우 — 슬롯이 분리돼야 한다."""
    assert parse_timetable_string("미래103(화1,2),미래B102(화3,4)") == [
        {"room": "미래103", "day": "tue", "periods": [1, 2]},
        {"room": "미래B102", "day": "tue", "periods": [3, 4]},
    ]


def test_이러닝_강의실_없음():
    """괄호 앞 강의실 표기가 없는 이러닝 강의 — room 은 None, 슬롯은 유지."""
    assert parse_timetable_string("(토10,11,12)") == [
        {"room": None, "day": "sat", "periods": [10, 11, 12]}
    ]


def test_영문_숫자_시작_건물명():
    """IT·2공대 등 한글로 시작하지 않는 건물명도 파싱돼야 한다."""
    assert parse_timetable_string("IT301(월5)") == [
        {"room": "IT301", "day": "mon", "periods": [5]}
    ]
    assert parse_timetable_string("2공대204(금7,8)") == [
        {"room": "2공대204", "day": "fri", "periods": [7, 8]}
    ]


@pytest.mark.parametrize("value", [None, "", "   "])
def test_빈값은_빈리스트(value):
    assert parse_timetable_string(value) == []


def test_형식_불일치는_예외():
    with pytest.raises(TimetableParseError):
        parse_timetable_string("강의실만있고교시없음")


def test_알수없는_요일은_예외():
    with pytest.raises(TimetableParseError):
        parse_timetable_string("종합606(X1,2)")
