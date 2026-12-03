"""모아 둔 자료를 읽다 잠깐 실패하면 직전에 읽은 자료로 버티기(lastgood): 성공하면 기억, 실패하면 직전 자료 + 세션마다 한 번 알림,
기억이 없으면 예전처럼 실패(None). 앱의 모든 '모아 둔 자료' 읽기가 이걸 거치는지 (가짜 st, 실서버 접속 없음)"""
import ast, pathlib as _pl, sys, types
from datetime import datetime, timedelta, timezone
SRC = (_pl.Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)

tree = ast.parse(SRC)
code = "\n".join(ast.get_source_segment(SRC, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("_lastgood_store", "lastgood"))
toasts = []
class FakeSt:
    session_state = {}
    @staticmethod
    def cache_resource(show_spinner=False):
        def deco(f):
            box = {}
            return lambda: box.setdefault("v", f())
        return deco
    @staticmethod
    def toast(msg, icon=None):
        toasts.append(msg)
ns = {"st": FakeSt, "datetime": datetime, "KST": timezone(timedelta(hours=9))}
exec(code, ns)
_box = ns["_lastgood_store"]()  # 앱에선 @st.cache_resource로 서버에 하나 (소스 조각엔 장식자가 빠져 직접 고정)
ns["_lastgood_store"] = lambda: _box
check("@st.cache_resource" in SRC.split("def _lastgood_store")[0][-80:], "기억 저장소는 서버 공용(st.cache_resource)")
lastgood = ns["lastgood"]

state = {"fail": False, "v": 1}
def fetch(x=0):
    if state["fail"]:
        raise TimeoutError("raw.githubusercontent 시간 초과")
    return {"v": state["v"] + x}
try:
    lastgood("trade", fetch)
    ok_first = False
except TimeoutError:
    ok_first = True
state["fail"] = True
try:
    lastgood("econ", fetch)
    none_without = False
except TimeoutError:
    none_without = True
check(none_without, "기억이 없으면 예전처럼 실패(화면은 '자료 없음')")
state["fail"] = False
check(lastgood("trade", fetch) == {"v": 1}, "성공하면 그대로 돌려주고 기억")
state["fail"], state["v"] = True, 2
check(lastgood("trade", fetch) == {"v": 1}, "실패하면 직전 자료")
check(len(toasts) == 1 and "읽어 둔 자료" in toasts[0], "직전 자료를 쓰면 알림")
lastgood("trade", fetch)
check(len(toasts) == 1, "같은 세션엔 한 번만 알림")
state["fail"] = False
check(lastgood("trade", fetch) == {"v": 2}, "다시 성공하면 새 자료")
check(lastgood("stored:recent.json", fetch, 10) == {"v": 12}, "인자를 넘겨 읽는 자료(파일 이름별)도 됨")

for name, call in [("econ", "_fetch_econ"), ("kosis", "_fetch_kosis"), ("sales", "_fetch_sales"), ("stored:", "_fetch_stored"),
                   ("prices", "_fetch_prices"), ("intraday", "_fetch_intraday"), ("trade", "_fetch_trade"), ("groups", "_fetch_groups"),
                   ("flash", "_fetch_flash"), ("brief", "_fetch_brief")]:
    check(f'lastgood("{name}"' in SRC and f", {call}" in SRC, f"{call}를 lastgood로 읽음")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
