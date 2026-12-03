"""재무 섹터 합산: 모회사·자회사 연결 중복 찾기 (fin_calc) + 화면이 그것을 쓰는지"""
import pathlib as _pl, sys, ast
REPO = _pl.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import fin_calc as fc
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
check(fc.consol_overlaps(["HD현대", "HD한국조선해양", "HD현대중공업", "한화오션"]) == {"HD한국조선해양": "HD현대", "HD현대중공업": "HD한국조선해양"}, "조선: 겹치는 자회사 둘")
check(fc.consol_overlaps(["HD현대중공업", "HD현대"]) == {"HD현대중공업": "HD현대"}, "중간 회사를 빼도 할아버지 회사가 있으면 중복")
check(fc.consol_overlaps(["현대자동차", "기아", "현대모비스"]) == {}, "지분법 관계사(기아)는 중복 아님")
check(fc.consol_overlaps(["한진칼", "대한항공", "진에어", "에어부산", "제주항공"]) == {"대한항공": "한진칼", "진에어": "대한항공", "에어부산": "대한항공"} or
      fc.consol_overlaps(["한진칼", "대한항공", "진에어", "에어부산", "제주항공"]) == {"대한항공": "한진칼", "진에어": "대한항공", "에어부산": "한진칼"}, "항공: 아시아나를 안 골라도 에어부산은 위 모회사와 겹침")
check(fc.ancestors("x", {"x": "y", "y": "x"}) == ["y"], "순환 표에서도 멈춤")
# app.py 회사 이름이 표와 같은 표기인지 (DART 이름)
src = (REPO / "app.py").read_text(encoding="utf-8")
tree = ast.parse(src)
groups = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "INDUSTRY_GROUPS")
names = {c for v in groups.values() for c in v}
unknown = sorted((set(fc.CONSOL_PARENT) | set(fc.CONSOL_PARENT.values())) - names - {"포스코인터내셔널", "HD현대마린솔루션"})
check(not unknown, f"연결 표의 이름이 섹터 기업 표기와 같음 {unknown}")
for g, v in groups.items():
    ov = fc.consol_overlaps(v)
    if ov:
        print(f"     (참고) {g}: {ov}")
check("fc.consol_overlaps(list(res[\"data\"]))" in src and "exclude=set(overlaps)" in src, "재무 국내 합산 화면이 중복을 빼고 합계")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
