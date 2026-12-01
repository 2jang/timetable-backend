# API SPEC

`timetable-backend` REST API 명세. 코드 기준(`app/routers/*`, `app/services/*`)으로 작성됨.

- 관련 문서: [SERVER_ARCHITECTURE.md](SERVER_ARCHITECTURE.md) · [DB_SCHEMA.md](DB_SCHEMA.md)
- 대화형 문서: 서버 기동 후 `/docs` (Swagger) · `/redoc`

---

## 1. 공통 규약

### Base URL

| 환경 | URL |
|---|---|
| 로컬 | `http://localhost:8000` |
| 배포 | `https://timetable-backend.2jang.dev` (프론트 기본값) |
| 시연(터널) | `server-url.txt` 의 `https://*.trycloudflare.com` |

> **경로 프리픽스 없음.** `POST /auth/login` 처럼 루트에서 시작한다.
> INTEGRATION.md·README 의 `/v1/...` 표기는 과거 계획안이며 실제 구현과 다르다.

### 인증

```
Authorization: Bearer <access_token>
```

- 토큰은 `POST /auth/register` 또는 `POST /auth/login` 응답의 `data.access_token`
- HS256 서명, 기본 만료 24시간(`JWT_EXPIRE_MINUTES=1440`), payload `{"sub": "<user_id>", "exp": ...}`
- 인증 레벨 3종

| 레벨 | 의미 | 실패 응답 |
|---|---|---|
| ✗ | 토큰 불필요 | — |
| **user** | 유효 토큰 필요 | 401 `UNAUTHORIZED` |
| **student** | 토큰 + 학생 프로필 필요 | 401, 프로필 없으면 404 `NOT_FOUND` |

### 응답 포맷

성공

```json
{ "success": true, "data": {}, "message": "선택적" }
```

실패

```json
{ "success": false, "error": { "code": "NOT_FOUND", "message": "설명", "field": "선택적" } }
```

### 에러 코드

| HTTP | code | 발생 지점 |
|---|---|---|
| 400 | `VALIDATION_ERROR` | Pydantic 검증 실패 (첫 오류만, `field` 포함). **422가 아니라 400** |
| 400 | `COURSE_NOT_FOUND` | 강의평 등록 시 DB에 없는 강의명/교수명 |
| 401 | `UNAUTHORIZED` | 토큰 없음·만료·사용자 없음, 로그인 실패 |
| 404 | `NOT_FOUND` | 학생 프로필·추천 결과·플랜·저장 시간표·건물 없음 |
| 409 | `CONFLICT` | 아이디/학번 중복, 이미 저장된 시간표 |
| 500 | `INTERNAL_ERROR` | 그 외 |

### 공통 열거값

| 이름 | 값 |
|---|---|
| `day` | `mon` `tue` `wed` `thu` `fri` `sat` |
| `type` (교과구분) | `major_required`(전공필수) `major_elective`(전공선택) `major_basic`(전공교양) `core_general`(핵심교양) `balance_general`(균형교양) `free_general`(자유선택) |
| `status` (이수) | `done` `in_progress` `not_taken` |
| 교시 | 1~10 (1교시 09:30 … 8교시 16:30, 9교시 17:25, 10교시 18:15) |

---

## 2. 엔드포인트 요약

