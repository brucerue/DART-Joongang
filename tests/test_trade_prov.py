"""무역 월별: 관세청 잠정치 기간(다음 달 15일 전) 표시"""
import pathlib as _pl, sys, datetime as d
sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))
import trade_calc as tc
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
check(tc.month_label("2026-11", d.date(2026, 12, 3)) == "2026.11 (잠정)", "12월 3일엔 11월이 잠정")
check(tc.month_label("2026-11", d.date(2026, 12, 15)) == "2026.11", "12월 15일부터 확정")
check(tc.month_label("2026-12", d.date(2027, 1, 2)) == "2026.12 (잠정)", "해 넘김")
check(not tc.is_provisional("2026-10", d.date(2026, 12, 3)), "지난달 전 달은 확정")
src = (_pl.Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
check("tc.month_label(m, datetime.now(KST).date())" in src and 'tag = ("잠정"' in src, "월간 화면이 잠정 표시(달 이름·숫자 카드 꼬리표)를 씀")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
