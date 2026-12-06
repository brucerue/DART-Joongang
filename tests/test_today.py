import pathlib as _pl
REPO = str(_pl.Path(__file__).resolve().parents[1])  # 저장소 폴더 (tests/run_all.py는 임시 복사본에서 돌린다)
FIX = str(_pl.Path(__file__).resolve().parent / "fixtures")  # 시험용 자료
import os, sys, types, json, requests, datetime as dtm
os.environ["DART_API_KEY"] = "x"*40
import pandas as pd
sys.path.insert(0, REPO)
KST = dtm.timezone(dtm.timedelta(hours=9))
now = dtm.datetime.now(KST)
def d(h): return (now - dtm.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M")
ROWS = [
 {"t": "현대차 신형 전기차 공개", "u": "https://x/1", "p": "연합뉴스", "k": "통신", "d": d(1), "s": ["자동차"], "g": ["현대차"]},
 {"t": "현대차 신형 전기차 공개…가격은", "u": "https://x/2", "p": "연합뉴스", "k": "통신", "d": d(2), "s": ["자동차"], "g": ["현대차"]},
 {"t": "[단독] 기아 미국 공장 증설", "u": "https://x/3", "p": "한국경제", "k": "단독", "d": d(3), "s": ["자동차"], "g": ["기아"]},
 {"t": "기아 최대주주등소유주식변동신고서", "u": "https://x/4", "p": "DART", "k": "공시", "d": d(4), "s": ["자동차"], "g": ["기아"]},
 {"t": "열다섯 시간 전 통신", "u": "https://x/15", "p": "연합뉴스", "k": "통신", "d": d(15), "s": ["자동차"], "g": ["현대차"]},
 {"t": "너무 오래된 기사", "u": "https://x/5", "p": "연합뉴스", "k": "통신", "d": d(60), "s": ["자동차"], "g": []},
 {"t": "삼성전자 HBM4 양산", "u": "https://x/6", "p": "연합뉴스", "k": "통신", "d": d(1), "s": ["반도체"], "g": ["삼성전자"]},
 {"t": "LG전자 신형 냉장고", "u": "https://x/7", "p": "연합뉴스", "k": "통신", "d": d(2), "s": ["전자"], "g": ["LG전자"]},
]
REC = {"updated": now.strftime("%Y-%m-%dT%H:%M"), "items": ROWS}
class R:
    status_code = 200; text = "{}"; ok = True; content = b"{}"
    def __init__(self, p=None): self._p = p if p is not None else {}
    def json(self): return self._p
    def raise_for_status(self): pass
IRDAY = (now + dtm.timedelta(days=2)).date()
BRIEF = {"updated": now.strftime("%Y-%m-%dT06:16"), "sectors": {"차·배터리": {"ir": [
    {"date": IRDAY.isoformat(), "corp": "현대자동차", "kind": "IR 개최", "purpose": "2026년 실적 설명", "filed": now.strftime("%Y-%m-%d"),
     "url": "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261201800490"},
    {"date": (now - dtm.timedelta(days=1)).date().isoformat(), "corp": "기아", "purpose": "지난 일정", "filed": "", "url": ""}]}}}
ECON = {"fx": {"원/달러": [["20261202", 1324.7], ["20261203", 1326.1]]}, "rate": [["20261203", 3.25]],
        "bsi": {"C3000": {"name": "자동차", "act": [["202610", 80.0], ["202611", 89.0]], "out": [["202612", 87.0]]}},
        "ppi": {"3121AA": {"name": "자동차및부품", "s": [["202510", 110.0], ["202610", 112.2]]}}}
DART_CALLS = []
def fake_get(url, *a, **k):
    if "/data/recent.json" in url: return R(REC)
    if "/brief/brief.json" in url: return R(BRIEF)
    if "/econ/econ.json" in url: return R(ECON)
    if "opendart" in url: DART_CALLS.append(url)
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
import today_calc as tdc
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
# 순수 계산
since = tdc.window_start(now, "12시간")
check(len(tdc.sector_items(ROWS, "자동차", "통신", since)) == 2, "12시간: 자동차 통신 2건(15시간 전·오래된 기사 제외)")
check(tdc.counts(ROWS, "자동차", since) == {"통신": 2, "단독": 1, "공시": 1}, f"건수 {tdc.counts(ROWS, '자동차', since)}")
snap = pd.DataFrame([{"code": "1", "name": "A", "close": 100.0, "rate": 3.0}, {"code": "2", "name": "B", "close": 50.0, "rate": -2.0},
                     {"code": "3", "name": "C", "close": 70.0, "rate": 1.0}, {"code": "4", "name": "D", "close": 20.0, "rate": None}])
up, down = tdc.movers(snap, ["1", "2", "3", "4"], 1)
check([r["name"] for r in up] == ["A"] and [r["name"] for r in down] == ["B"], f"등락 상·하위 {up} {down}")
# 앱
at = AppTest.from_file(REPO + "/app.py", default_timeout=300); at.run()
check(not at.exception, f"예외 없음 {[str(e.value)[:120] for e in at.exception]}")
labs = [t.label for t in at.tabs]
check(labs[0] == "오늘의 현황", f"탭 {labs}")
check(not at.session_state.get("td_groups") and any("섹터나 팀을 하나 이상" in i.value for i in at.info), f"처음엔 섹터 선택 없음 {list(at.session_state.get('td_groups') or [])}")
at.session_state["td_groups"] = ["차·배터리", "중후장대", "에너지·화학"]; at.run()  # 모아 둔 줄은 옛 이름 '자동차' -> 읽을 때 차·배터리로
md = " ".join(m.value for m in at.markdown)
check("신형 전기차 공개" in md and "기아 미국 공장 증설" in md and "너무 오래된" not in md, "자동차 기사·단독 표시, 오래된 기사 제외")
import re as _re
pills = _re.findall(r'td-pill k\d">(\S+) <b>(\d+)</b>', md)
check(pills[:3] == [("단독", "1"), ("통신", "2"), ("공시", "1")], f"섹터 머리의 건수 알약 {pills[:3]}")
cap = " ".join(c.value for c in at.caption)
check('class="stat-line"' in md and "최근 12시간 기사·공시" in md and "분 전" in md, "갱신 한 줄(초록 점·몇 분 전·12시간 고정, 2026.12.06)")
check("열다섯 시간 전 통신" not in md, "12시간보다 오래된 기사는 안 보임(2026.12.06: 24시간 → 12시간)")
_i = [md.find(x) for x in ('k1">단독', 'k2">통신', "실적·IR 일정")]
check(all(i >= 0 for i in _i) and _i == sorted(_i), f"읽는 순서: 단독 → 통신 → 실적 (2026.12.06) {_i}")
check("실적·IR 일정" in md and "현대자동차" in md and "2026년 실적 설명" in md and "20261201800490" in md and "지난 일정" not in md,
      "실적·IR 일정은 아침에 계산해 둔 자료(brief.json)에서 (지난 일정은 뺌)")
check(not [u for u in DART_CALLS if "list.json" in u or "company.json" in u or "document" in u], f"오늘의 현황을 열 때 DART에 일정을 묻지 않음 {DART_CALLS[:3]}")
mk = {b.key: b.label for b in at.button if str(b.key).startswith("mk_")}
check("1,326.1" in mk.get("mk_달러", "") and "▲1.4" in mk.get("mk_달러", "") and "3.25%" in mk.get("mk_기준금리", ""), f"시세판 위 환율·기준금리 칸 {mk}")
at.button(key="mk_달러").click().run()
md2 = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
check(not at.exception and "→" in md2 and "최고" in md2, "환율 칸을 누르면 추이 팝업(기간 요약)")
check("업황 지표" not in md, "섹터 카드 업황 지표는 뺌 (2026.12.03)")
# 묶기: 두 통신 기사는 한 묶음
check("2건 · 같은 사건 묶어 1" in md, "같은 사건 통신 기사는 한 묶음(건수 표기 줄임)")
# 섹터 바꾸기
at.button_group(key="td_groups").set_value(["반도체·전자"]).run()
md = " ".join(m.value for m in at.markdown)
check(not at.exception and "삼성전자 HBM4 양산" in md and "LG전자 신형 냉장고" in md and "신형 전기차 공개" not in md, "섹터를 바꾸면 그 섹터 기사만")
check(not [r for r in at.radio if r.key == "td_period"], "기간 선택지 없음(12시간 고정)")
at.button_group(key="td_groups").set_value([]).run()
check(any("섹터나 팀을 하나 이상" in i.value for i in at.info), "섹터 없으면 안내")
at3 = AppTest.from_file(REPO + "/app.py", default_timeout=300); at3.query_params["sec"] = "반도체·전자,없는섹터"; at3.run()
check(any(e.label == "전자 · 섹터 바꾸기" for e in at3.expander) and not any(str(e.label).endswith("섹터 바꾸기") for e in at.expander), "주소로 섹터를 이미 골라 들어오면 섹터 칸을 접음(처음엔 펼침), 칸 이름에 고른 섹터")
check(list(at3.session_state["td_groups"]) == ["반도체·전자"], f"주소의 sec=…로 고른 섹터를 되살림 {at3.session_state['td_groups'] if 'td_groups' in at3.session_state else None}")
at3.button_group(key="td_groups").set_value(["항공", "재계"]).run()
at4 = AppTest.from_file(REPO + "/app.py", default_timeout=300); at4.run()
at4.button_group(key="td_groups").set_value(["항공"]).run()
check(not any(e.label == "섹터 바꾸기" for e in at4.expander), "처음 화면에서 섹터를 하나씩 고를 땐 섹터 칸을 접지 않음")
[b for b in at4.button if b.key == "td_team_차팀"][0].click().run()
check(not any(e.label == "섹터 바꾸기" for e in at4.expander) and "차·배터리" in list(at4.session_state["td_groups"]), "팀을 눌러도 섹터 칸은 접지 않음 (2026.12.02 되돌림)")
md3 = " ".join(m.value for m in at3.markdown)
check('class="td-jumps"' in md3 and 'href="#td-sec-1"' in md3 and 'id="td-sec-1"' in md3, "섹터를 여럿 고르면 맨 위 바로가기(누르면 그 섹터 카드로)")
check(at3.query_params.get("sec") in (["항공,재계"], "항공,재계"), f"고른 섹터를 주소에 남김 {at3.query_params.get('sec')}")
at3.button_group(key="td_groups").set_value([]).run()
check(not at3.query_params.get("sec"), "섹터를 다 빼면 주소에서도 지움")
print("실패", fails); sys.exit(1 if fails else 0)