| # | 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|---|
| 1 | GET | `/health` | ✗ | 헬스체크 |
| 2 | POST | `/auth/register` | ✗ | 회원가입 (201) |
| 3 | POST | `/auth/login` | ✗ | 로그인 |
| 4 | GET | `/departments` | ✗ | 단과대·학부·전공 (DB) |
| 5 | GET | `/departments/tree` | ✗ | 3단계 학술 트리 (JSON 파일) |
| 6 | GET | `/students/me/profile` | user | 내 프로필 조회 |
| 7 | PUT | `/students/me/profile` | user | 내 프로필 생성/수정 |
| 8 | GET | `/students/me/credits` | student | 이수학점 조회 |
| 9 | PUT | `/students/me/credits` | student | 이수학점 저장 |
| 10 | POST | `/timetables/recommend` | student | 시간표 추천 생성 (201) |
| 11 | GET | `/timetables/recommend/{recommendation_id}` | student | 추천 결과 재조회 |
| 12 | POST | `/timetables/saved` | student | 플랜 저장 (201) |
| 13 | GET | `/timetables/saved` | student | 저장 목록 |
| 14 | DELETE | `/timetables/saved/{timetable_id}` | student | 저장 삭제 |
| 15 | GET | `/rooms/buildings` | ✗ | 건물 목록(좌표·별칭) |
| 16 | GET | `/rooms/schedules` | ✗ | 전체 강의실 주간 점유표 |
| 17 | GET | `/rooms/walk-edges` | ✗ | 건물 간 도보 간선 |
| 18 | GET | `/rooms/availability` | user | 건물별 빈 강의실 |
| 19 | GET | `/graduation/analysis` | student | 졸업요건 진척도 |
| 20 | GET | `/graduation/checklist` | student | 필수과목 체크리스트 |
| 21 | GET | `/graduation/recommendations` | student | 졸업 기반 수강 추천 |
| 22 | GET | `/graduation/prerequisites` | student | 선수과목 이수 현황 |
| 23 | GET | `/courses/search` | user | 강의 검색 |
| 24 | GET | `/reviews` | ✗ | 강의평 전체 |
| 25 | POST | `/reviews` | user | 강의평 등록 (201) |
| 26 | GET | `/students/me/completed-courses` | student | 필수과목 체크리스트 이수 토큰 |
| 27 | PUT | `/students/me/completed-courses` | student | 체크리스트 교체 + `course_history` 재계산 |
| 28 | GET | `/students/me/grade-history` | student | 학기별 수강 이력 |
| 29 | PUT | `/students/me/grade-history` | student | 학기별 이력 교체 + `course_history` 재계산 |

---

## 3. 엔드포인트 상세

### 3.1 시스템

#### `GET /health`

```json
{ "status": "ok" }
```

래핑되지 않는 유일한 응답이다.

---

### 3.2 인증 — `/auth`

#### `POST /auth/register` → 201

Request

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `username` | string | ✓ | 로그인 아이디 |
| `password` | string | ✓ | 평문 (서버에서 bcrypt) |
| `student_id` | string | ✓ | 학번. `students.id` PK가 된다 |
| `name` | string | ✓ | 이름 |
| `grade` | int | ✓ | 학년 |
| `department` | string | ✓ | 학과/전공명 |

서버 동작: `email` 을 `{student_id}@suwon.ac.kr` 로 자동 생성, `seed/data/uni_data.json` 에서
`department` 의 단과대를 역조회, `"...전공"` 접미사를 제거해 저장, `admission_type="normal"` 고정.

Response

```json
{ "success": true, "data": { "access_token": "eyJ...", "token_type": "bearer" } }
```

Errors — 409 `CONFLICT` (아이디 중복 / 학번 중복)

#### `POST /auth/login`

Request: `{ "username": "...", "password": "..." }`
`username` 으로 못 찾으면 `email` 로 한 번 더 조회한다(구 이메일 가입자 호환).

Response: register 와 동일. Errors — 401 `UNAUTHORIZED`

---

### 3.3 학과 — `/departments`

#### `GET /departments`

Query: `college`, `department` (둘 다 선택, 정확히 일치)

```json
{ "success": true,
  "data": [ { "college": "지능형SW융합대학",
              "departments": [ { "name": "컴퓨터학부", "majors": ["컴퓨터SW전공","미디어SW전공"] } ] } ] }
```

#### `GET /departments/tree`

DB가 아닌 `seed/data/uni_data.json` 을 매 요청 읽어 반환한다.

```json
{ "success": true,
  "data": { "colleges": [
      { "name": "지능형SW융합대학",
        "departments": [ { "name": "컴퓨터학부", "majors": ["컴퓨터SW전공"] } ],
        "majors": [] },
      { "name": "인문사회융합대학", "departments": [], "majors": ["법학전공"] } ] } }
```

학부 계층이 없는 단과대는 `departments: []` 이고 전공이 `majors` 에 직접 온다.

---

### 3.4 학생 — `/students/me`

#### `GET /students/me/profile` (user)

