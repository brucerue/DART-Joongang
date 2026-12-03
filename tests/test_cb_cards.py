"""숫자 카드 세 줄 틀(이름+꼬리표 / 값+증감 / 기준)과 꼬리표 — app.py의 cb_cards·cb_tag만 떼어 시험"""
import pathlib as _pl, ast, re, html, sys
src = (_pl.Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
tree = ast.parse(src)
want = {"CB_TAGS", "cb_tag", "cb_cards", "cb_value_em"}
code = [ast.get_source_segment(src, n) for n in tree.body
        if (isinstance(n, ast.FunctionDef) and n.name in want) or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in want)]
ns = {"re": re, "html": html}
exec("\n".join(code), ns)
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
h = ns["cb_cards"]([("수출", "1,216.4억달러", "+100.2% (전년동월比)", None, "잠정", "관세청 잠정치"), ("수입", "730.3억달러", "-3.0% (전년동월比)", None)])
check('<span class="tg prov" title="관세청 잠정치">잠정</span>' in h, "잠정 꼬리표(노랑) + 설명")
check('<div class="d up">+100.2%</div><div class="b">전년동월 대비</div>' in h, "증감 알약엔 숫자만, 괄호는 기준 줄로('比'→' 대비')")
check('<div class="d down">-3.0%</div>' in h and h.count('class="tg') == 1, "하락은 파랑, 꼬리표 없는 카드")
check('class="tg delay"' in ns["cb_tag"]("장중 · 지연") and 'class="tg lab"' in ns["cb_tag"]("시험"), "꼬리표 종류")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
