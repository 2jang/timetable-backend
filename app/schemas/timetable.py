from datetime import datetime
from typing import Optional, List, Literal
from pydantic import BaseModel, Field


class RecommendRequest(BaseModel):
    start_hour: int = Field(..., ge=8, le=12)
    time_preference: Literal["morning", "afternoon", "any"]
    free_days: Optional[List[Literal["mon", "tue", "wed", "thu", "fri", "sat"]]] = None
    target_credits: Literal[12, 15, 18, 21]
    plan_period: Literal["single", "year"]
    interests: Optional[List[str]] = None
    plan_count: Literal[1, 3] = 1
    # 연강/공강 선호: compact=수업을 붙여서(연강), spread=공강을 두고 분산, any=상관없음
    gap_preference: Literal["any", "compact", "spread"] = "any"
    # 클라이언트(졸업요건 필수과목 체크리스트)에서 직접 이수 표시한 과목 — 추천에서 제외
    completed_subject_codes: Optional[List[str]] = None
    completed_course_names: Optional[List[str]] = None
    # 미이수 균형교양 영역(1~6) — 해당 영역 과목을 다른 균형교양보다 먼저 추천
    unmet_balance_areas: Optional[List[int]] = None
    # 학과 일치는 기본 필수 조건이다. 후보가 부족할 때 서버가 임의로 타 학과까지
    # 넓히지 않고, 사용자가 명시적으로 이 값을 켤 때만 완화한다.
    allow_other_departments: bool = False


class CourseScheduleOut(BaseModel):
    day: str
    start_period: int
    end_period: int
    start_time: str
    end_time: str
    room: Optional[str] = None


class CourseOut(BaseModel):
    course_id: str
    subject_code: Optional[str] = None
    division: Optional[int] = None
    name: str
    professor: str
    credits: int
    type: str
    type_label: str
    schedule: List[CourseScheduleOut]
    room: Optional[str] = None


class CreditBreakdown(BaseModel):
    major_required: int = 0
    major_elective: int = 0
    general_required: int = 0
    general_elective: int = 0


class PlanOut(BaseModel):
    plan_id: str
    tag: str
    free_days: List[str]
    reason: str
    total_credits: int
    credit_breakdown: Optional[CreditBreakdown] = None
    course_count: Optional[int] = None
    courses: List[CourseOut]


class RecommendationOut(BaseModel):
    recommendation_id: str
    status: str
    created_at: datetime
    plans: List[PlanOut]


class SaveTimetableRequest(BaseModel):
    recommendation_id: str
    plan_id: str
    semester: Optional[str] = None


class SavedTimetableOut(BaseModel):
    timetable_id: str
    semester: str
    plan_id: str
    tag: str
    total_credits: int
    course_count: int
    saved_at: datetime


class SavedTimetableListItem(BaseModel):
    timetable_id: str
    semester: str
    tag: str
    total_credits: int
    course_count: int
    saved_at: datetime