```json
{ "success": true,
  "data": { "student_id": "22017079", "name": "홍길동", "college": "지능형SW융합대학",
            "department": "컴퓨터SW", "major": null, "grade": 3,
            "admission_type": "normal", "transfer_grade": null, "transfer_credits": null,
            "created_at": "...", "updated_at": "..." } }
```

Errors — 404 `NOT_FOUND` (프로필 미등록)

#### `PUT /students/me/profile` (user)

Request

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `dept_code` | `ai`·`cs`·`biz`·`ee`·`chem`·`etc` | — | 지정 시 `college`/`department` 자동 결정 |
| `college` | string | △ | `dept_code` 없으면 필수 |
| `department` | string | △ | `dept_code` 없으면 필수 |
| `major` | string | — | |
| `grade` | int 1~4 | ✓ | |
| `admission_type` | `normal`·`transfer` | ✓ | |
| `transfer_grade` | int | — | |
| `transfer_credits` | int 0~100 | — | |

`college`/`department`/`dept_code` 가 모두 없으면 400 `VALIDATION_ERROR`.
신규 생성 시 학생 ID는 `STU-{연도}{user_id:04d}` 로 만들어진다(회원가입 경로는 학번을 그대로 쓴다 — 불일치).

Response: 프로필 필드(`name` 제외) + `updated_at`

#### `GET /students/me/credits` (student)

```json
{ "success": true,
  "data": { "major_required": 27, "major_core": 0, "major_elective": 18,
            "general": 21, "total": 66, "updated_at": "..." } }
```

레코드가 없으면 전부 `0` 이고 `updated_at` 은 응답에 없다.

#### `PUT /students/me/credits` (student)

Request: `major_required`, `major_core`, `major_elective`, `general` — 모두 int 0~50 필수.
Response: GET과 동일.

---

### 3.5 시간표 — `/timetables`

#### `POST /timetables/recommend` (student) → 201

Request

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `start_hour` | int 8~12 | ✓ | | 이 시각 이전 시작 강의 제외 |
| `time_preference` | `morning`·`afternoon`·`any` | ✓ | | morning=5교시 이내, afternoon=3교시 이후 |
| `target_credits` | `12`·`15`·`18`·`21` | ✓ | | 목표 학점 |
| `plan_period` | `single`·`year` | ✓ | | **현재 엔진 미사용** |
| `free_days` | `day[]` | — | `null` | 공강 요일 |
| `interests` | string[] | — | `null` | **현재 엔진 미사용** |
| `plan_count` | `1`·`3` | — | `1` | 생성할 플랜 수 |
| `gap_preference` | `any`·`compact`·`spread` | — | `any` | 연강/공강 선호 |
| `completed_subject_codes` | string[] | — | `null` | 프론트 체크리스트 이수 학수번호 |
| `completed_course_names` | string[] | — | `null` | 학수번호 없는 이수 과목명 |
| `unmet_balance_areas` | int[] (1~6) | — | `null` | 미이수 균형교양 영역 — 우선 추천 |

Response

```json
{ "success": true,
  "data": {
    "recommendation_id": "REC-20260916-417",
    "status": "completed",
    "created_at": "2026-09-16T04:12:00",
    "plans": [
      { "plan_id": "REC-20260916-417-P01",
        "tag": "화·금 공강",
        "free_days": ["화요일", "금요일"],
        "reason": "화·금 공강, 연강 위주, 필수 3과목 + 선택 3과목 구성",
        "total_credits": 18,
        "credit_breakdown": { "major_required": 9, "major_elective": 6,
                              "general_required": 3, "general_elective": 0 },
        "course_count": 6,
        "courses": [
          { "course_id": "10611-01", "subject_code": "10611", "division": 1,
            "name": "ICT개론", "professor": "김선찬", "credits": 3,
            "type": "major_required", "type_label": "전공필수",
            "schedule": [ { "day": "mon", "start_period": 1, "end_period": 2,
                            "start_time": "09:30", "end_time": "10:20",
                            "room": "미래관 103" } ],
            "room": "미래관 103",
            "balance_area": null, "balance_area_num": null } ] } ] } }
```

