"""외부 검토 B 묶음(2026.12.04): 시세판 '기사 각도' 카드(px_flow_cards), 무역 월간 증가율·증가액 1위 카드(trade_hot_cards),
공시 표 줄 누르면 자세히 보기로(disc_row_pick), 품목별 구성 줄 누르면 하위 HS로(trade_picked_code), 이름 칸 고정(pin_labels) (가짜 st, 실서버 접속 없음)"""
import ast, pathlib as _pl, sys, types
from datetime import datetime, timedelta, timezone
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
names = ("px_flow_cards", "trade_hot_cards", "disc_row_pick", "trade_picked_code", "pin_labels", "px_pct")
code = "\n".join(ast.get_source_segment(SRC, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names)
code += "\n" + next(ast.get_source_segment(SRC, n) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PIN_LABELS")
class CC:
    @staticmethod
    def Column(**k): return dict({"pinned": None}, **k)
st = types.SimpleNamespace(session_state={}, column_config=CC)
ns = {"st": st, "pd": pd, "tc": tc, "datetime": datetime, "KST": timezone(timedelta(hours=9)), "sec_label": lambda s: {"반도체·전자": "전자"}.get(s, s)}
exec(code, ns)
# 1) 시세판 카드
idx = pd.to_datetime(["2026-12-04 09:30", "2026-12-04 11:00", "2026-12-04 15:30"])
curve = pd.DataFrame({"반도체·전자": [2.32, 3.10, -6.00], "차·배터리": [0.5, 0.6, 0.7]}, index=idx)
cards = ns["px_flow_cards"](curve, {"반도체·전자": list(range(8)), "차·배터리": [1, 2]}, ["반도체·전자"])
check(cards[0][0] == "전자 8종목 평균" and cards[0][1] == "+2.32% → -6.00%" and cards[0][2] == "09:30→15:30" and cards[0][3] == "down", f"고른 섹터 첫 시각→최신: {cards[0][:3]}")
check(len(cards) == 2 and cards[1][0] == "고점 대비 가장 밀린 섹터" and "전자 +3.10% → -6.00%" == cards[1][1], f"장중 반전: {cards[1][:2] if len(cards) > 1 else ''}")
check(ns["px_flow_cards"](curve, {}, [])[0][0].startswith("전자"), "고른 섹터가 없으면 지금 가장 많이 움직인 섹터")
# 2) 무역 카드
rows = [{"name": "컴퓨터", "cur": 5.1e8, "prev": 1.0e8, "chg": 410.5, "diff": 4.1e8}, {"name": "반도체", "cur": 200e8, "prev": 154.3e8, "chg": 29.6, "diff": 45.72e9},
        {"name": "작은 품목", "cur": 0.09e8, "prev": 0.01e8, "chg": 800.0, "diff": 0.08e8}]
ns.update(get_groups_country=lambda d: {"x": 1}, px_pct=lambda v, n=1: f"{v:+.1f}%")
tc_orig = tc.group_month_rows
tc.group_month_rows = lambda gc, months, i, k: rows
hot = ns["trade_hot_cards"]({"months": ["2026-10", "2026-11"]}, 0)
tc.group_month_rows = tc_orig
check(hot[0][1] == "컴퓨터" and "+410.5%" in hot[0][2], "증가율 1위(전년 1억 달러 미만 작은 품목은 뺌)")
check(hot[1][1] == "반도체" and "+457.2억달러" in hot[1][2], "증가액 1위")
# 3) 공시 줄 누르기
st.session_state.clear()
rs = [{"rcept_no": "1", "report_nm": "a"}, {"rcept_no": "", "report_nm": "번호 없음"}, {"rcept_no": "3", "report_nm": "c"}]
sel = types.SimpleNamespace(selection=types.SimpleNamespace(rows=[2]))
ns["disc_row_pick"](sel, rs, "feed")
check(st.session_state.get("feed_ai_pick") == 1 and st.session_state.get("feed_ai_open"), "누른 줄이 자세히 보기 목록(번호 있는 것만)의 같은 공시로")
st.session_state.clear()
ns["disc_row_pick"](types.SimpleNamespace(selection=types.SimpleNamespace(rows=[])), rs, "feed")
check("feed_ai_pick" not in st.session_state, "안 누르면 그대로")
# 4) 품목 줄 누르기
tb = pd.DataFrame({"순위": [1, 2, ""], "품목": ["84 원자로·보일러", "85 전기기기", "기타"]})
pick = lambda r: ns["trade_picked_code"]((tb, types.SimpleNamespace(selection=types.SimpleNamespace(rows=[r]))))
check(pick(1) == "85" and pick(2) is None and ns["trade_picked_code"](None) is None, "품목 코드(기타·없음은 None)")
# 5) 이름 칸 고정
cfg = ns["pin_labels"](pd.DataFrame({"순위": [1], "국가": ["미국"], "수출": ["1억달러"]}), {"수출": {"alignment": "right"}})
check(cfg["국가"]["pinned"] is True and "순위" not in cfg and cfg["수출"] == {"alignment": "right"}, "앞쪽 이름 칸(국가)만 고정")
cfg2 = ns["pin_labels"](pd.DataFrame({"기간": ["2025"], "매출액": ["1"]}), {"기간": {"width": 95, "pinned": None}})
check(cfg2["기간"]["pinned"] is True and cfg2["기간"]["width"] == 95, "이미 있는 칸 설정에 고정만 더함")
check('highlight=[sec_label(g) for g in mine]' in SRC and "opacity=alt.condition(is_hl" in SRC, "시세판 그래프: 고른 섹터 선 진하게·나머지 연하게")
check('cb_tag("장중 · 지연" if b["intraday"] else "마감")' in SRC, "시세판 기준 시점·상태 꼬리표를 표 바로 위에")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
