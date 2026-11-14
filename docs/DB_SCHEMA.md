# DB SCHEMA

`suwon_timetable` 데이터베이스 구조. MySQL 8.0 / MariaDB, `utf8mb4` / `utf8mb4_unicode_ci`.

- 정의처: `app/models/*.py` (SQLAlchemy 2.0 `DeclarativeBase`)
- 관련 문서: [SERVER_ARCHITECTURE.md](SERVER_ARCHITECTURE.md) · [API_SPEC.md](API_SPEC.md)

---

## 1. 전체 구조

20개 테이블, 5개 도메인.

| 도메인 | 테이블 |
|---|---|
| 사용자·학생 | `users`, `students`, `student_credits` |
| 학사 조직 | `colleges`, `departments`, `majors` |
| 강의 | `courses`, `course_schedules`, `prerequisites`, `course_history` |
| 공간 | `buildings`, `rooms`, `walk_edges` |
| 시간표 추천 | `timetable_recommendations`, `recommendation_plans`, `plan_courses`, `saved_timetables` |
| 졸업요건 | `graduation_requirements`, `required_courses` |
| 강의평 | `reviews` |

이 밖에 **모델만 존재하고 DB에 생성되지 않는** 테이블이 3개 더 있다 (6장).

```mermaid
erDiagram
    users ||--o| students : "1:1"
    students ||--o| student_credits : ""
    students ||--o{ course_history : ""
    students ||--o{ timetable_recommendations : ""
    students ||--o{ saved_timetables : ""

    colleges ||--o{ departments : ""
    departments ||--o{ majors : ""

    courses ||--o{ course_schedules : ""
    courses ||--o{ course_history : ""
    courses ||--o{ prerequisites : "선수과목"
    courses ||--o{ plan_courses : ""
    courses ||--o{ required_courses : ""

    buildings ||--o{ rooms : ""
    buildings ||--o{ walk_edges : "도보 간선"
    rooms ||--o{ course_schedules : ""

    timetable_recommendations ||--o{ recommendation_plans : ""
    recommendation_plans ||--o{ plan_courses : ""
    recommendation_plans ||--o{ saved_timetables : ""
```

`reviews` 는 FK 없이 독립적으로 존재한다(`user_id` 는 있으나 제약 없음).

---

## 2. ENUM 정의

| ENUM | 값 | 사용처 |
|---|---|---|
| `course_type_enum` | `major_required`(전공필수) `major_elective`(전공선택) `major_basic`(전공교양) `core_general`(핵심교양) `balance_general`(균형교양) `free_general`(자유선택) | `courses.type` |
| `day_enum` | `mon` `tue` `wed` `thu` `fri` `sat` | `course_schedules.day` |
| `course_status_enum` | `done` `in_progress` `not_taken` | `course_history.status` |
| `admission_type_enum` | `normal` `transfer` | `students.admission_type` |
| `recommendation_status_enum` | `pending` `completed` `failed` | `timetable_recommendations.status` |
| `grad_category_enum` | `major_required` `major_elective` `general_required` `general_elective` `other` | `graduation_requirements.category` |
| `req_course_cat_enum` | `major_required` `general_required` | `required_courses.category` |

### 교과구분 → 졸업요건 카테고리 매핑

`app/core/category.py` 의 `GRAD_CATEGORY_OF`. 6종 교과구분이 5종 졸업요건 카테고리로 접힌다.

| `courses.type` | 한글 | → `grad_category` | 표시색 |
|---|---|---|---|
| `major_required` | 전공필수 | `major_required` | `#3B82F6` |
| `major_basic` | 전공교양 | `major_required` | `#3B82F6` |
| `major_elective` | 전공선택 | `major_elective` | `#7C3AED` |
| `core_general` | 핵심교양 | `general_required` | `#16A34A` |
| `balance_general` | 균형교양 | `general_elective` | `#D97706` |
| `free_general` | 자유선택 | `general_elective` | `#D97706` |

추천 엔진의 "필수성" 판정: `REQUIRED_TYPES = {major_required, core_general}`,
나머지 4종은 `ELECTIVE_TYPES`.

### 시드 JSON → ENUM 매핑

`seed/seed.py` 의 `COURSE_TYPE_MAP`.

| JSON `t` | → `courses.type` |
|---|---|
| `mr` | `major_required` |
| `ms` | `major_elective` |
| `lr` | `core_general` |
| `ls` | `balance_general` |

> `major_basic`(전공교양)과 `free_general`(자유선택)은 시드 경로로 들어오지 않는다.

---

## 3. 테이블 상세

### 3.1 사용자·학생