- `free_days` 는 **한글 요일 전체 이름**(`"화요일"`)으로 내려온다. 요청의 `free_days`(`"tue"`)와 형식이 다르다.
- 조건이 과도하게 제한적이면 `plans` 가 비거나 과목 수가 0일 수 있다(프론트는 조건을 완화해 1회 재시도한다).

#### `GET /timetables/recommend/{recommendation_id}` (student)

본인 소유 추천만 조회 가능. 응답은 `POST` 와 동일 구조(플랜은 DB 재구성본).
Errors — 404 `NOT_FOUND`

#### `POST /timetables/saved` (student) → 201

Request

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `recommendation_id` | string | ✓ | |
| `plan_id` | string | ✓ | |
| `semester` | string | — | 기본 `"2026-1"` |

Response

```json
{ "success": true,
  "data": { "timetable_id": "TT-20260916-882", "semester": "2026-1",
            "plan_id": "REC-20260916-417-P01", "tag": "화·금 공강",
            "total_credits": 18, "course_count": 6, "saved_at": "..." },
  "message": "시간표가 저장되었습니다." }
```

Errors — 404 (추천/플랜 없음), 409 `CONFLICT` (같은 플랜 중복 저장)

#### `GET /timetables/saved` (student)

Query: `semester` (선택). 최신 저장순 정렬.

```json
{ "success": true,
  "data": [ { "timetable_id": "TT-20260916-882", "semester": "2026-1",
              "tag": "화·금 공강", "total_credits": 18,
              "course_count": 6, "saved_at": "..." } ] }
```

#### `DELETE /timetables/saved/{timetable_id}` (student)

```json
{ "success": true, "data": { "timetable_id": "TT-20260916-882" },
  "message": "시간표가 삭제되었습니다." }
```

Errors — 404 `NOT_FOUND`

---

### 3.6 강의실 — `/rooms`

#### `GET /rooms/buildings`

```json
{ "success": true,
  "data": [ { "building_id": "B01", "name": "미래관", "icon": "🏛", "total_rooms": 24,
              "x": 412.0, "y": 268.0, "elev": 12, "terrain": "hill",
              "aliases": ["미래", "미래B"] } ] }
```

프론트는 이 응답으로 `CAMPUS_BUILDINGS` 와 건물 별칭 맵을 런타임에 교체한다.

#### `GET /rooms/schedules`

전체 건물×강의실의 월~금 주간 점유표. `weekly[day]` 는 길이 10 배열로 **0=빈 강의실, 1=수업 중**.

```json
{ "success": true,
  "data": [ { "building_id": "B01", "building_name": "미래관", "icon": "🏛", "total_rooms": 24,
              "rooms": [ { "room_id": "B01-103", "name": "103", "capacity": 40, "tags": ["실습"],
                           "weekly": { "mon": [1,1,0,0,0,0,0,0,0,0],
                                       "tue": [0,0,0,0,0,0,0,0,0,0],
                                       "wed": [], "thu": [], "fri": [] } } ] } ] }
```

#### `GET /rooms/walk-edges`

```json
{ "success": true,
  "data": [ { "from_building_id": "B01", "to_building_id": "B02",
              "distance_meters": 180, "profile": "flat" } ] }
```

양방향이 각각 행으로 존재한다. 최단경로 계산은 프론트(Dijkstra)에서 수행.

#### `GET /rooms/availability` (user)

Query

| 파라미터 | 타입 | 기본 |
|---|---|---|
| `building_id` | string | 미지정 시 첫 번째 건물 |
| `period` | int 1~10 | 현재 교시, 수업시간 밖이면 1 |
| `day` | `day` | 오늘 요일, 주말이면 `mon` |

```json
{ "success": true,
  "data": { "building_id": "B01", "building_name": "미래관",
            "queried_period": 3, "queried_day": "mon",
            "summary": { "total": 24, "available": 15, "busy": 9 },
            "rooms": [ { "room_id": "B01-103", "name": "103", "capacity": 40, "tags": [],
                         "is_available": false,
                         "current_course": "ICT개론 (김선찬 교수)",
                         "schedule": [ { "period": 1, "status": "free" },
                                       { "period": 2, "status": "occupied" } ] } ] } }
```

`schedule` 은 항상 1~10교시 10개 원소. Errors — 404 `NOT_FOUND` (건물 없음)

