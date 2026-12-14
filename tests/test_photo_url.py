"""사진·화보 페이지 거르기 (2026.12.06): 몇 달 전 [단독] 기사의 사진 페이지(view_photo.php 등)가 새 시각으로 다시 올라와 단독으로 잡히던 문제.
수집기(원문 주소로 바꾼 뒤)·알림(dump)·앱 화면(모아 둔 자료)에서 모두 뺀다 (가짜 자료, 실서버 접속 없음)"""
import pathlib as _pl, os, sys
REPO = _pl.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "fake")
import news_digest as nd
import collect_data as cd
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
photo = "https://m.etoday.co.kr/view_photo.php?idxno=2616783&seq=1"
for u in (photo, "https://photo.newsis.com/view/?id=NISI2026", "https://www.example.co.kr/news/photo_view.html?no=1", "https://www.example.com/gallery/123", "https://www.yna.co.kr/view/PYH20261213028600013"):
    check(nd.A["is_photo_url"](u), f"사진 페이지: {u[:50]}")
for u in ("https://www.etoday.co.kr/news/view/2616783", "https://www.hankyung.com/article/2026120412345", "https://www.chosun.com/economy/2026/12/04/ABC/",
          "https://www.yna.co.kr/view/AKR20261204000100003", "https://news.google.com/rss/articles/CBMi"):
    check(not nd.A["is_photo_url"](u), f"기사 페이지는 그대로: {u[:50]}")
found = {("단독", "차·배터리"): [{"title": "[단독] 기아 노조도 파업 돌입…26일", "url": photo}, {"title": "[단독] 현대차 새 공장", "url": "https://www.etoday.co.kr/news/view/1"}]}
store = {photo: {"u": photo, "t": "[단독] 기아 노조도 파업 돌입…26일"}, "https://www.etoday.co.kr/news/view/1": {"u": "x"}}
n = cd.drop_photo_pages(found, store)
check(n == 2 and [i["title"] for i in found[("단독", "차·배터리")]] == ["[단독] 현대차 새 공장"] and photo not in store, "수집기: 찾은 기사·모아 둔 것에서 사진 페이지를 지움(알림 dump에도 안 들어감)")
src = (REPO / "app.py").read_text(encoding="utf-8")
check('not (isinstance(r, dict) and is_photo_url(r.get("u")))' in src, "앱: 모아 둔 자료를 읽을 때 사진 페이지 줄을 뺌")
csrc = (REPO / "collect_data.py").read_text(encoding="utf-8")
check(csrc.index("drop_photo_pages(found, store)") < csrc.index('dump[f"{mode}|{sector}"] = items'), "원문 주소로 바꾼 뒤, 알림용 dump를 만들기 전에 거름")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
