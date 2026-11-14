"""
app/schemas/user_sync.py

클라이언트 이수 이력 동기화 스키마.
필드명은 프론트 localStorage 구조(camelCase)를 그대로 따른다 — 변환 비용을 줄이기 위함.
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


# ── 필수과목 체크리스트 ────────────────────────────────────────
class CompletedCodesIn(BaseModel):
    """학수번호 또는 '@n:과목명' 토큰 목록."""
    codes: List[str] = Field(default_factory=list, max_length=2000)


class SyncStats(BaseModel):
    """course_history 파생 결과 — 집계에 반영된 양과 누락된 양."""
    resolved: int = 0
    unresolved: int = 0
    unresolved_tokens: List[str] = Field(default_factory=list)
    added: int = 0
    removed: int = 0
    synced_at: Optional[datetime] = None


class CompletedCodesOut(BaseModel):
    codes: List[str] = Field(default_factory=list)
    stats: Optional[SyncStats] = None


# ── 학기별 수강 이력 ───────────────────────────────────────────
class GradeHistoryItemIn(BaseModel):
    code: Optional[str] = None
    name: str
    category: Optional[str] = None
    credits: float = 3.0
    grade: Optional[str] = None
    gradePoint: Optional[float] = None


class GradeHistoryItemOut(GradeHistoryItemIn):
    id: int

    class Config:
        from_attributes = True


class SemesterIn(BaseModel):
    semKey: str          # "2025-1"
    courses: List[GradeHistoryItemIn] = Field(default_factory=list)


class SemesterOut(BaseModel):
    id: int
    semKey: str
    courses: List[GradeHistoryItemOut] = Field(default_factory=list)

    class Config:
        from_attributes = True


class GradeHistoryBulkIn(BaseModel):
    """프론트 swGradeHistory 전체 { semKey: courses[] } 를 배열로 평탄화한 형태."""
    semesters: List[SemesterIn] = Field(default_factory=list, max_length=60)


class GradeHistoryOut(BaseModel):
    semesters: List[SemesterOut] = Field(default_factory=list)
    stats: Optional[SyncStats] = None
