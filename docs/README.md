# 문서

수원대 스마트 시간표 백엔드 문서 모음.

## 설계 · 명세

| 문서 | 내용 |
|---|---|
| [SERVER_ARCHITECTURE.md](SERVER_ARCHITECTURE.md) | 시스템 구성, 코드 레이어, 요청 처리 흐름, 추천 엔진 파이프라인, 데이터 파이프라인, 배포, 이슈 현황 |
| [API_SPEC.md](API_SPEC.md) | 엔드포인트 29종 명세, 인증·응답·에러 규약, 이수 이력 동기화 모델 |
| [DB_SCHEMA.md](DB_SCHEMA.md) | 테이블 23종 컬럼 정의, ENUM·매핑표, 인덱스, 마이그레이션 이력 |

## 운영

| 문서 | 내용 |
|---|---|
| [INSTALL MANUAL.md](INSTALL%20MANUAL.md) | 팀 배포 계정에서 `vibeserver-install.sh` 로 설치·기동·외부 공개 |
| [INTEGRATION.md](INTEGRATION.md) | 프론트엔드 목업 제거 및 API 연동 계획 (작성 당시 계획안 — 문서 상단 주의사항 참고) |

## 기타

| 문서 | 내용 |
|---|---|
| [PORTFOLIO.md](PORTFOLIO.md) | 프로젝트 개요와 담당 범위 정리 |

---

## 어디서부터 읽을까

- **처음 합류했다면** → [SERVER_ARCHITECTURE.md](SERVER_ARCHITECTURE.md) 1~3장
- **API를 붙인다면** → [API_SPEC.md](API_SPEC.md) 1~2장 (경로에 `/v1` 프리픽스 없음에 주의)
- **스키마를 바꾼다면** → [DB_SCHEMA.md](DB_SCHEMA.md) 5~6장. 변경은 Alembic 으로만 한다
- **서버를 띄운다면** → 루트 [README.md](../README.md), 팀 계정이면 [INSTALL MANUAL.md](INSTALL%20MANUAL.md)