#### `users` — `app/models/user.py`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `id` | INT | PK, AUTO_INCREMENT | |
| `email` | VARCHAR(255) | UNIQUE, NULL, INDEX | 회원가입 시 `{학번}@suwon.ac.kr` 자동 생성 |
| `username` | VARCHAR(100) | UNIQUE, NULL, INDEX | 로그인 아이디 |
| `name` | VARCHAR(100) | NULL | 강의평 `author` 의 출처 |
| `hashed_password` | VARCHAR(255) | NOT NULL | bcrypt |
| `created_at` | DATETIME | default `utcnow` | |

`email` / `username` 둘 다 nullable이다. 로그인은 `username` 우선, 실패 시 `email` 로 재조회한다.

#### `students` — `app/models/student.py`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `id` | VARCHAR(20) | PK | **학번**(회원가입) 또는 `STU-{연도}{user_id:04d}`(프로필 PUT) |
| `user_id` | INT | FK `users.id`, UNIQUE, NOT NULL | 1:1 |
| `college` | VARCHAR(100) | NOT NULL | |
| `department` | VARCHAR(100) | NOT NULL | `"...전공"` 접미사를 뗀 형태로 저장 |
| `major` | VARCHAR(100) | NULL | 회원가입 경로에서는 항상 `NULL` |
| `grade` | INT | NOT NULL | 1~4 |
| `admission_type` | `admission_type_enum` | NOT NULL | 회원가입 경로는 항상 `normal` |
| `transfer_grade` | INT | NULL | 편입 학년 |
| `transfer_credits` | INT | NULL | 편입 인정 학점 |
| `created_at` / `updated_at` | DATETIME | | |

> ⚠️ PK 생성 규칙이 두 갈래다. `POST /auth/register` 는 학번을, `PUT /students/me/profile` 의
> 신규 생성 경로는 `STU-...` 를 쓴다. 회원가입을 거치면 학번이 PK가 되므로 실사용 데이터는
> 대부분 학번이다.

#### `student_credits` — 이수 학점 직접 입력값

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `student_id` | VARCHAR(20) | PK, FK `students.id` |
| `major_required` | INT | NOT NULL, default 0 |
| `major_core` | INT | NOT NULL, default 0 |
| `major_elective` | INT | NOT NULL, default 0 |
| `general` | INT | NOT NULL, default 0 |
| `updated_at` | DATETIME | |

`GET /students/me/credits` 의 `total` 은 네 컬럼의 합으로 응답 시점에 계산된다(컬럼 아님).
**졸업요건 분석(`/graduation/analysis`)은 이 테이블을 쓰지 않고 `course_history` 로 계산한다.**

### 3.2 학사 조직

#### `colleges` / `departments` / `majors` — `app/models/department.py`

| 테이블 | 컬럼 |
|---|---|
| `colleges` | `id` INT PK AI · `name` VARCHAR(100) UNIQUE NOT NULL |
| `departments` | `id` INT PK AI · `college_id` INT FK `colleges.id` NOT NULL · `name` VARCHAR(100) NOT NULL |
| `majors` | `id` INT PK AI · `department_id` INT FK `departments.id` NOT NULL · `name` VARCHAR(100) NOT NULL |

`GET /departments` 만 이 테이블을 쓴다. `GET /departments/tree` 와 회원가입 단과대 역조회는
DB가 아니라 `seed/data/uni_data.json` 을 직접 읽는다 — **조직 정보의 소스가 이원화돼 있다.**

### 3.3 강의

#### `courses` — `app/models/course.py`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `course_id` | VARCHAR(30) | PK | `{학수번호}-{분반}` |
| `subject_code` | VARCHAR(20) | NOT NULL, INDEX | 학수번호. 분반 그룹핑 키 |
| `division` | SMALLINT | NOT NULL | 분반 |
| `name` | VARCHAR(100) | NOT NULL, INDEX | |
| `professor` | VARCHAR(50) | NOT NULL, INDEX | |
| `credits` | INT | NOT NULL | |
| `type` | `course_type_enum` | NOT NULL | 파이썬 속성명은 `course_type` |
| `target_grade` | SMALLINT | NULL | 추천 시 학생 학년 초과면 제외 |
| `offering_dept` | VARCHAR(100) | NULL | 개설 학과 |
| `belong_dept` | VARCHAR(100) | NULL | 소속 학과 — 추천 학과 필터의 주 기준 |
| `semester` | VARCHAR(10) | NULL | `"2026-1"` |
| `max_enrollment` | INT | default 60 | |
| `grade_limits` | JSON | NULL | `{"1": 30, "2": 10}` — 값이 0이면 그 학년은 추천 제외 |
| `balance_area` | VARCHAR(50) | NULL, INDEX | 균형교양 영역명 (예: `"사회와 문화"`) |
| `balance_area_num` | SMALLINT | NULL, INDEX | 1~6, 구과정은 `NULL` |

