#!/usr/bin/env bash
# 데모 계정을 처음 상태로 되돌린다. 홈서버에서 매일 한 번 자동으로 실행된다(~/Servers/_infra/bin/reset-demo.sh).
#
# 데모 계정은 포트폴리오 데모의 로그인 화면에 미리 들어 있는 공개 계정이다(2jang/timetable-frontend).
# 방문자가 저장한 시간표, 강의평, 바꾼 프로필이 쌓이므로 하루에 한 번 지우고 같은 아이디로 다시 가입시킨다.
#   1. 서버가 응답하는지 먼저 본다(다시 가입시킬 수 없으면 지우지 않는다).
#   2. 데모 계정이 남긴 기록(강의평, 저장·추천 시간표, 이수 기록, 학점, 동기화한 이수 과목과 학기별 수강 이력)과 계정을 지운다.
#      다른 계정은 건드리지 않는다.
#   3. 서버 API 로 다시 가입시킨다(비밀번호 해시와 프로필은 앱이 만든다).
#
# 계정 정보: ../_infra/secrets/demo-timetable.txt (DEMO_USERNAME, DEMO_PASSWORD, DEMO_STUDENT_ID, DEMO_NAME, DEMO_GRADE, DEMO_DEPARTMENT)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
db=../_infra/secrets/db-suwon_timetable.env
demo=../_infra/secrets/demo-timetable.txt
api=http://127.0.0.1:8121
for f in "$db" "$demo"; do
  [ -f "$f" ] || { echo "$f 이(가) 없어 되돌리지 않습니다." >&2; exit 1; }
done
set -a; . "$db"; . "$demo"; set +a
[[ "$DEMO_USERNAME" =~ ^[A-Za-z0-9_]{4,30}$ ]] || { echo "DEMO_USERNAME 형식이 올바르지 않습니다." >&2; exit 1; }

curl -fsS -m 10 -o /dev/null "$api/health" || { echo "시간표 서버가 응답하지 않아 되돌리지 않습니다." >&2; exit 1; }

docker exec -i -e MYSQL_PWD="$DB_PASSWORD" servers-mysql \
  mysql --default-character-set=utf8mb4 -u"$DB_USER" "$DB_NAME" <<SQL
SET @uid := (SELECT id FROM users WHERE username = '$DEMO_USERNAME');
SET @sid := (SELECT id FROM students WHERE user_id = @uid);
DELETE FROM reviews WHERE user_id = @uid;
DELETE FROM saved_timetables WHERE student_id = @sid;
DELETE pc FROM plan_courses pc
  JOIN recommendation_plans rp ON rp.plan_id = pc.plan_id
  JOIN timetable_recommendations tr ON tr.recommendation_id = rp.recommendation_id
  WHERE tr.student_id = @sid;
DELETE rp FROM recommendation_plans rp
  JOIN timetable_recommendations tr ON tr.recommendation_id = rp.recommendation_id
  WHERE tr.student_id = @sid;
DELETE FROM timetable_recommendations WHERE student_id = @sid;
DELETE FROM course_history WHERE student_id = @sid;
DELETE FROM student_credits WHERE student_id = @sid;
-- 이수 이력 동기화 테이블(마이그레이션 0006). 계정을 지우면 함께 지워지게 돼 있지만 직접 지워 둔다.
DELETE ghi FROM grade_history_items ghi
  JOIN grade_history_semesters ghs ON ghs.id = ghi.semester_id
  WHERE ghs.user_id = @uid;
DELETE FROM grade_history_semesters WHERE user_id = @uid;
DELETE FROM completed_course_entries WHERE user_id = @uid;
DELETE FROM students WHERE id = @sid;
DELETE FROM users WHERE id = @uid;
SQL

body=$(python3 -c 'import json,os; print(json.dumps({"username": os.environ["DEMO_USERNAME"], "password": os.environ["DEMO_PASSWORD"], "student_id": os.environ["DEMO_STUDENT_ID"], "name": os.environ["DEMO_NAME"], "grade": int(os.environ["DEMO_GRADE"]), "department": os.environ["DEMO_DEPARTMENT"]}))')
code=$(curl -s -m 20 -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d "$body" "$api/auth/register")
[ "$code" = 201 ] || { echo "데모 계정을 다시 만들지 못했습니다(HTTP $code)." >&2; exit 1; }
echo "시간표 데모 계정($DEMO_USERNAME)을 되돌렸습니다."
