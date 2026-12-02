import pathlib as _pl
REPO = str(_pl.Path(__file__).resolve().parents[1])  # 저장소 폴더 (tests/run_all.py는 임시 복사본에서 돌린다)
FIX = str(_pl.Path(__file__).resolve().parent / "fixtures")  # 시험용 자료
import os, sys, types, requests
os.environ.setdefault("DART_API_KEY", "x"*40)
import pandas as pd
CSV = "corp_code,corp_name,stock_code\n" + "\n".join([f"0{i:07d},비상장사{i}," for i in range(52000)] + ["00126380,삼성전자,005930"]) + "\n"
class R:
    status_code = 200; text = "{}"; content = b"{}"; ok = True
    def json(self): return {}
    def raise_for_status(self): pass
def fake_get(url, *a, **k):
    if "corp_codes.csv" in url:
        r = requests.models.Response(); r.status_code = 200; r._content = CSV.encode("utf-8"); return r
    return R()
requests.get = fake_get
class FakeDart:
    def __init__(self, key): self.corp_codes = pd.DataFrame({"corp_code": ["00126380"], "corp_name": ["삼성전자"], "stock_code": ["005930"]})
    def __getattr__(self, n): return lambda *a, **k: pd.DataFrame()
sys.modules["OpenDartReader"] = types.SimpleNamespace(OpenDartReader=FakeDart)
from streamlit.testing.v1 import AppTest

"""팀 버튼을 누르면 섹터 칸이 '섹터 바꾸기'로 접힌다 (외신·실적 캘린더 — 오늘의 현황·산업 뉴스와 같은 방식). 섹터를 하나씩 고를 땐 펼친 그대로, 팀을 다시 눌러 다 빠지면 다시 펼침"""
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
def folded(at, inner_key):  # inner_key 위젯이 '섹터 바꾸기' 접힘 상자 안에 있는지
    for e in at.expander:
        if e.label == "섹터 바꾸기" and any(getattr(w, "key", None) == inner_key for w in e.get("button_group")):
            return True
    return False
for name, team_key, grp in (("외신", "gn_team_차팀", "gn_groups"), ("실적 캘린더", "cal_team_차팀", "cal_groups")):
    at = AppTest.from_file(REPO + "/app.py", default_timeout=300); at.run()
    if name == "외신":
        at.radio(key="news_mode").set_value("외신").run()
    check(not folded(at, grp), f"{name}: 처음엔 펼침")
    at.button_group(key=grp).set_value(["항공"]).run()
    check(not folded(at, grp), f"{name}: 섹터를 하나씩 고를 땐 펼친 그대로")
    at.button_group(key=grp).set_value([]).run()
    [b for b in at.button if b.key == team_key][0].click().run()
    check(folded(at, grp) and len(at.session_state[grp]) >= 2 and not at.exception, f"{name}: 팀을 누르면 접힘 {list(at.session_state[grp])}")
    [b for b in at.button if b.key == team_key][0].click().run()
    check(not folded(at, grp) and not list(at.session_state[grp]), f"{name}: 팀을 다시 눌러 다 빠지면 다시 펼침")
    pre = team_key.split("_team_")[0]
    b0 = [b for b in at.button if b.key == pre + "_secclr"]
    check(b0 and b0[0].disabled and "선택 해제" not in b0[0].label, f"{name}: 아무것도 안 골랐으면 꺼진 제목('섹터 …')")
    [b for b in at.button if b.key == team_key][0].click().run()
    clr = [b for b in at.button if b.key == pre + "_secclr"]
    check(bool(clr) and not clr[0].disabled and clr[0].label == "✕ 선택 해제", f"{name}: 고르면 '선택 해제' 나옴")
    clr[0].click().run()
    check(not list(at.session_state[grp]) and not folded(at, grp) and not at.exception, f"{name}: '선택 해제'를 누르면 모두 빠지고 다시 펼침")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
