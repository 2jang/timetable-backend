#!/bin/sh
# 컨테이너 안에서 실행된다(compose.homeserver.yml 의 command).
# 마이그레이션 → 강의 데이터가 비어 있으면 시드 → 서버 실행.
set -eu
cd /app

echo "[entrypoint] 마이그레이션: alembic upgrade head"
alembic upgrade head

courses="$(python -c "
from sqlalchemy import text
from app.database import engine
with engine.connect() as conn:
    print(conn.execute(text('SELECT COUNT(*) FROM courses')).scalar())
")"

if [ "$courses" = "0" ]; then
  echo "[entrypoint] 강의 데이터가 비어 있어 시드를 넣습니다."
  python -m seed.seed
  # install.sh 와 같다: 균형교양 영역은 실패해도 서버는 실행한다.
  python -m seed.seed_balance_areas suwon_electives.json \
    || echo "[entrypoint] 경고: 균형교양 영역 적재 실패. 추천이 영역 정보 없이 동작합니다."
else
  echo "[entrypoint] 강의 데이터 ${courses}건이 있어 시드를 건너뜁니다."
fi

# Cloudflare Tunnel 뒤에서 실행되므로 X-Forwarded-* 헤더를 믿는다.
# 포트는 호스트의 127.0.0.1 로만 열려 있어 바깥에서 직접 들어올 수 없다.
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips '*'
