"""15분마다 통신 기사 가볍게 모으기(연합뉴스 RSS, 2026.12.07): RSS 기사 중 섹터 검색어가 제목에 든 것만·스포츠/사진 페이지 거름,
수집기가 통신 갱신 시각(wire_updated)을 따로 적고, 오늘의 현황 갱신 줄이 '단독 · 통신'으로 나눠 보이는지 (가짜 응답, 실서버 접속 없음)"""
import pathlib as _pl, os, sys, ast
from datetime import datetime, timedelta, timezone
REPO = _pl.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "fake")
import news_digest as nd
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
KST = timezone(timedelta(hours=9))
now = datetime(2026, 12, 7, 9, 45, tzinfo=KST)
def pub(m): return (now - timedelta(minutes=m)).strftime("%a, %d %b %Y %H:%M:%S +0900")
RSS = {"news.xml": [("수은, 미주투자공사와 5억달러 규모 핵심광물 사업 공동지원", "https://www.yna.co.kr/view/AKR1", pub(21)),
                    ("현대차, 미국 공장 증설", "https://www.yna.co.kr/view/AKR2", pub(10)),
                    ("오늘의 날씨", "https://www.yna.co.kr/view/AKR3", pub(5))],
       "economy.xml": [("현대차, 미국 공장 증설", "https://www.yna.co.kr/view/AKR2", pub(10)),
                       ("[포토] 기아 전시장", "https://www.yna.co.kr/view_photo/PYH9", pub(8)),
                       ("기아, 어제 낸 신차", "https://www.yna.co.kr/view/AKR4", pub(60 * 50))],
       "industry.xml": [], "market.xml": []}
class R:
    def __init__(s, body): s.content = body.encode("utf-8")
    def raise_for_status(s): pass
calls = []
def fake_get(url, headers=None, timeout=None):
    calls.append(url)
    name = url.rsplit("/", 1)[-1]
    items = "".join(f"<item><title>{t}</title><link>{l}</link><pubDate>{d}</pubDate></item>" for t, l, d in RSS[name])
    return R(f"<rss><channel>{items}</channel></rss>")
nd._SPORTS_KEYS.append(())  # 스포츠 RSS는 읽지 않게
nd._YNA_ITEMS.clear()
cut = now - timedelta(hours=48)
car = nd.wire_quick("차·배터리", cut, get=fake_get)
check([i["title"] for i in car] == ["현대차, 미국 공장 증설"] and car[0]["publisher"] == "연합뉴스", f"차·배터리: 검색어가 제목에 든 RSS 기사만, 같은 주소는 한 번, 사진 페이지·48시간 지난 것 뺌 {[i['title'] for i in car]}")
en = nd.wire_quick("에너지·화학", cut, get=fake_get)
check(any("핵심광물" in i["title"] for i in en), "에너지·화학: 핵심광물 기사")
check(len(calls) == 4, f"RSS는 한 실행에서 4곳 한 번씩만 읽음({len(calls)}번)")
src = (REPO / "collect_data.py").read_text(encoding="utf-8")
check('QUICK_WIRE = "통신빠름"' in src and 'nd.wire_quick(sector, cutoff)' in src and '"wire_updated": wire_stamp' in src, "수집기: 15분 회차 통신(RSS)·통신 갱신 시각 따로 저장")
wf = (REPO / ".github/workflows/news_digest.yml").read_text(encoding="utf-8")
check("--modes 단독,통신빠름" in wf, "15·30·45분 회차가 통신을 RSS로 모음")
# 오늘의 현황 갱신 줄
app = (REPO / "app.py").read_text(encoding="utf-8")
t = ast.parse(app)
code = "\n".join(ast.get_source_segment(app, n) for n in t.body if isinstance(n, ast.FunctionDef) and n.name == "today_status_html")
ns = {"datetime": datetime, "KST": KST, "STALE_TODAY_MIN": {True: 40, False: 150}, "TODAY_WINDOW": "12시간"}
exec(code, ns)
h = ns["today_status_html"]("2026-12-07 09:46", now.replace(minute=50), "2026-12-07T09:00")
check("단독 09:46" in h and "통신 09:00" in h, "통신을 늦게 모았으면 '단독 09:46 · 통신 09:00'으로 나눠 보임")
h2 = ns["today_status_html"]("2026-12-07 09:46", now.replace(minute=50), "2026-12-07T09:46")
check("갱신 09:46" in h2 and "통신" not in h2, "같은 시각이면 '갱신 09:46' 하나")
check('_rec.get("wire_updated") or _rec.get("updated")) if kind == "통신"' in app, "산업 뉴스 '최신 기사 더 찾기'(통신)는 통신을 마지막으로 모은 시각부터")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
