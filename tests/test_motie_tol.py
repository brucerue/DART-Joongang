"""산업부 수출입 동향 검산: 백만 달러 반올림 때문에 생기는 증감률 차이는 허용, 큰 차이는 막음"""
import pathlib as _pl, sys
sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))
import motie_flash as m
fails = []
def check(c, msg):
    print(("  ✅ " if c else "  ❌ ") + msg)
    if not c: fails.append(msg)
check(m.rounding_tol(50000, 60000) == 0.2, "큰 금액은 0.2%p 그대로")
v0, v1 = 332, 601  # 작은 금액: 반올림만으로 0.3%p 넘게 어긋날 수 있음 (2026.12 인도 수입 81.0 ≠ 80.7)
calc = (v1 / v0 - 1) * 100
check(abs(calc - (calc + 0.35)) <= m.rounding_tol(v0, v1), f"작은 금액은 반올림 오차 허용 {m.rounding_tol(v0, v1):.2f}")
check(abs(calc - (calc + 2.0)) > m.rounding_tol(v0, v1), "그래도 2%p 차이는 막음")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