제약: `UNIQUE (subject_code, division)` — `uq_course_subject_division`

#### `course_schedules` — 강의 시간·강의실

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `id` | INT | PK, AI |
| `course_id` | VARCHAR(30) | FK `courses.course_id`, NOT NULL |
| `day` | `day_enum` | NOT NULL |
| `start_period` | INT | NOT NULL |
| `end_period` | INT | NOT NULL |
| `room_id` | VARCHAR(20) | FK `rooms.room_id`, NULL |
| `room_name` | VARCHAR(50) | NULL |

한 강의가 여러 행을 가질 수 있다(요일별·강의실별 분리).
`room_id` 가 `NULL` 인 행(이러닝 등)은 `GET /rooms/schedules` 집계에서 제외된다.
`room_name` 은 매칭 실패 시 원문 보존용이며, 응답에서 `room_id` 조인보다 우선 사용된다.

원본 문자열 `"종합606(화1,2,3)"` 은 `app/core/timetable_parser.py` 가 이 행들로 변환한다.

#### `prerequisites` — 선수과목

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `course_id` | VARCHAR(30) | PK, FK `courses.course_id` |
| `prerequisite_course_id` | VARCHAR(30) | PK, FK `courses.course_id` |

복합 PK. 자기 참조 다대다.

#### `course_history` — 학생 이수 이력

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `student_id` | VARCHAR(20) | PK, FK `students.id` |
| `course_id` | VARCHAR(30) | PK, FK `courses.course_id` |
| `status` | `course_status_enum` | NOT NULL |

**졸업요건 진척도와 추천 제외의 유일한 서버측 근거다.** 그런데 이 테이블에 행을 쓰는
API 엔드포인트가 없다 — 현재 이수 정보는 프론트 localStorage에만 쌓이고, 추천 요청 시
`completed_subject_codes` / `completed_course_names` 로 전달된다(6장 참고).

### 3.4 공간

#### `buildings` — `app/models/room.py`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `building_id` | VARCHAR(20) | PK | |
| `name` | VARCHAR(100) | NOT NULL | |
| `icon` | VARCHAR(10) | NULL | 이모지 |
| `total_rooms` | INT | default 0 | 저장값. 응답에서는 실제 강의실 수로 덮어쓰기도 함 |
| `x` / `y` | FLOAT | NULL | 캠퍼스 맵 좌표 |
| `elev` | INT | NULL | 고도 — 도보 시간 보정 |
| `terrain` | VARCHAR(30) | NULL | `flat`, `hill` 등 |
| `aliases` | JSON | NULL | `["미래", "미래B"]` — 강의실 문자열 파싱용 별칭 |

#### `rooms`

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `room_id` | VARCHAR(20) | PK |
| `building_id` | VARCHAR(20) | FK `buildings.building_id`, NOT NULL |
| `name` | VARCHAR(50) | NOT NULL |
| `capacity` | INT | default 30 |
| `tags` | JSON | NULL |

#### `walk_edges` — 건물 간 도보 간선

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `id` | INT | PK, AI |
| `from_building_id` | VARCHAR(20) | FK `buildings.building_id`, NOT NULL |
| `to_building_id` | VARCHAR(20) | FK `buildings.building_id`, NOT NULL |
| `distance_meters` | INT | NOT NULL |
| `profile` | VARCHAR(20) | NOT NULL, default `flat` |

시드가 **양방향 두 행**을 만든다. 최단경로(Dijkstra)는 서버가 아니라 프론트에서 계산한다.

> `WalkEdge` 는 `app/models/__init__.py` 의 `__all__` 에 없지만, 같은 모듈(`app.models.room`)이
> import되면서 메타데이터에 등록되므로 테이블은 정상 생성된다.

### 3.5 시간표 추천

#### `timetable_recommendations`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `recommendation_id` | VARCHAR(30) | PK | `REC-{YYYYMMDD}-{100~999}` |
| `student_id` | VARCHAR(20) | FK `students.id`, NOT NULL | |
| `params` | JSON | NULL | 요청 전문(`RecommendRequest.model_dump()`) |
| `status` | `recommendation_status_enum` | NOT NULL, default `completed` | 동기 처리라 사실상 항상 `completed` |
| `created_at` | DATETIME | | |

