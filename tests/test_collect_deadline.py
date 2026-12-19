"""수집기 시간 예산: 늦어지면 일반·외신을 줄이고, 통신·단독 발송용 결과(fresh.json)는 먼저 써 둔다 —
6분 제한에 걸려도 발송이 사진 페이지·다시 올라온 [단독]을 거르지 않은 직접 검색으로 넘어가지 않게 (2026.12.19 이투데이 사진 페이지) (가짜 응답)"""
import pathlib as _pl
REPO = str(_pl.Path(__file__).resolve().parents[1])
import os, sys, json, tempfile
from datetime import datetime, timedelta
sys.path.insert(0, REPO)
os.environ.pop("DART_API_KEY", None)
import collect_data as cd, news_digest as nd
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
now = datetime.now(cd.KST)
calls = []
def fake_collect(mode, sector, cutoff, google=None):
    calls.append((mode, sector))
    if sector != "차·배터리":
        return []
    return [{"title": f"[단독] 현대차 {mode} 기사", "url": f"https://www.etoday.co.kr/news/view/{mode}", "publisher": "이투데이", "dt": now - timedelta(hours=1), "tags": ["현대차"]},
            {"title": "[단독] 현대차 옛 사진", "url": "https://www.etoday.co.kr/news/section/newsview_photo.php?idxno=1&seq=1", "publisher": "이투데이", "dt": now - timedelta(hours=1), "tags": ["현대차"]}]
cd.nd.collect = fake_collect
cd.global_due = lambda now: True
# 1) 늦어진 회차: 일반·외신은 건너뛰고 통신·단독은 그대로
out = tempfile.mkdtemp(); dump = os.path.join(out, "fresh.json")
cd.elapsed = lambda: 999
g_calls = []
cd.collect_global = lambda *a, **k: (g_calls.append(1), (0, 0))[1]
sys.argv = ["collect_data.py", "--out", out, "--modes", "통신,단독,일반,외신", "--dump", dump]
cd.main()
d = json.load(open(dump, encoding="utf-8"))
check(not any(m == "일반" for m, _ in calls) and not g_calls, f"늦어지면 일반·외신은 이번 회차 건너뜀 {set(m for m, _ in calls)}")
check([i["title"] for i in d.get("단독|차·배터리", [])] == ["[단독] 현대차 단독 기사"], f"발송용 단독은 사진 페이지를 뺀 결과 {d.get('단독|차·배터리')}")
# 2) 외신 도중 멈춰도(6분 제한) 통신·단독 발송용 결과는 이미 써 둠
out2 = tempfile.mkdtemp(); dump2 = os.path.join(out2, "fresh.json"); calls.clear()
cd.elapsed = lambda: 10
def stuck(*a, **k):
    raise KeyboardInterrupt("시간 제한")
cd.collect_global = stuck
sys.argv = ["collect_data.py", "--out", out2, "--modes", "통신,단독,일반,외신", "--dump", dump2]
try:
    cd.main()
except KeyboardInterrupt:
    pass
d2 = json.load(open(dump2, encoding="utf-8")) if os.path.exists(dump2) else {}
check(any(m == "일반" for m, _ in calls) and "단독|차·배터리" in d2 and "통신|차·배터리" in d2, "외신에서 멈춰도 통신·단독 발송용 결과는 먼저 써 둠")
check(cd.GENERAL_UNTIL_SEC < cd.GLOBAL_UNTIL_SEC < cd.GLOBAL_STOP_SEC < 330, "시간 예산이 6분 제한 안")
print("실패", fails); sys.exit(1 if fails else 0)
