"""연합뉴스 중국어판 게이트웨이 사본(cb.yna.co.kr/gate/big5/…)을 본래 주소로 바꾸고, 기사 번호 날짜보다 2일 넘게 늦게 잡힌 옛 연합 기사는 뺀다
(2026.12.21: 12/1 '1조 석유 손실보전…' 기사가 12/21 07:00 통신으로, 11/7 야구 기사가 12/19 텔레그램으로) (가짜 자료)"""
import pathlib as _pl
REPO = str(_pl.Path(__file__).resolve().parents[1])
import sys
sys.path.insert(0, REPO)
from datetime import datetime, timedelta
import collect_data as cd
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
m1 = "https://cb.yna.co.kr/gate/big5/cn.yna.co.kr/view/AKR20261201106600003"
m2 = "https://cb.yna.co.kr/gate/big5/m-cn.yna.co.kr/view/AKR20261218045200030?section=news"
check(cd.clean_url(m1) == "https://www.yna.co.kr/view/AKR20261201106600003" and cd.clean_url(m2) == "https://www.yna.co.kr/view/AKR20261218045200030", "중국어판 사본 주소 -> 본래 기사 주소")
check(cd.clean_url("https://www.yna.co.kr/view/AKR20261218045200030") == "https://www.yna.co.kr/view/AKR20261218045200030", "본래 주소는 그대로")
now = datetime(2026, 12, 21, 7, 0, tzinfo=cd.KST)
found = {("통신", "에너지·화학"): [{"title": "1조 석유 손실보전 두고…", "url": cd.clean_url(m1), "dt": now},
                                 {"title": "오늘 기사", "url": "https://www.yna.co.kr/view/AKR20261221000100003", "dt": now},
                                 {"title": "어제 밤 기사", "url": "https://www.yna.co.kr/view/AKR20261220150000003", "dt": now},
                                 {"title": "다른 언론사", "url": "https://www.hankyung.com/article/2026120112345", "dt": now}]}
store = {"https://www.yna.co.kr/view/AKR20261107029600007": {"d": "2026-12-19T09:01"}, "https://www.yna.co.kr/view/AKR20261219000100003": {"d": "2026-12-19T09:01"}}
n = cd.drop_stale_yna(found, store)
check([i["title"] for i in found[("통신", "에너지·화학")]] == ["오늘 기사", "어제 밤 기사", "다른 언론사"], f"옛 연합 기사만 뺌 {[i['title'] for i in found[('통신', '에너지·화학')]]}")
check(list(store) == ["https://www.yna.co.kr/view/AKR20261219000100003"] and n == 2, "모아 둔 것에서도 옛 연합 기사 지움 (11/7 야구 기사가 12/19로)")
print("실패", fails); sys.exit(1 if fails else 0)
