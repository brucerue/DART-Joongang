"""오늘의 현황 특징주: 묶은 섹터(차·배터리 등)는 낱개 섹터(자동차·배터리)별로 상승·하락 2개씩 (가짜 시세)"""
import pathlib as _pl
REPO = str(_pl.Path(__file__).resolve().parents[1])  # 저장소 폴더 (tests/run_all.py는 임시 복사본에서 돌린다)
FIX = str(_pl.Path(__file__).resolve().parent / "fixtures")  # 시험용 자료
import os, sys, json, requests
os.environ["DART_API_KEY"] = "x"*40
sys.path.insert(0, REPO)
D = FIX
PR = json.load(open(f"{D}/fx_prices.json")); IN = json.load(open(f"{D}/fx_intraday.json"))
class R:
    status_code = 200; ok = True; text = "{}"
    def __init__(self, p=None): self._p = p if p is not None else {}
    def json(self): return self._p
    def raise_for_status(self): pass
def fake_get(url, *a, **k):
    if "prices.json" in url: return R(PR)
    if "intraday.json" in url: return R(IN)
    if url.endswith("/recent.json"): return R({"updated": "2026-11-03T10:00", "items": []})
    if "corp_codes" in url:
        r = requests.models.Response(); r.status_code = 200; r._content = b"corp_code,corp_name,stock_code\n"; return r
    return R()
requests.get = fake_get
class _S(requests.Session):
    def get(self, url, *a, **k): return fake_get(url)
requests.Session = _S
from streamlit.testing.v1 import AppTest
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
at = AppTest.from_file(REPO + "/app.py", default_timeout=300); at.run()
at.session_state["td_groups"] = ["차·배터리", "항공"]; at.run()
check(not at.exception, f"오류 없음 {[str(e.value)[:150] for e in at.exception]}")
md = "".join(m.value for m in at.markdown)
check("특징주" in md, "특징주 칸이 나옴")
check('<span class="mv-part">자동차</span>' in md and '<span class="mv-part">배터리</span>' in md, "차·배터리: 자동차·배터리 줄이 따로")
mv = [b for b in at.button if str(b.key).startswith(("mvu_", "mvd_"))]
car = [b for b in mv if str(b.key).startswith(("mvu_0_0_", "mvd_0_0_"))]
check(mv and 0 < len(car) <= 4, f"자동차 줄: 상승·하락 최대 2개씩 (버튼) {[b.label for b in car]}")
check(all(("▲" in b.label) == b.key.startswith("mvu_") for b in mv), "오른 종목은 mvu_(빨강), 내린 종목은 mvd_(파랑)")
check(any(str(b.key).startswith(("mvu_1_0_", "mvd_1_0_")) for b in mv) and md.count('mv-part">') >= 2, "묶지 않은 섹터(항공)도 특징주 버튼")
mv[0].click().run()
cap = " ".join(c.value for c in at.caption)
check(not at.exception and "최고" in cap and "최저" in cap, f"특징주를 누르면 주가 추이 팝업 {[str(e.value)[:150] for e in at.exception]}")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
