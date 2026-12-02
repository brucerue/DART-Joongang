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

"""유통팀(유통 — 2026.12.02 식품·뷰티·패션을 합침)과 제약·바이오(2026.12 공개)는 모두에게(알람 포함), 준비 중인 건설은 관리자 주소(?lab=1)에서만 보이고 텔레그램 알람에는 없다"""
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
LAB = ["건설"]
RETAIL = ["유통"]
BIO = "제약·바이오"
BIO_UI = "바이오"  # 화면에 보이는 짧은 이름 (SECTOR_SHORT)
def pills(at, key):
    return [p for p in at.get("button_group") if getattr(p, "key", None) == key]
def options(at, key):
    got = pills(at, key)
    return [str(o.content) if hasattr(o, "content") else str(o) for o in got[0].options] if got else []
def team_keys(at, prefix):
    return [b.key for b in at.button if (b.key or "").startswith(prefix + "_team_")]

at = AppTest.from_file(REPO + "/app.py", default_timeout=300); at.run()
check(not at.exception, "일반 주소: 오류 없음")
td = options(at, "nw_통신_groups")
check(td and not any(x in td for x in LAB) and all(x in td for x in RETAIL + [BIO_UI]), f"일반 주소: 산업 뉴스에 유통·식품·뷰티·패션·제약·바이오는 보이고 건설은 없음 {td}")
keys = team_keys(at, "nw_통신")
check("nw_통신_team_유통팀" in keys, f"일반 주소: 유통팀 버튼 있음 {keys}")
[b for b in at.button if b.key == "nw_통신_team_유통팀"][0].click(); at.run()
check(list(at.session_state["nw_통신_groups"]) == RETAIL and not at.exception, f"일반 주소: 유통팀 누르면 세 섹터 {list(at.session_state['nw_통신_groups'])}")
cal = options(at, "cal_groups")
check(cal and not any(x in cal for x in LAB) and all(x in cal for x in RETAIL + [BIO_UI]), "일반 주소: 실적 캘린더")
alarm = [m for m in at.multiselect if m.key == "alarm_sectors"]
check(alarm and not any(x in list(alarm[0].options) for x in LAB) and all(x in list(alarm[0].options) for x in RETAIL + [BIO_UI]), "일반 주소: 알람 받을 섹터에 유통팀 섹터·제약·바이오")

at2 = AppTest.from_file(REPO + "/app.py", default_timeout=300); at2.query_params["lab"] = "1"; at2.run()
check(not at2.exception, "관리자 주소: 오류 없음")
td2 = options(at2, "nw_통신_groups")
check(all(x in td2 for x in LAB + RETAIL), f"관리자 주소: 산업 뉴스 섹터에 보임 {td2}")
cal2 = options(at2, "cal_groups")
check(all(x in cal2 for x in LAB), "관리자 주소: 실적 캘린더에 보임")
alarm2 = [m for m in at2.multiselect if m.key == "alarm_sectors"]
check(alarm2 and not any(x in list(alarm2[0].options) for x in LAB), "관리자 주소: 알람 받을 섹터에 건설은 없음")

os.environ.setdefault("TELEGRAM_BOT_TOKEN", "fake")
import importlib; sys.path.insert(0, REPO); nd = importlib.import_module("news_digest")
check(all(x in nd.A["NEWS_SECTORS"] for x in LAB + RETAIL), "수집기: 모두 모아 둠")
check(nd.A["TEAM_PRESETS"].get("유통팀") == RETAIL, "텔레그램 팀: 유통팀 있음")
check(nd.migrate_sectors(["식품", "뷰티·패션"]) == (["유통"], ["유통"]) and nd.migrate_sectors(["유통", "식품", "뷰티·패션"]) == (["유통"], []), "옛 설정: 식품·뷰티·패션은 유통으로(셋 다 받던 사람은 그대로)")
check({"식품", "뷰티·패션"} <= set(nd.A["MERGED_SECTORS"]["유통"]) and "식품" not in nd.A["NEWS_SECTORS"], "유통 = 유통·식품·뷰티·패션 (재무·주가는 낱개)")
check(list(nd.A["ALARM_SECTORS"][-2:]) == RETAIL + [BIO] and "식품" not in nd.A["ALARM_SECTORS"] and "건설" not in nd.A["ALARM_SECTORS"], "텔레그램 섹터: 유통팀·제약·바이오는 끝에 추가(신청 링크 순서 유지), 건설은 없음")
check(list(nd.A["MERGED_SECTORS"]["중후장대"]) == ["조선·해운", "방산", "철강", "기계·로봇"], "중후장대에 기계·로봇")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
