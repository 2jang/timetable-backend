from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect

from app.api_docs import add_scalar_docs
from app.core.exceptions import validation_exception_handler, http_exception_handler
from app.database import engine, SessionLocal
from app.models import Base
from app.routers import auth, departments, students, timetables, rooms, graduation, courses, reviews
from app.routers.reviews import seed_reviews


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 스키마 생성 경로는 Alembic 으로 단일화한다 (create_all 사용 안 함).
    # 기동 전에 `alembic upgrade head` 가 실행돼 있어야 한다 — install.sh /
    # vibeserver-install.sh 가 이미 수행한다.
    _require_migrated()

    # 강의평 테이블이 비어 있으면 기본 데이터 시드 (스키마가 아닌 데이터 작업)
    db = SessionLocal()
    try:
        seed_reviews(db)
    finally:
        db.close()
    yield


def _require_migrated() -> None:
    """마이그레이션이 적용되지 않은 DB로 기동하는 것을 조기에 막는다.

    예전에는 create_all 이 빠진 테이블을 조용히 만들어줘서, 마이그레이션을 건너뛴
    환경과 적용한 환경의 스키마가 서로 달라지는 원인이 됐다.
    """
    inspector = inspect(engine)
    missing = [t for t in Base.metadata.tables if not inspector.has_table(t)]
    if missing:
        raise RuntimeError(
            "DB 스키마가 최신이 아닙니다. 누락된 테이블: "
            + ", ".join(sorted(missing)[:10])
            + "\n  → `alembic upgrade head` 를 먼저 실행하세요."
        )


app = FastAPI(
    lifespan=lifespan,
    title="수원대 스마트 시간표 API",
    version="1.0",
    # API 문서는 /docs 의 Scalar 화면 하나만 둔다(기본 Swagger UI·ReDoc 은 끈다). 내용은 /openapi.json.
    docs_url=None,
    redoc_url=None,
)
add_scalar_docs(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(HTTPException, http_exception_handler)

app.include_router(auth.router)
app.include_router(departments.router)
app.include_router(students.router)
app.include_router(timetables.router)
app.include_router(rooms.router)
app.include_router(graduation.router)
app.include_router(courses.router)
app.include_router(reviews.router)


@app.get("/health")
def health():
    return {"status": "ok"}
