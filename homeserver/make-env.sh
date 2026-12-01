#!/usr/bin/env bash
# 홈서버에서 한 번 실행해 .env.homeserver 를 만든다.
# 이미 있으면 그대로 둔다. 값은 화면에 출력하지 않는다.
#
# 먼저 공용 MySQL 에 DB 가 있어야 한다.
#   ~/Servers/_infra/bin/provision-db.sh suwon_timetable
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
f=.env.homeserver
if [ -f "$f" ]; then
  echo "$f 이(가) 이미 있어 그대로 둡니다."
  exit 0
fi
db_env=../_infra/secrets/db-suwon_timetable.env
if [ ! -f "$db_env" ]; then
  echo "DB 접속 정보 파일이 없습니다: $db_env" >&2
  echo "먼저 ~/Servers/_infra/bin/provision-db.sh suwon_timetable 을 실행하세요." >&2
  exit 1
fi
set -a; . "$db_env"; set +a
: "${DB_HOST:?}" "${DB_PORT:?}" "${DB_NAME:?}" "${DB_USER:?}" "${DB_PASSWORD:?}"
jwt_secret="$(openssl rand -hex 32)"
umask 077
{
  echo "# 홈서버 전용 설정. 저장소에 올리지 않는다."
  echo "# 공용 MySQL 접속 주소. 비밀번호는 16진수라 주소에 그대로 넣어도 된다."
  echo "DATABASE_URL=mysql+pymysql://${DB_USER}:${DB_PASSWORD}@${DB_HOST}:${DB_PORT}/${DB_NAME}?charset=utf8mb4"
  echo "# 로그인 토큰(JWT) 서명 키"
  echo "JWT_SECRET=${jwt_secret}"
} > "$f"
echo "$f 을(를) 만들었습니다. 항목: $(grep -oE '^[A-Z_0-9]+' "$f" | tr '\n' ' ')"
