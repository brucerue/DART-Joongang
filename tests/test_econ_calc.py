"""경제 지표 계산(econ_calc.py): 시장 한 줄(환율 전일 대비·기준금리), 업종 BSI(전월比·다음 달 전망), 물가지수(전년 같은 달 대비)"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import econ_calc as ec
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
E = {"fx": {"원/달러": [["20261202", 1324.7], ["20261203", 1326.1]], "원/100엔": [["20261203", 905.0]]},
     "rate": [["20261202", 3.25], ["20261203", 3.25]],
     "bsi": {"C3000": {"name": "자동차", "act": [["202610", 80.0], ["202611", 89.0]], "out": [["202611", 83.0], ["202612", 87.0]]}},
     "ppi": {"3121AA": {"name": "자동차및부품", "s": [["202510", 110.0], ["202609", 111.6], ["202610", 112.2]]}},
     "xpi": {"3121AA": {"name": "자동차및부품", "s": [["202610", 115.0]]}}}
m = ec.market_items(E)
check([x["name"] for x in m] == ["달러", "100엔", "기준금리"], f"시장 한 줄 순서 {[x['name'] for x in m]}")
check(abs(m[0]["diff"] - 1.4) < 1e-9 and m[1]["diff"] is None and m[2]["value"] == 3.25 and m[2]["diff"] == 0, "환율 전일 대비, 하루치면 대비 없음, 기준금리")
s = ec.sector_indicators(E, {"bsi": ["C3000", "없음"], "ppi": ["3121AA"], "xpi": ["3121AA"], "mpi": ["x"]})
b = s["bsi"][0]
check(len(s["bsi"]) == 1 and b["value"] == 89 and b["diff"] == 9 and b["out"] == 87 and b["out_ym"] == "202612", f"BSI 실적·전월比·전망 {b}")
p = s["prices"]
check(len(p) == 2 and abs(p[0]["yoy"] - 2.0) < 1e-9 and p[1]["yoy"] is None and p[0]["label"] == "생산자물가", f"물가 전년比(1년 전 없으면 없음) {p}")
check(ec.month_label("202611") == "11월" and ec.month_label("") == "", "월 표기")
check(ec.market_items({}) == [] and ec.sector_indicators({}, {"bsi": ["C3000"]}) == {"bsi": [], "prices": []}, "자료 없으면 빈 칸")
E2 = {"fx": {"원/달러": [["20261001", 1400.0], ["20261102", 1450.5], ["20261203", 1326.1]]}, "rate": [["20250101", 3.0], ["20250601", 3.0], ["20251001", 3.25], ["20261203", 3.25]]}
check(ec.trend_key("달러") == ("fx", "원/달러") and ec.trend_key("기준금리") == ("rate", None) and ec.trend_key("파운드") is None, "추이 이름 -> 자료")
r = ec.trend_rows(E2, "달러", "20261101", "20261231")
check([x[0] for x in r] == ["20261102", "20261203"], f"기간으로 자르기 {r}")
sm = ec.trend_summary(ec.trend_rows(E2, "달러"))
check(sm["hi"] == 1450.5 and sm["lo_d"] == "20261203" and abs(sm["diff"] - (-73.9)) < 1e-9, f"기간 요약 {sm}")
check(ec.rate_changes(ec.trend_rows(E2, "기준금리")) == [["20250101", 3.0], ["20251001", 3.25]], "기준금리 변경 시점만")
check(ec.trend_summary([]) is None and ec.trend_rows({}, "달러") == [], "자료 없으면 빈 칸(추이)")
rn = ec.record_note([["202401", 5.0], ["202402", 3.0], ["202403", 4.0], ["202404", 6.0]], min_months=3)
check(rn["high"]["text"].startswith("자료 시작(2024.01) 이후 최고") and rn["streak"] == 2 and rn["streak_text"] == "2개월 연속 상승", f"기록 문구 {rn}")
_ms = [f"{y}{m:02d}" for y in range(2020, 2026) for m in range(1, 13)][:66]  # 2020.01 ~ 2025.06 (달이 이어짐)
rn = ec.record_note([[t, 9.0 if t == "202001" else (6.0 if t == "202506" else 3.0)] for t in _ms], min_months=3)
check(rn["high"]["text"] == "5년 5개월 만에 최고 (2020.01 9.0 이후)", f"○년 만에 최고 {rn['high']}")
check(abs(ec.won_value_pct(1300, 1400) - (-7.142857)) < 1e-4 and ec.won_value_pct(0, 1) is None, "원화 가치 변동률은 환율 변동률과 다름 (1,300→1,400원: -7.14%)")
check(ec.sign_streak([["202601", 1.0], ["202603", 2.0], ["202604", 3.0]]) == 2, "빠진 달(2월)이 있으면 연속이 끊김")
check(ec.contiguous_tail([["202604", 3], ["202601", 1], ["202603", 2], ["202603", 2.5]]) == [["202603", 2.5], ["202604", 3]], "정렬·중복 정리 후 끝부분만")
rn = ec.record_note([["202001", 9.0], ["202002", 1.0], ["202004", 2.0], ["202005", 3.0], ["202006", 4.0]], min_months=1)
check(rn["high"]["text"].startswith("자료 시작(2020.04)") and rn["streak"] == 2, f"빠진 달 앞은 기록 계산에서 뺌 {rn}")
check(ec._rec_score({"gap": None}) == 0 and ec._rec_score({"gap": 30}) == 30, "기사거리 무게 = 기간")
check(ec.gap_text(12) == "1년" and ec.gap_text(5) == "5개월" and ec.gap_text(27) == "2년 3개월", "기간 글자")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
