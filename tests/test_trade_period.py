"""무역: 요청 기간과 실제 집계기간 — 국가별·품목별 자료의 마지막 달이 총괄보다 앞이면 그 달까지만 합하고 알림 (가짜 자료, 실서버 접속 없음)"""
import pathlib as _pl, sys
REPO = _pl.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import trade_calc as tc
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
months = ["2025-10", "2025-11", "2026-09", "2026-10", "2026-11"]
total = [10, 11, 12, 13, 14]
cty_a = [5, 5, 6, 6, None]   # 국가별은 11월분이 아직 없음
cty_b = [1, 1, 1, 1, None]
check(tc.actual_end(months, [cty_a, cty_b], "2026-09", "2026-11") == "2026-10", "국가별 자료의 실제 마지막 달 = 10월")
check(tc.actual_end(months, [total], "2026-09", "2026-11") == "2026-11", "총괄은 11월까지")
check(tc.actual_end(months, [cty_a], "2026-11", "2026-11") is None, "그 기간에 값이 하나도 없으면 None")
note = tc.period_gap_note("2026-01", "2026-11", "2026-10", "국가별 자료")
check(note.startswith("실제 집계기간 2026.01~2026.10") and "11월분" in note, f"알림 글: {note[:60]}")
check(tc.period_gap_note("2026-01", "2026-11", "2026-11") == "" and tc.period_gap_note("2026-01", "2026-11", None) == "", "다 있으면 알림 없음")
check("11~12월분" in tc.period_gap_note("2026-01", "2026-12", "2026-10"), "두 달 이상 빠지면 '11~12월분'")
check(tc.rows_end([{"ym": "2026.09"}, {"ym": "2026.10"}]) == "2026-10" and tc.rows_end([]) is None, "관세청 품목 행의 마지막 달")
m = tc.merge_hs_totals([{"_end": "2026-10", "8703": ["승용차", 1, 0, 0, 0]}, {"_end": "2026-09", "8703": ["승용차", 2, 0, 0, 0]}])
check(m["_end"] == "2026-10" and m["8703"][1] == 3, "여러 나라를 합쳐도 실제 마지막 달은 가장 늦은 달")
# 같은 기간끼리: 국가별 합 = 총괄의 같은 기간 합 (예전엔 총괄만 11월이 들어가 합이 달랐음)
end = tc.actual_end(months, [cty_a, cty_b], "2026-09", "2026-11")
s_c = sum(tc.stored_period(c, [None] * 5, months, "2026-09", end)["exp"] for c in (cty_a, cty_b))
s_t = tc.stored_period(total, [None] * 5, months, "2026-09", end)["exp"]
check(s_c == 14 and s_t == 25 and "2026-11" not in [ym for ym in months if "2026-09" <= ym <= end], "총괄 합계도 실제 기간(9~10월)으로만 계산")
src = (REPO / "app.py").read_text(encoding="utf-8")
for where, pat in [("국가별 순위(모아 둔 자료)", 'f"{rq[\'level\']}별 자료"'), ("국가별 순위(20대 품목)", "(20대 품목) 국가별 자료"), ("국가별 순위(HS)", '"관세청 품목별 국가별 자료"'),
                   ("일반 검색", '"이 품목·지역 자료"'), ("품목별 구성(20대)", '"20대 품목 국가별 자료"'), ("품목별 구성(HS)", 'cur.pop("_end", None)')]:
    check(pat in src, f"{where}에 실제 집계기간 적용")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