#### `recommendation_plans`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `plan_id` | VARCHAR(20) | PK | `{recommendation_id}-P01` |
| `recommendation_id` | VARCHAR(30) | FK, NOT NULL | |
| `tag` | VARCHAR(50) | NULL | `"화·금 공강"` |
| `free_days` | JSON | NULL | 한글 요일 배열 `["화요일","금요일"]` |
| `reason` | TEXT | NULL | 추천 사유 문장 |
| `total_credits` | INT | default 0 | |

> ⚠️ **길이 여유가 0이다.** 생성되는 `plan_id` 는 정확히 20자
> (`REC-`4 + 날짜8 + `-`1 + 난수3 + `-P01`4). 플랜 번호가 세 자리가 되거나 접두사 형식이
> 바뀌면 즉시 잘림/오류가 난다. 현재 `plan_count` 최대값이 3이라 문제되지 않을 뿐이다.

#### `plan_courses`

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `plan_id` | VARCHAR(20) | PK, FK `recommendation_plans.plan_id` |
| `course_id` | VARCHAR(30) | PK, FK `courses.course_id` |

#### `saved_timetables`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `timetable_id` | VARCHAR(30) | PK | `TT-{YYYYMMDD}-{100~999}` |
| `student_id` | VARCHAR(20) | FK `students.id`, NOT NULL | |
| `recommendation_id` | VARCHAR(30) | FK, NOT NULL | |
| `plan_id` | VARCHAR(20) | FK, NOT NULL | |
| `semester` | VARCHAR(10) | NOT NULL | 미지정 시 `"2026-1"` |
| `saved_at` | DATETIME | | |

중복 저장은 DB 제약이 아니라 서비스 코드에서 `(student_id, plan_id)` 조회로 막는다 → 409.

### 3.6 졸업요건

#### `graduation_requirements` — 학과별 요구 학점

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `id` | INT | PK, AI |
| `department` | VARCHAR(100) | NOT NULL |
| `major` | VARCHAR(100) | NULL |
| `category` | `grad_category_enum` | NOT NULL |
| `required_credits` | INT | NOT NULL |
| `total_required` | INT | NOT NULL |

한 학과가 카테고리 수만큼 행을 갖는다. `total_required`(졸업 총 학점)는 모든 행에 중복 저장된다.
조회 시 `"미디어SW"` / `"미디어SW전공"` 두 표기를 모두 시도한다(`_dept_variants`).

#### `required_courses` — 학과별 필수 과목

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `id` | INT | PK, AI |
| `department` | VARCHAR(100) | NOT NULL |
| `major` | VARCHAR(100) | NULL |
| `course_id` | VARCHAR(30) | FK `courses.course_id`, NOT NULL |
| `category` | `req_course_cat_enum` | NOT NULL |

### 3.7 강의평

#### `reviews` — `app/models/review.py`

| 컬럼 | 타입 | 제약 | 설명 |
|---|---|---|---|
| `id` | INT | PK, AI | |
| `course` | VARCHAR(150) | NOT NULL, INDEX | 과목명 문자열 (FK 아님) |
| `professor` | VARCHAR(100) | NOT NULL | 교수명 문자열 |
| `stars` | INT | NOT NULL | 1~5 (검증은 Pydantic만) |
| `content` | TEXT | NOT NULL | |
| `author` | VARCHAR(100) | NOT NULL, default `익명` | 작성 시점 `users.name` 스냅샷 |
| `user_id` | INT | NULL | **FK 제약 없음** |
| `created_at` | DATETIME | default `utcnow` | |

`courses` 와 FK로 연결되지 않고 (과목명, 교수명) 문자열로만 묶인다. 등록 시 서비스 코드가
`courses` 에 같은 조합이 존재하는지 검사하지만, 이후 강의 데이터가 갱신되면 고아 강의평이 생길 수 있다.

---

## 4. 인덱스 / 제약 요약

| 테이블 | 인덱스 · 제약 |
|---|---|
| `users` | `ix_users_email`(UNIQUE), `ix_users_username`(UNIQUE) |
| `students` | `user_id` UNIQUE |
| `courses` | `ix_course_subject_code`, `ix_courses_name`, `ix_courses_professor`, `ix_courses_balance_area`, `ix_courses_balance_area_num`, `uq_course_subject_division`(UNIQUE) |
| `colleges` | `name` UNIQUE |
| `reviews` | `course` INDEX |
| 복합 PK | `prerequisites`, `course_history`, `plan_courses` |

`course_schedules.course_id` / `.room_id`, `saved_timetables.*` 등 조회가 잦은 FK에는
별도 인덱스가 없다(MySQL은 FK 생성 시 인덱스를 자동 생성하므로 실질 문제는 적다).

