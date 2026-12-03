"""알람 발송: 일부 발송이 실패해도 '보낸 기록'(digest_seen.json)과 받는 사람 설정을 다음 회차로 넘기는지 (워크플로 글 검사)"""
import pathlib as _pl, re, sys
REPO = _pl.Path(__file__).resolve().parents[1]
wf = (REPO / ".github/workflows/news_digest.yml").read_text(encoding="utf-8")
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
check("uses: actions/cache@" not in wf, "작업 성공일 때만 저장하는 actions/cache를 쓰지 않음")
for name in ("digest_seen.json", "digest_prefs.json"):
    check(re.search(r"actions/cache/restore@v\d+\s+with:\s+path: " + re.escape(name), wf), f"{name} 복원")
    check(re.search(r"if: always\(\)[^\n]*\n\s+uses: actions/cache/save@v\d+\s+with:\s+path: " + re.escape(name), wf), f"{name} 저장은 실패가 섞여도(always)")
check(wf.index("보낸 기록 저장") < wf.index("name: 실패 알림"), "저장 뒤에 실패 알림")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
