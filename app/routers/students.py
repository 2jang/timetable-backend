from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import get_current_user, get_current_student
from app.database import get_db
from app.models.user import User
from app.models.student import Student
from app.schemas.student import ProfileUpdateRequest, CreditsUpdateRequest
from app.schemas.user_sync import CompletedCodesIn, GradeHistoryBulkIn
from app.services import student_service, user_sync_service

router = APIRouter(prefix="/students/me", tags=["students"])


@router.put("/profile")
def upsert_profile(
    req: ProfileUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = student_service.upsert_profile(current_user, req, db)
    return {
        "success": True,
        "data": {
            "student_id": student.id,
            "college": student.college,
            "department": student.department,
            "major": student.major,
            "grade": student.grade,
            "admission_type": student.admission_type,
            "transfer_grade": student.transfer_grade,
            "transfer_credits": student.transfer_credits,
            "updated_at": student.updated_at,
        },
    }


@router.get("/profile")
def get_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = student_service.get_profile(current_user, db)
    return {
        "success": True,
        "data": {
            "student_id": student.id,
            "name": current_user.name,
            "college": student.college,
            "department": student.department,
            "major": student.major,
            "grade": student.grade,
            "admission_type": student.admission_type,
            "transfer_grade": student.transfer_grade,
            "transfer_credits": student.transfer_credits,
            "created_at": student.created_at,
            "updated_at": student.updated_at,
        },
    }


@router.get("/credits")
def get_credits(
    db: Session = Depends(get_db),
    student: Student = Depends(get_current_student),
):
    sc = student.credits
    if not sc:
        return {
            "success": True,
            "data": {"major_required": 0, "major_core": 0, "major_elective": 0, "general": 0, "total": 0},
        }
    return {
        "success": True,
        "data": {
            "major_required": sc.major_required,
            "major_core": sc.major_core,
            "major_elective": sc.major_elective,
            "general": sc.general,
            "total": sc.major_required + sc.major_core + sc.major_elective + sc.general,
            "updated_at": sc.updated_at,
        },
    }


@router.put("/credits")
def upsert_credits(
    req: CreditsUpdateRequest,
    db: Session = Depends(get_db),
    student: Student = Depends(get_current_student),
):
    sc = student_service.upsert_credits(student, req, db)
    return {
        "success": True,
        "data": {
            "major_required": sc.major_required,
            "major_core": sc.major_core,
            "major_elective": sc.major_elective,
            "general": sc.general,
            "total": sc.major_required + sc.major_core + sc.major_elective + sc.general,
            "updated_at": sc.updated_at,
        },
    }


# ---------------------------------------------------------------------------
# 이수 이력 동기화
#
# 동기화 기준(충돌 정책): **로그인 상태에서는 서버가 기준**이다.
#   - GET 이 비어 있고 로컬에 값이 있으면 → 클라이언트가 1회 PUT 으로 올린다(최초 이관)
#   - GET 이 값을 반환하면 → 클라이언트는 로컬을 서버 값으로 덮어쓴다
#   - 로컬 수정은 즉시 PUT (write-through). 실패 시 로컬에 남고 다음 로드에서 재시도
# 이 규칙 덕분에 다른 기기에서 로그인해도 같은 이력이 재현된다.
# ---------------------------------------------------------------------------

@router.get("/completed-courses")
def get_completed_courses(
    db: Session = Depends(get_db),
    student: Student = Depends(get_current_student),
):
    """필수과목 체크리스트 이수 토큰 목록."""
    codes = user_sync_service.get_completed_codes(db, student.user_id)
    return {"success": True, "data": {"codes": codes}}


@router.put("/completed-courses")
def put_completed_courses(
    req: CompletedCodesIn,
    db: Session = Depends(get_db),
    student: Student = Depends(get_current_student),
):
    """체크리스트를 통째로 교체하고 course_history 를 다시 계산한다."""
    codes = user_sync_service.replace_completed_codes(db, student.user_id, req.codes)
    stats = user_sync_service.rebuild_course_history(db, student)
    db.commit()
    return {
        "success": True,
        "data": {"codes": codes, "stats": stats},
        "message": "이수 과목이 저장되었습니다.",
    }


@router.get("/grade-history")
def get_grade_history(
    db: Session = Depends(get_db),
    student: Student = Depends(get_current_student),
):
    """학기별 수강 이력."""
    semesters = user_sync_service.get_grade_history(db, student.user_id)
    return {"success": True, "data": {"semesters": semesters}}


@router.put("/grade-history")
def put_grade_history(
    req: GradeHistoryBulkIn,
    db: Session = Depends(get_db),
    student: Student = Depends(get_current_student),
):
    """학기별 수강 이력을 통째로 교체하고 course_history 를 다시 계산한다."""
    user_sync_service.replace_grade_history(db, student.user_id, req.semesters)
    stats = user_sync_service.rebuild_course_history(db, student)
    db.commit()
    semesters = user_sync_service.get_grade_history(db, student.user_id)
    return {
        "success": True,
        "data": {"semesters": semesters, "stats": stats},
        "message": "수강 이력이 저장되었습니다.",
    }
