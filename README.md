# 수원대 스마트 시간표 - Backend

[![status](https://img.shields.io/endpoint?url=https%3A%2F%2Fstatus.2jang.dev%2Fapi%2Fbadge%3Fid%3Dtimetable-api%26label%3Dstatus%26up%3DOnline%26down%3DOffline%26colorUp%3D10b981%26colorDown%3Ddf484a&style=for-the-badge&logo=cloudflare&logoColor=white&labelColor=065f46)](https://status.2jang.dev)

수원대학교 스마트 시간표 서비스의 백엔드 API 서버입니다.  
FastAPI + MySQL 기반으로 동작합니다.

📖 **문서** — [docs/](docs/) · [서버 구조](docs/SERVER_ARCHITECTURE.md) · [API 명세](docs/API_SPEC.md) · [DB 스키마](docs/DB_SCHEMA.md)

---

## 기술 스택

| 항목 | 내용 |
|------|------|
| Language | Python 3.11+ |
| Framework | FastAPI |
| ORM | SQLAlchemy 2.0 |
| DB (로컬) | MySQL 8.0 (Docker) |
| DB (운영) | MySQL 8.0 |
| 인증 | JWT (python-jose) |
| 마이그레이션 | Alembic |

---

## 빠른 시작

### Windows
```
install.bat 실행
```

### Mac / Linux
```bash
bash install.sh
```

설치가 완료되면 서버를 실행합니다.

```bash
# Windows
venv\Scripts\activate
python app.py

# Mac / Linux
source venv/bin/activate
python app.py
```

서버가 시작되면 아래 주소로 접속합니다.

- API 서버: http://localhost:8000
- API 문서: http://localhost:8000/docs

---

## Docker로 실행 (MySQL 포함)

```bash
docker compose up --build
```

---

## 데이터 초기화 구조

`install.sh` / `install.bat` 가 아래 순서로 DB를 초기화합니다.

| 단계 | 명령 | 내용 |
|---|---|---|
| 1 | `alembic upgrade head` | 스키마 생성·마이그레이션 (스키마 변경의 유일한 경로) |
| 2 | `python3 -m seed.seed --reset` | `seed/data/*.json` 을 DB에 적재 |
| 3 | `python3 -m seed.seed_balance_areas suwon_electives.json` | 균형교양 영역(1~6) 매핑 |

`--reset` 은 FK 안전 순서로 기존 데이터를 비우고 다시 넣습니다. 생략하면 upsert 로 동작합니다.

### 적재되는 데이터

| 파일 | 내용 |
|---|---|
| `course_pool.json` | 강좌 851건 / 분반 1,617개 / 주간 세션 1,796개 |
| `dept_grad_data.json` | 학과 18개의 졸업요건 + 필수과목 체크리스트 |
| `campus_buildings.json` | 건물 26개 (좌표·표고·지형·별칭) |
| `walk_edges.json` | 건물 간 도보 간선 40개 (양방향 자동 생성) |
| `uni_data.json` | 단과대 → 학부 → 전공 트리. 시드 외에 런타임에서도 직접 읽음 |
| `room_aliases.json` | 강의실 접두사 → 건물 매핑 |

> 스키마는 반드시 Alembic 으로만 변경합니다. 서버는 기동 시 누락 테이블이 있으면
> `alembic upgrade head` 안내와 함께 중단합니다.

자세한 파이프라인은 [docs/SERVER_ARCHITECTURE.md](docs/SERVER_ARCHITECTURE.md) 6장 참고.
## 프로젝트 구조

```
timetable-backend/
├── app/
│   ├── main.py              # FastAPI 앱 진입점
│   ├── config.py            # 환경 설정
│   ├── database.py          # DB 연결
│   ├── models/              # SQLAlchemy 모델
│   ├── schemas/             # Pydantic 스키마
│   ├── routers/             # API 라우터
│   ├── services/            # 비즈니스 로직
│   └── core/                # 인증, 예외처리, 교시 유틸
├── alembic/                 # DB 마이그레이션
├── seed/
│   ├── seed.py                  # JSON → DB 시더 (--reset 지원)
│   ├── seed_balance_areas.py    # 균형교양 영역 매핑
│   ├── _extract_html_mock.py    # HTML → JSON 추출 (1회용, 현재 미사용)
│   └── data/                    # 시드 JSON (course_pool, campus_buildings 등)
├── tests/                   # pytest 통합 테스트
├── docs/                    # 설계·명세·운영 문서
├── app.py                   # 로컬 실행 진입점
├── test_api.py              # 수동 API 점검 스크립트 (requests 기반)
├── install.bat              # Windows 설치 스크립트
├── install.sh               # Mac/Linux 설치 스크립트
├── docker-compose.yml
└── requirements.txt
```

---

## 주요 API

| Method | Endpoint | 설명 | 인증 |
|--------|----------|------|------|
| POST | `/v1/auth/register` | 회원가입 | ✗ |
| POST | `/v1/auth/login` | 로그인 | ✗ |
| GET | `/v1/departments` | 학과 목록 조회 | ✗ |
| PUT | `/v1/students/me/profile` | 학생 프로필 등록/수정 | ✓ |
| GET | `/v1/students/me/profile` | 학생 프로필 조회 | ✓ |
| PUT | `/v1/students/me/credits` | 이수 학점 등록/수정 | ✓ |
| GET | `/v1/students/me/credits` | 이수 학점 조회 | ✓ |
| POST | `/v1/timetables/recommend` | 시간표 추천 요청 | ✓ |
| GET | `/v1/timetables/recommend/{id}` | 추천 결과 조회 | ✓ |
| POST | `/v1/timetables/saved` | 시간표 저장 | ✓ |
| GET | `/v1/timetables/saved` | 저장된 시간표 목록 | ✓ |
| GET | `/v1/courses/search` | 강의 검색 | ✓ |
| GET | `/v1/rooms/buildings` | 건물 목록 조회 (좌표·aliases 포함) | ✗ |
| GET | `/v1/rooms/walk-edges` | 건물 간 도보 그래프 | ✗ |
| GET | `/v1/rooms/availability` | 빈 강의실 조회 | ✓ |
| GET | `/v1/graduation/analysis` | 졸업요건 분석 | ✓ |
| GET | `/v1/graduation/checklist` | 필수과목 체크리스트 | ✓ |
| GET | `/v1/graduation/recommendations` | 수강 추천 과목 | ✓ |
| GET | `/v1/graduation/prerequisites` | 선이수 과목 조회 | ✓ |

> 전체 API 명세는 서버 실행 후 `/docs` 에서 확인하세요.

---

## API 테스트

서버가 실행 중인 상태에서 아래 명령으로 전체 엔드포인트를 한 번에 검증할 수 있습니다.

```bash
python test_api.py --url http://<서버주소>:8000
```

테스트 항목:

| 그룹 | 항목 |
|------|------|
| Health | `GET /health` |
| Auth | 회원가입, 중복(409), 로그인, 틀린 비밀번호(401) |
| Departments | 전체 조회, college/department 필터 |
| Students | 프로필 생성·조회, 이수학점 수정·조회, 유효성 오류(422) |
| Courses | 검색, keyword/day/grade 필터, 페이지네이션, 범위 초과(422) |
| Rooms | 건물 목록, 빈 강의실 조회(기본값·period·building_id) |
| Graduation | analysis, checklist, recommendations, prerequisites |
| Timetables | 추천 요청·조회, 없는 ID(404), 시간표 저장·목록 |

---

## 환경 변수 (.env)

운영 환경에서는 프로젝트 루트에 `.env` 파일을 생성합니다.

```env
DATABASE_URL=mysql+pymysql://user:password@host:3306/suwon_timetable
JWT_SECRET=your-secret-key
```