---

## 5. 마이그레이션 이력

`alembic/versions/`. `alembic upgrade head` 로 적용.

| 리비전 | 파일 | 내용 |
|---|---|---|
| `0001_baseline` | `0001_baseline_suwon_schema.py` | 전체 베이스라인 17개 테이블 + ENUM 7종 |
| `0002_buildings_walk_edges` | `0002_buildings_walk_edges.py` | `buildings` 에 `x/y/elev/terrain/aliases` 추가, `walk_edges` 신규 |
| `0003_add_username_name` | `0003_add_username_name_to_users.py` | `users.username`·`name` 추가, `email` → nullable |
| `0004_balance_area` | `0004_add_balance_area_to_courses.py` | `courses.balance_area`·`balance_area_num` 추가 |
| `0005_index_balance_area` | `0005_index_balance_area.py` | 위 두 컬럼 인덱스 |

---

## 6. 스키마 관리 (2026-09-22 갱신)

스키마 변경 경로는 **Alembic 으로 단일화**됐다. `app/main.py` 의
`Base.metadata.create_all()` 은 제거됐고, 기동 시 누락 테이블이 있으면
마이그레이션을 실행하라는 메시지와 함께 기동을 중단한다.

### 마이그레이션 `0006_reviews_user_sync`

| 테이블 | 비고 |
|---|---|
| `reviews` | 그동안 `create_all` 로만 생성돼 이력에 없던 것을 정식 편입 |
| `completed_course_entries` | 필수과목 체크리스트 토큰 (신규) |
| `grade_history_semesters` | 학기별 수강 이력 (신규) |
| `grade_history_items` | 학기 내 과목 항목 (신규) |

기존 환경에는 `reviews` 가 이미 존재하므로, 각 테이블마다
`sa.inspect(bind).has_table()` 로 존재 여부를 확인한 뒤 생성하도록 작성했다.
**새 환경 설치**와 **기존 데이터가 있는 환경의 업데이트**를 모두 고려한 설계지만,
실제 MySQL / MariaDB 에서의 적용은 아직 검증하지 않았다 (리비전 체인만 확인).

### 이수 이력 3종 (`0006` 에서 생성)

#### `completed_course_entries`

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `id` | INT | PK, AI |
| `user_id` | INT | FK `users.id` ON DELETE CASCADE, NOT NULL, INDEX |
| `code` | VARCHAR(120) | NOT NULL — 학수번호 또는 `@n:{과목명}` |

`UNIQUE (user_id, code)`

#### `grade_history_semesters`

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `id` | INT | PK, AI |
| `user_id` | INT | FK `users.id` ON DELETE CASCADE, NOT NULL, INDEX |
| `semester_key` | VARCHAR(20) | NOT NULL — `"2025-1"` |
| `created_at` | DATETIME | |

`UNIQUE (user_id, semester_key)`

#### `grade_history_items`

| 컬럼 | 타입 | 제약 |
|---|---|---|
| `id` | INT | PK, AI |
| `semester_id` | INT | FK `grade_history_semesters.id` ON DELETE CASCADE, NOT NULL, INDEX |
| `code` | VARCHAR(30) | NULL |
| `name` | VARCHAR(150) | NOT NULL |
| `category` | VARCHAR(60) | NULL |
| `credits` | FLOAT | NOT NULL, default 3 |
| `grade` | VARCHAR(5) | NULL |
| `grade_point` | FLOAT | NULL |

### `course_history` 의 위치

이제 **파생 테이블**이다. 위 두 원본에서 재계산되며, 직접 쓰지 않는다.

- `status='done'` 행만 재계산 대상. `in_progress` 행은 보존된다
- 같은 과목의 분반이 여러 개면 가장 낮은 분반을 대표 `course_id` 로 쓴다
- 강의 DB에서 찾지 못한 입력은 집계에서 빠지며, 그 개수가
  `GET /graduation/analysis` 의 `coverage.excluded_unmatched` 로 노출된다

### 남은 표기 차이

| 항목 | 모델 | 마이그레이션 |
|---|---|---|
| `students.admission_type` | `Enum(...)` — 이름 없음 | `admission_type_enum` |
| `timetable_recommendations.status` | `Enum(...)` — 이름 없음 | `recommendation_status_enum` |

MySQL 은 인라인 ENUM 으로 처리해 실제 컬럼 정의는 같지만, autogenerate 시
불필요한 차이가 검출될 수 있다. 모델에 `name=` 을 명시하면 해소된다.
