"""경제 지표 탭(관리자): 섹터별 KOSIS 업종 지표·ECOS BSI·물가, '○년 만에 최고' 기사거리, 지표 추이 팝업 (가짜 자료)"""
import pathlib as _pl
REPO = str(_pl.Path(__file__).resolve().parents[1])
import os, sys, types, requests
os.environ["DART_API_KEY"] = "x" * 40
import pandas as pd
sys.path.insert(0, REPO)
import econ_calc as ec


def months(n, end=(2026, 10)):
    y, m = end
    out = []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


MS = months(40)
# 자동차 생산: 늘 100 근처, 마지막 달만 크게 늘어 '전년比 증가율 ○년 만에 최대'
prod = [[t, 100.0 + (i % 12)] for i, t in enumerate(MS)]
prod[-1][1] = 160.0
KOSIS = {"ind": {"C30": {"name": "자동차", "prod": prod, "ship": [[t, 100.0] for t in MS], "inv": [[t, 90.0 + i] for i, t in enumerate(MS)], "util": []}},
         "svc": {}, "mfg": {}}
ECON = {"fx": {}, "rate": [], "bsi": {"C3000": {"name": "자동차", "act": [[t, 80.0] for t in MS[:-1]] + [[MS[-1], 95.0]], "out": []}},
        "ppi": {"3121AA": {"name": "자동차및부품", "s": [[t, 110.0] for t in MS]}}}
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)

# 순수 계산
items = ec.tab_indicators({"ind": ["C30"], "bsi": ["C3000"], "ppi": ["3121AA"]}, ECON, KOSIS)
ids = [it["id"] for it in items]
check(ids == ["ind|C30|prod", "ind|C30|ship", "ind|C30|inv", "bsi|C3000|act", "ppi|3121AA"], f"지표 목록(자료 없는 가동률·전망 뺌) {ids}")
sm = {it["id"]: ec.indicator_summary(it) for it in items}
p = sm["ind|C30|prod"]
check(p["chg_text"].startswith("전년比 +") and any(n.startswith("증가율") and "최대" in n for n in p["notes"]), f"생산 기사거리 {p}")
check(any("연속 증가(전년比)" in n for n in sm["ind|C30|inv"]["notes"]), f"재고 연속 증가 {sm['ind|C30|inv']['notes']}")
b = sm["bsi|C3000|act"]
check(b["chg_text"] == "전월比 +15.0" and any("자료 시작" in n and "최고" in n for n in b["notes"]), f"BSI 수준 기록 {b}")
check(ec.sign_streak([["1", 1], ["2", -1], ["3", 2], ["4", 3]]) == 2 and ec.sign_streak([]) == 0, "부호 연속")
check(ec.yoy_series([["202501", 100.0], ["202601", 110.0]]) == [["202601", 10.000000000000009]], "전년比 계산")

class R:
    status_code = 200; text = "{}"; ok = True; content = b"{}"
    def __init__(self, p=None): self._p = p if p is not None else {}
    def json(self): return self._p
    def raise_for_status(self): pass
def fake_get(url, *a, **k):
    if "/econ/econ.json" in url: return R(ECON)
    if "/kosis/kosis.json" in url: return R(KOSIS)
    if "corp_codes.csv" in url:
        r = requests.models.Response(); r.status_code = 200; r._content = b"corp_code,corp_name,stock_code\n"; return r
    return R()
requests.get = fake_get
class _S(requests.Session):
    def get(self, url, *a, **k): return fake_get(url, *a, **k)
requests.Session = _S
class FakeDart:
    def __init__(self, key): self.corp_codes = pd.DataFrame({"corp_code": ["1"], "corp_name": ["삼성전자"], "stock_code": ["005930"]})
    def __getattr__(self, n): return lambda *a, **k: pd.DataFrame()
sys.modules["OpenDartReader"] = types.SimpleNamespace(OpenDartReader=FakeDart)
from streamlit.testing.v1 import AppTest
at = AppTest.from_file(REPO + "/app.py", default_timeout=300); at.run()
check(not at.exception, f"오류 없음 {[str(e.value)[:150] for e in at.exception]}")
check("경제 지표" in [t.label for t in at.tabs], "관리자(시험)엔 경제 지표 탭")
check(at.session_state["ec_sec"] == "차·배터리", "처음엔 첫 섹터")
btn = [x for x in at.button if str(x.key).startswith("ecb_")]
check(len(btn) == 5 and any("자동차 생산" in x.label and "160.0" in x.label and "🔸" in x.label for x in btn), f"지표 버튼 {[x.label for x in btn]}")
md = " ".join(m.value for m in at.markdown)
check("기사거리" in md and "이후 최대" in md, "기사거리 상자")
at.button(key="ecb_ind|C30|prod").click().run()
md2 = " ".join(m.value for m in at.markdown)
check(not at.exception and "전년 같은 달 대비" in md2, f"지표를 누르면 추이 팝업 {[str(e.value)[:150] for e in at.exception]}")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