> 같은 도메인인데 `/rooms/schedules` 는 인증이 없고 이 엔드포인트만 user 인증을 요구한다.

---

### 3.7 졸업요건 — `/graduation`

#### `GET /graduation/analysis` (student)

```json
{ "success": true,
  "data": { "student_summary": { "college": "지능형SW융합대학", "department": "컴퓨터SW",
                                 "major": null, "grade": 3, "semester": "5학기" },
            "overall": { "done_credits": 66, "total_required": 130,
                         "remaining": 64, "percentage": 50 },
            "categories": [ { "name": "전공필수", "done": 27, "total": 45,
                              "remaining": 18, "percentage": 60, "color": "#3B82F6" } ] } }
```

- 집계 기준은 `course_history.status == "done"` 이다. `student_credits` 값은 쓰지 않는다.
- 학과 요건 행이 없으면 `total_required` 는 130, `categories` 는 빈 배열.
- `semester` 는 `(학년-1)*2+1` 로 계산한 표시용 값.

#### `GET /graduation/checklist` (student)

Query: `category` — `major_required` 또는 `general_required` (선택)

```json
{ "success": true,
  "data": [ { "category": "전공필수", "color": "#3B82F6",
              "items": [ { "course_id": "10611-01", "name": "ICT개론",
                           "credits": 3, "status": "done" } ] } ] }
```

#### `GET /graduation/recommendations` (student)

체크리스트 미이수 과목 + 전공선택 학점 미달 시 후보 최대 3건.

```json
{ "success": true,
  "data": [ { "course_id": "04663-01", "name": "운영체제론", "professor": "김선찬",
              "credits": 3, "type": "major_required", "type_label": "전공필수",
              "color": "#3B82F6", "reason": "졸업필수 미이수",
              "schedule_text": "화 11:30~13:20" } ] }
```

`reason` 은 `"졸업필수 미이수"` 또는 `"전공선택 N학점 미달"`.

#### `GET /graduation/prerequisites` (student)

Query: `scope` — `major`(기본) 또는 `department`

```json
{ "success": true,
  "data": { "scope": "컴퓨터SW",
            "courses": [ { "course_id": "04663-01", "name": "운영체제론", "credits": 3,
                           "status": "not_taken", "can_take": false,
                           "prerequisites": [ { "course_id": "01760-01",
                                                "name": "데이터구조",
                                                "is_completed": false } ] } ] } }
```

이미 이수한 과목(`status == "done"`)은 선수과목 미이수와 무관하게 `can_take: true`.

---

### 3.8 강의 검색 — `/courses`

#### `GET /courses/search` (user)

Query

| 파라미터 | 타입 | 기본 | 설명 |
|---|---|---|---|
| `keyword` | string | — | 과목명 **또는** 교수명 부분일치 |
| `type` | 교과구분 | — | 정확히 일치 |
| `day` | `day` | — | 해당 요일 수업이 있는 과목 |
| `department` | string | — | `offering_dept` 또는 `belong_dept` 정확히 일치 |
| `target_grade` | int 1~4 | — | |
| `subject_code` | string | — | 학수번호 정확히 일치 |
| `page` | int ≥1 | 1 | |
| `size` | int 1~50 | 20 | |

```json
{ "success": true,
  "data": { "total": 137, "page": 1, "size": 20,
            "items": [ { "course_id": "10611-01", "subject_code": "10611", "division": 1,
                         "name": "ICT개론", "professor": "김선찬", "credits": 3,
                         "type": "major_required", "type_label": "전공필수",
                         "target_grade": 1, "offering_dept": "컴퓨터학부",
                         "belong_dept": "컴퓨터SW",
                         "schedule": [ { "day": "mon", "start_period": 1, "end_period": 2,
                                         "start_time": "09:30", "end_time": "10:20",
                                         "room": "미래관 103" } ],
                         "grade_limits": { "1": 30, "2": 10 },
                         "max_enrollment": 60,
                         "balance_area": null, "balance_area_num": null } ] } }
```

---

### 3.9 강의평 — `/reviews`

#### `GET /reviews`

인증 없음. 전체 강의평을 최신순으로 반환하며 **페이지네이션이 없다**.

