"""출처와 함께 복사: trade_source(기간·잠정·조회일), copy_table_box(source=...)가 표 아래 '자료:' 줄을 붙이는지,
기사에 숫자를 옮기는 주요 표(무역·재무·업계 합산·판매·환율·경제 지표)에 연결됐는지 (가짜 st, 실서버 접속 없음)"""
import ast, pathlib as _pl, re, sys
from datetime import datetime, date, timedelta, timezone
import pandas as pd
REPO = _pl.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import trade_calc as tc
SRC = (REPO / "app.py").read_text(encoding="utf-8")
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
tree = ast.parse(SRC)
code = "\n".join(ast.get_source_segment(SRC, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("tsv_text", "copy_table_box", "trade_source"))
shown = {}
class Exp:
    def __enter__(self): return self
    def __exit__(self, *a): return False
class FakeSt:
    @staticmethod
    def expander(label): shown["label"] = label; return Exp()
    @staticmethod
    def caption(*a, **k): pass
    @staticmethod
    def code(text, **k): shown["code"] = text
class FakeDT(datetime):
    @classmethod
    def now(cls, tz=None): return datetime(2026, 12, 4, 10, 0, tzinfo=tz)
ns = {"st": FakeSt, "re": re, "tc": tc, "datetime": FakeDT, "KST": timezone(timedelta(hours=9))}
exec(code, ns)
src = ns["trade_source"]("2026.01~2026.11 월별", "산업부 잠정치 행 포함")
check(src == "자료: 관세청 수출입무역통계(통관 기준) · 2026.01~2026.11 월별(11월 잠정) · 산업부 잠정치 행 포함 · 2026.12.04 조회", f"무역 출처 한 줄(끝 달 잠정 표시): {src}")
check("잠정" not in ns["trade_source"]("2026.10"), "확정된 달(10월, 12월 15일 전이라도 지난 지난달)은 잠정 아님")
check(ns["trade_source"]("2026.11", base="관세청 10일 단위 수출입 잠정치").startswith("자료: 관세청 10일 단위"), "10일 단위는 출처 이름이 다름")
df = pd.DataFrame([{"월": "2026.11", "수출": "659.0억달러"}])
ns["copy_table_box"](df, "k", source=src)
check(shown["label"] == "출처와 함께 복사", "출처가 있으면 상자 이름 '출처와 함께 복사'")
lines = shown["code"].strip().split("\n")
check(lines[0] == "월\t수출" and lines[1] == "2026.11\t659.0억달러" and lines[-1] == src, "표(탭 구분) 아래 출처 한 줄")
ns["copy_table_box"](df, "k")
check(shown["label"] == "엑셀에 붙여넣기용 복사" and "자료:" not in shown["code"], "출처 없으면 예전 그대로")
for where, pat in [("무역 표 공통", r"copy=\(\"tr_s_copy\""), ("무역 순위·구성", r"copy=\(f\"\{key\}_copy\", trade_source\(period, title\)\)"),
                   ("무역 월간", r"\"tr_m_copy\""), ("무역 국가", r"\"tr_c_copy\""), ("무역 10일", r"관세청 10일 단위 수출입 잠정치"),
                   ("20대 품목 순위", r"\"tr_m_g_copy\""), ("재무 개별", r"\"fin_copy\""), ("재무상태", r"\"fin_bs_copy\""),
                   ("업계 합산", r"\"ind_copy\""), ("판매 실적", r"\"sales_copy\""), ("환율 팝업", r"\"mk_copy\""), ("경제 지표 팝업", r"\"eci_copy\"")]:
    check(re.search(pat, SRC) is not None, f"{where}에 출처와 함께 복사")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
