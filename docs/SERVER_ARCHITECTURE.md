# SERVER ARCHITECTURE

수원대 스마트 시간표 백엔드(`timetable-backend`)의 런타임·코드·데이터 구조 문서.

- 관련 문서: [API_SPEC.md](API_SPEC.md) · [DB_SCHEMA.md](DB_SCHEMA.md) · [INTEGRATION.md](INTEGRATION.md)
- 프론트엔드 레포: [USW-Scytale/timetable-frontend](https://github.com/USW-Scytale/timetable-frontend)

---

## 1. 시스템 구성

```
┌──────────────────────────────┐
│ 브라우저 (학생)              │
│  GitHub Pages                │
│  usw-scytale.github.io       │
│  /timetable-frontend/        │
│  └ index.html (단일 파일 SPA)│
└───────────────┬──────────────┘
                │ HTTPS / JSON   Authorization: Bearer <JWT>
                │ 서버 주소는 로그인 화면 "서버 설정"에서 변경 (localStorage: sw_backend_url)
                ▼
┌──────────────────────────────┐
│ cloudflared tunnel           │   ← 개발/시연 환경
│  *.trycloudflare.com         │      url-watcher.sh 가 server-url.txt 갱신
└───────────────┬──────────────┘
                ▼
┌──────────────────────────────┐
│ uvicorn :8000                │
│  FastAPI app (app.main:app)  │
│   ├ CORS (allow_origins=*)   │
│   ├ 예외 핸들러 (통일 응답)  │
│   └ 8 routers                │
└───────────────┬──────────────┘
                │ SQLAlchemy 2.0 ORM / PyMySQL
                ▼
┌──────────────────────────────┐
│ MySQL 8.0 / MariaDB          │
│  suwon_timetable (utf8mb4)   │
└──────────────────────────────┘
```

**프론트엔드는 정적 호스팅이므로 서버 사이드 렌더링·세션 쿠키가 없다.** 인증은 전적으로 Bearer JWT이고,
사용자 상태의 상당 부분은 브라우저 localStorage에 보관된다.

---

## 2. 런타임 구성

| 항목 | 값 | 정의 위치 |
|---|---|---|
| 프로세스 | `uvicorn app.main:app` (단일 워커) | `app.py` |
| 포트 | 8000 | `app.py` |
| API 문서 | `/docs` (Scalar) | `app/main.py`, `app/api_docs.py` |
| 헬스체크 | `GET /health` → `{"status":"ok"}` | `app/main.py` |
| DB 커넥션 | `pool_pre_ping=True`, `pool_recycle=3600` | `app/database.py` |
| 세션 주입 | `Depends(get_db)` — 요청 단위 `SessionLocal` | `app/database.py` |

### 기동 시퀀스 (lifespan)

`app/main.py`

1. `_require_migrated()` — 모델에 등록된 테이블이 DB에 모두 있는지 확인. 없으면
   `alembic upgrade head` 를 실행하라는 메시지와 함께 기동 실패
2. `seed_reviews(db)` — `reviews` 가 비어 있으면 기본 강의평 7건 삽입 (데이터 작업)
3. 서버 기동

> 스키마 생성 경로는 **Alembic 단일화**다. `create_all` 은 제거됐다 — 마이그레이션을
> 건너뛴 환경과 적용한 환경의 스키마가 달라지는 원인이었다.

---

## 3. 코드 레이어

```
app/
├── main.py          FastAPI 인스턴스, 미들웨어, 라우터 등록, lifespan
├── config.py        pydantic-settings (.env 로딩)
├── database.py      engine / SessionLocal / get_db
├── core/            횡단 관심사
│   ├── auth.py             bcrypt 해싱, JWT 발급/검증, get_current_user / get_current_student
│   ├── category.py         교과구분 6종 ↔ 졸업요건 5종 매핑, 라벨/색상
│   ├── period.py           1~10교시 실제 시간표, 요일 변환, 현재 교시 계산
│   ├── timetable_parser.py "종합606(화1,2,3)" 형식 파서
│   └── exceptions.py       RequestValidationError / HTTPException → 통일 응답
├── models/          SQLAlchemy ORM (DB 구조의 단일 정의처)
├── schemas/         Pydantic 요청/응답 모델
├── routers/         HTTP 엔드포인트 (얇게 유지, 서비스 호출 + 응답 래핑)
└── services/        비즈니스 로직
```

**의존 방향**: `routers → services → models`. `core` 는 모든 계층에서 참조.
라우터는 DB 로직을 갖지 않는 것이 원칙이나, 현재 `app/routers/reviews.py` 와
`app/routers/departments.py` 는 예외적으로 라우터에서 직접 쿼리한다.

### 라우터 목록

| 라우터 | prefix | 인증 | 서비스 |
|---|---|---|---|
| `auth.py` | `/auth` | ✗ | (라우터 내부) |
| `departments.py` | `/departments` | ✗ | (라우터 내부 + `seed/data/uni_data.json`) |
| `students.py` | `/students/me` | ✓ | `student_service` |
| `timetables.py` | `/timetables` | ✓ student | `recommendation_engine` |
| `rooms.py` | `/rooms` | 일부 ✓ | `room_service` |
| `graduation.py` | `/graduation` | ✓ student | `graduation_service` |
| `courses.py` | `/courses` | ✓ | `course_service` |
| `reviews.py` | `/reviews` | POST만 ✓ | (라우터 내부) |

> **경로에 `/v1` 프리픽스는 없다.** 모든 라우터가 루트에 마운트된다.
> INTEGRATION.md와 README의 `/v1/...` 표기는 과거 계획안이며 실제 구현과 다르다.

---

## 4. 요청 처리 흐름

### 4.1 인증

`app/core/auth.py`

```
POST /auth/login
  └ username(또는 email) 조회 → bcrypt verify
     └ create_access_token(user.id)
        payload = {"sub": str(user_id), "exp": utcnow + JWT_EXPIRE_MINUTES}
        HS256 / JWT_SECRET
```

이후 모든 보호 엔드포인트는 `HTTPBearer` 로 토큰을 받아 두 단계 의존성 중 하나를 쓴다.

| 의존성 | 반환 | 실패 시 |
|---|---|---|
| `get_current_user` | `User` | 401 UNAUTHORIZED |
| `get_current_student` | `Student` (user → student 조회) | 401, 또는 프로필 없으면 404 NOT_FOUND |

기본 만료는 1440분(24시간) — `app/config.py`.

### 4.2 응답 규약

성공:

```json
{ "success": true, "data": { }, "message": "선택적 메시지" }
```

실패 (`app/core/exceptions.py`):

```json
{ "success": false, "error": { "code": "NOT_FOUND", "message": "...", "field": "선택적" } }
```

- Pydantic 검증 실패는 FastAPI 기본 422가 아니라 **400 `VALIDATION_ERROR`** 로 변환되고, 첫 번째 오류만 반환한다.
- `HTTPException(detail={"code":..., "message":...})` 형태로 던지면 그대로 `error` 에 실린다.

### 4.3 CORS

`allow_origins=["*"]`, `allow_credentials=True`, 모든 메서드/헤더 허용 — `app/main.py`.
GitHub Pages에서 임의 백엔드 URL로 붙는 구조라 와일드카드를 쓰고 있다(9장 참고).

---

## 5. 핵심 도메인 로직

### 5.1 시간표 추천 엔진

`app/services/recommendation_engine.py` — 가장 큰 모듈(556줄).

```
create_recommendation(student, req, db)
│
├─ 1. 제외 대상 수집
│     course_history(done/in_progress) 의 subject_code
│     + req.completed_subject_codes (프론트 체크리스트)
│     + req.completed_course_names  (학수번호 없는 과목은 이름으로)
│
├─ 2. 후보 로딩
│     Course.semester == "2026-1" 전체 로드 → 파이썬에서 필터
│     · 스케줄 없는 과목 제외
│     · 제외 대상 제외
│     · target_grade > student.grade 제외
│
├─ 3. 학과 필터 (전공 계열만)
│     major_required / major_elective / major_basic 만 대상
│     _normalize_dept(): 공백 제거 + 전공/학부/학과/대학/과 접미사 반복 제거 + 소문자
│     belong_dept / offering_dept 를 uni_data.json 학부-전공 트리로 대조
│     (트리에 없는 표기는 접두사 규칙으로 폴백)
│     ↳ 후보가 부족해도 범위를 넓히지 않는다. 사유를 warnings 로 반환하고
│       확대는 allow_other_departments 로 사용자가 선택
│     교양(핵심/균형/자유)은 필터 없이 전원 공유
│
├─ 4. subject_code 로 그룹핑 — 같은 과목의 다른 분반이 동시에 뽑히지 않게
│
└─ 5. plan_count(1 또는 3) 만큼 _build_plan(variation=i) 반복
      │
      ├ tier 정렬: 전필(0) → 전교(1) → 전선(2) → 핵심교양(3) → 균형교양(4) → 자유(5)
      │   · tier 내부는 Random(variation*42) 로 셔플 → 플랜별 다양성
      │   · unmet_balance_areas 에 해당하는 균형교양은 tier 내 상위로 boost
      │
      ├ 그룹마다 분반 후보를 순회하며 아래를 모두 통과하는 것만 채택
      │   · _passes_grade_limit     : grade_limits[학년] == 0 이면 제외
      │   · _has_conflict           : 기존 선택 슬롯과 교시 충돌
      │   · _violates_free_days     : 요청한 공강 요일 침범
      │   · _passes_time_preference : start_hour 이전 시작 금지 +
      │                               morning(≤5교시) / afternoon(≥3교시)
      │
      ├ 통과 후보 중 _gap_score 최고점 분반 선택
      │   compact: 인접 교시일수록 가산(연강) / spread: 감산(공강) / any: 항상 0
      │
      └ 목표 학점 도달 시 종료. 미달해도 플랜을 버리지 않고
        meets_target / shortfall_credits / blocked_by 를 실어 보낸다
```

- 결과가 부족하면 `diagnostics.warnings` 로 원인을 알린다 (조건을 임의로 풀지 않는다).
- `plan_id` 는 `"{recommendation_id}-P01"` 형태로 전역 유일성을 보장한다.
- 결과는 `timetable_recommendations` / `recommendation_plans` / `plan_courses` 에 영속화된다.

조건은 세 층으로 나뉜다.

| 층 | 항목 | 위반 시 |
|---|---|---|
| 필수(hard) | 학과 일치, 이수 제외, 수강 학년, 학년 정원, 시간 충돌 | 절대 추천 안 함 |
| 요청(requested) | 공강 요일, 시간대, 시작 교시 | 지키되 걸러진 수를 보고 |
| 선호(preference) | 연강·공강, 미이수 균형교양 영역 | 점수로만 반영 |

**요청 필드 중 현재 엔진이 사용하지 않는 것**: `interests`, `plan_period`.
졸업요건(`graduation_requirements`) 기반 부스트도 미구현이며, 균형교양 영역 우선순위만
클라이언트가 계산해 보내주는 `unmet_balance_areas` 로 처리된다.

### 5.2 졸업요건 분석

`app/services/graduation_service.py`

- `_dept_variants()` — `"미디어SW전공"` / `"미디어SW"` 두 표기를 모두 조회해 시드 데이터 표기 차이를 흡수
- `analysis` — `course_history(done)` 의 학점을 `grad_category_of()` 로 5개 카테고리에 합산 후
  `graduation_requirements` 의 요구 학점과 비교. 요건 행이 없으면 `total_required` 기본값 130
  (이 경우 `coverage.total_required_is_default` 가 true 로 내려간다)
- `course_history` 는 이제 `user_sync_service` 가 클라이언트 두 저장소로부터
  재계산해 채운다 — 비어 있어 항상 0학점으로 계산되던 문제가 해소됨
- `checklist` — `required_courses` × `course_history` 결과를 카테고리별로 묶어 반환
- `recommendations` — 체크리스트 미이수 항목 + 전공선택 학점 미달 시 후보 3건
- `prerequisites` — `prerequisites` 테이블로 선수과목 이수 여부와 `can_take` 판정

### 5.3 빈 강의실 / 캠퍼스 경로

`app/services/room_service.py`

| 함수 | 엔드포인트 | 특징 |
|---|---|---|
| `get_all_room_schedules` | `GET /rooms/schedules` | 쿼리 3회로 전체 건물×강의실 주간 점유표 생성. 인증 없음 |
| `get_room_availability` | `GET /rooms/availability` | 강의실×10교시 개별 쿼리 — N+1 (9장) |
| `get_buildings` / `get_walk_edges` | 좌표·고도·지형·별칭 / 간선 | 최단경로 Dijkstra는 **프론트에서** 계산 |

---

## 6. 데이터 파이프라인

```
수원대 강의 원본
      │
      ▼
seed/data/*.json                     ← 레포에 커밋된 정규화 데이터
 ├ course_pool.json     (846KB)  강의 + 시간표 문자열
 ├ campus_buildings.json         건물 좌표/고도/지형/별칭
 ├ walk_edges.json               건물 간 도보 거리
 ├ dept_grad_data.json           학과별 졸업요건
 ├ uni_data.json                 단과대 → 학부 → 전공 트리
 └ room_aliases.json
      │
      ▼  python3 -m seed.seed [--reset] [--semester 2026-1]
seed/seed.py
 ├ reset_tables()           FK 안전 순서로 truncate (--reset)
 ├ seed_buildings()         buildings
 ├ seed_walk_edges()        walk_edges (양방향 자동 생성)
 ├ seed_courses_and_rooms() courses / course_schedules / rooms
 │     · timetable_parser 로 "종합606(화1,2,3)" → (room, day, periods)
 │     · COURSE_TYPE_MAP: mr→major_required, ms→major_elective,
 │                        lr→core_general, ls→balance_general
 └ seed_graduation()        graduation_requirements / required_courses
      │
      ▼  python3 -m seed.seed_balance_areas suwon_electives.json
courses.balance_area / balance_area_num (균형교양 1~6영역) 채움
```

`uni_data.json` 은 시드 외에 **런타임에도** 직접 읽힌다 —
`GET /departments/tree` 와 회원가입 시 단과대 역조회(`app/routers/auth.py`).

---

## 7. 배포

| 스크립트 | 용도 |
|---|---|
| `install.sh` / `install.bat` | 로컬 개발: venv → pip → `alembic upgrade head` → `seed.seed --reset` → `seed_balance_areas` |
| `vibeserver-install.sh` | 팀 배포 계정: MariaDB DB/계정 생성 → `.env` 발급 → 마이그레이션 → 시드 → 기존 프로세스 정리 → `nohup python app.py` → 헬스체크 → `cloudflared tunnel` 기동 |
| `url-watcher.sh` | `logs/tunnel.log` 를 5초 폴링해 `server-url.txt` 를 최신 터널 URL로 갱신 |
| `docker-compose.yml` | MySQL 8 + API 컨테이너 (`--reload` 포함, 개발용) |

터널 URL은 재기동마다 바뀌므로, 프론트는 로그인 화면의 **서버 설정** 패널에서 URL을 교체하는 방식을 쓴다
(`localStorage.sw_backend_url`, 기본값 `https://timetable-backend.2jang.dev`).

---

## 8. 설정 (환경변수)

`app/config.py` — `.env` 에서 로딩.

| 키 | 기본값 | 설명 |
|---|---|---|
| `DATABASE_URL` | `mysql+pymysql://app:app_password@localhost:3306/suwon_timetable` | SQLAlchemy DSN |
| `JWT_SECRET` | `dev-secret-change-in-production` | HS256 서명 키 |
| `JWT_ALGORITHM` | `HS256` | |
| `JWT_EXPIRE_MINUTES` | `1440` | 액세스 토큰 만료 |

---

## 9. 이슈 현황

2026-09-22 리뷰 반영으로 해소된 항목과 남은 항목.

### 해소됨

| 이슈 | 조치 |
|---|---|
| `course_history` 에 쓰기 경로 없음 → 졸업요건 분석이 항상 0학점 기준 | `/students/me/completed-courses`·`/grade-history` 추가. 두 클라이언트 저장소를 원본으로 두고 `course_history` 를 파생 재계산 |
| `user_sync` 모델이 `models/__init__.py` 에 미등록 → 테이블 미생성 | import 등록 + 마이그레이션 `0006` 추가 |
| 프론트가 없는 경로 `/v1/user/completed-courses` 호출 | 실제 엔드포인트로 교체. 프론트 내 `/v1` 참조 제거 |
| `create_all` + Alembic 병행으로 스키마 드리프트 | `create_all` 제거, Alembic 단일화. 기동 시 누락 테이블 검사 후 실패시킴 |
| `reviews` 가 마이그레이션에 없음 | `0006` 에 편입 (기존 환경 대비 존재 여부 확인 후 생성) |
| 추천이 후보 부족 시 타 학과로 조용히 확대 | 제거. 사유를 `diagnostics.warnings` 로 반환하고 `allow_other_departments` 로 사용자가 선택 |
| 학과 퍼지 매칭이 다른 학과를 연결 | `uni_data.json` 학부-전공 트리 우선 + 접두사 규칙. 실제 학과명 94종 전수 검사에서 오연결 14건 제거 |
| 추천 엔진의 `c.schedules` lazy load (N+1) | `selectinload` 적용 |
| 프론트가 조건을 몰래 완화해 재요청 | 제거. 진단을 표시하고 완화는 버튼으로 사용자가 선택 |

### 남음

| # | 이슈 | 위치 | 영향 |
|---|---|---|---|
| 1 | `.env` 가 git에 추적 중 | `.env` | **추적 해제·키 교체 모두 미수행.** DB 계정·JWT_SECRET 이 이력에 남아 있음 |
| 2 | `get_room_availability` N+1 | `app/services/room_service.py` | 강의실당 10+ 쿼리 |
| 3 | `graduation_service` 루프 내 쿼리 | `app/services/graduation_service.py` | 이수 이력·선수과목 조회 N+1 |
| 4 | ID 생성이 `날짜 + random(100~999)` | `_make_rec_id`, `save_timetable` | 하루 900건 상한, 충돌 시 PK 오류 |
| 5 | `SEMESTER = "2026-1"` 하드코딩 | `app/services/recommendation_engine.py` | 학기 전환 시 코드 수정 필요 |
| 6 | 학생 ID 생성 경로 이원화 | `auth.register` vs `student_service` | 데이터 일관성 |
| 7 | CORS `allow_origins=["*"]` | `app/main.py` | 배포 도메인으로 축소 권장 |
| 8 | `.dockerignore` 없음 | `Dockerfile` | `venv/`·`.env` 가 이미지에 포함 |
| 9 | `interests`·`plan_period` 미사용 | 추천 엔진 | 요청은 받지만 반영 안 됨 |
| 10 | 프론트가 로컬 `GRAD_REQUIREMENTS` 우선 | `index.html` | 서버 졸업요건 분석은 폴백으로만 쓰임 |
| 11 | `parse_timetable_string` 이 런타임 경로에서 미사용 | `app/core/timetable_parser.py` | 시드 JSON 이 이미 정규화된 형태라 추출 단계에서만 쓰임 |