```json
{ "success": true,
  "data": [ { "id": 12, "course": "머신러닝1", "professor": "김선찬", "stars": 5,
              "content": "과제는 빡세지만 정말 많이 배워가요.",
              "author": "홍길동", "created_at": "2026-09-16T04:12:00" } ] }
```

서버 최초 기동 시 테이블이 비어 있으면 기본 강의평 7건이 시드된다.

#### `POST /reviews` (user) → 201

Request

| 필드 | 타입 | 제약 |
|---|---|---|
| `course` | string | 1~150자 |
| `professor` | string | 1~100자 |
| `stars` | int | 1~5 |
| `content` | string | 5~1000자 |

`courses` 테이블에 **(과목명, 교수명) 조합이 실제로 존재해야** 등록된다.
`author` 는 토큰의 사용자 이름(없으면 `"익명"`)으로 서버가 채운다.

Errors — 400 `COURSE_NOT_FOUND`

```json
{ "success": false,
  "error": { "code": "COURSE_NOT_FOUND",
             "message": "'머신러닝1' 강의는 있지만 '홍길동' 교수님 데이터가 없습니다. (해당 강의 교수: 김선찬)" } }
```

과목명 자체가 없으면 `"DB에 등록되지 않은 강의입니다. ..."` 메시지가 온다.

수정·삭제 API는 없다.

---

## 4. 이수 이력 동기화 (2026-09-22 추가)

`course_history` 에 쓰기 경로가 없어 서버 졸업요건 분석이 항상 0학점 기준으로
계산되던 문제를 해결하면서 추가된 엔드포인트다. 프론트가 호출하던
`/v1/user/completed-courses` 는 존재하지 않는 경로였고, 아래로 대체됐다.

### 동기화 모델

클라이언트의 두 저장소를 **원본**으로 두고, `course_history` 는 두 원본에서
매번 다시 계산하는 **파생 상태**로 둔다. 입력 경로가 둘이어도 서버 집계는
한 곳으로 수렴한다.

```
필수과목 체크리스트  → completed_course_entries ┐
학기별 수강 이력     → grade_history_*          ┘ → course_history(done) → 졸업요건 분석
```

토큰 형식은 프론트 저장 형식을 그대로 받는다 — 학수번호(`"10611"`) 또는
학수번호가 없는 과목을 위한 `"@n:과목명"`.

### 충돌 정책

로그인 상태에서는 **서버가 기준**이다.

| 상황 | 동작 |
|---|---|
| 서버에 값이 있음 | 로컬을 서버 값으로 덮어쓴다 |
| 서버가 비었고 로컬에만 있음 | 로컬을 1회 올린다 (최초 이관) |
| 로컬 수정 | 즉시 PUT (write-through). 실패 시 로컬에 남고 다음 로드에서 재시도 |

### 엔드포인트

| 메서드 | 경로 | 인증 |
|---|---|---|
| GET | `/students/me/completed-courses` | student |
| PUT | `/students/me/completed-courses` | student |
| GET | `/students/me/grade-history` | student |
| PUT | `/students/me/grade-history` | student |

`PUT /students/me/completed-courses`

```json
{ "codes": ["10611", "@n:캡스톤디자인"] }
```

```json
{ "success": true,
  "data": {
    "codes": ["10611", "@n:캡스톤디자인"],
    "stats": { "resolved": 1, "unresolved": 1,
               "unresolved_tokens": ["@n:캡스톤디자인"],
               "added": 1, "removed": 0, "synced_at": "..." } },
  "message": "이수 과목이 저장되었습니다." }
```

`stats.unresolved` 는 **강의 DB에서 찾지 못해 학점 집계에서 빠진 입력 수**다.
조용히 무시하지 않고 개수를 돌려주는 이유는, 사용자가 입력한 과목이 반영되지
않았다는 사실을 UI가 알릴 수 있어야 하기 때문이다.

`GET /graduation/analysis` 응답에도 같은 정보가 `coverage` 로 실린다.

```json
"coverage": {
  "requirements_found": true,
  "total_required_is_default": false,
  "excluded_unmatched": 2
}
```

`requirements_found` 가 false 면 `total_required` 는 학과 요건 데이터가 없어
쓰는 기본값(130)이다.
