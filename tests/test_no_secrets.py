"""공개 저장소에 비밀값(토큰·API 키·chat id·웹앱 주소·Worker 주소)이 들어가지 않았는지 검사한다.

저장소의 모든 글 파일을 훑어 비밀값처럼 생긴 글자를 찾는다. 걸리면 파일:줄과 '무엇처럼 보이는지'만 보여 주고
값 자체는 앞 6글자만 보여 준다(테스트 출력에도 비밀값이 남지 않게).
가짜 값(테스트용)은 ALLOW에 '파일 이름'과 '정확한 글'로 적어 둔다.
GitHub Actions(secret_scan.yml)가 main에 올라오는 커밋마다 이 테스트를 돌린다.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".streamlit", "pwa"}
TEXT_EXT = {".py", ".js", ".gs", ".md", ".yml", ".yaml", ".json", ".toml", ".txt", ".html", ".css", ".csv", ".cfg", ".ini", ".sh", ""}
MAX_BYTES = 3_000_000

PATTERNS = [
    ("텔레그램 봇 토큰", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_\-]{30,}")),
    ("구글 API 키(Gemini 등)", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("Anthropic API 키", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("GitHub 토큰", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("Apps Script 웹앱 주소", re.compile(r"script\.google(?:usercontent)?\.com/macros/s/[A-Za-z0-9_\-]{20,}")),
    ("Cloudflare Worker 주소", re.compile(r"\b[a-z0-9][a-z0-9\-]*\.[a-z0-9][a-z0-9\-]*\.workers\.dev\b", re.I)),
    ("구글 시트 주소", re.compile(r"docs\.google\.com/spreadsheets/d/[A-Za-z0-9_\-]{30,}")),
    ("텔레그램 그룹 chat id", re.compile(r"(?<![\d.])-100\d{10}(?!\d)")),
    ("chat id 값", re.compile(r"chat_?id['\"]?\s*[:=]\s*['\"]?-?\d{7,}", re.I)),
    ("주소 안 key= 값", re.compile(r"[?&](?:key|apiKey|serviceKey|crtfc_key|auth)=[A-Za-z0-9_\-%+/=]{20,}")),
    ("코드에 적힌 키·토큰", re.compile(r"(?:API_KEY|APIKEY|SECRET|TOKEN|PASSWORD)\w*['\"]?\s*[:=]\s*['\"][A-Za-z0-9_\-+/=%.]{24,}['\"]")),
    ("개인 키 파일", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]
# (파일 이름, 정확한 글) — 테스트용 가짜 값만
ALLOW = {
    ("test_no_secrets.py", None),  # 이 파일의 자기 시험 글
}

fails = []


def check(cond, msg):
    print(("✅ " if cond else "❌ ") + msg)
    if not cond:
        fails.append(msg)


def scan_text(name, text):
    hits = []
    for ln, line in enumerate(text.splitlines(), 1):
        for label, rx in PATTERNS:
            for m in rx.finditer(line):
                if (name, m.group(0)) in ALLOW or (name, None) in ALLOW:
                    continue
                hits.append((ln, label, m.group(0)))
    return hits


def files():
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        if p.suffix.lower() not in TEXT_EXT or p.stat().st_size > MAX_BYTES:
            continue
        yield p


# 1) 검사기 자체가 잡는지 (가짜 값으로)
fake = "\n".join([
    "TELEGRAM = '1234567890:AA" + "B" * 33 + "'",
    "GEMINI_API_KEY = 'AIza" + "x" * 35 + "'",
    "url = 'https://script.google.com/macros/s/" + "A" * 40 + "/exec?key=" + "k" * 24 + "'",
    "w = 'https://abc-def.someone.workers.dev/'",
    "chat_id = -100" + "1" * 10,
])
labels = {h[1] for h in scan_text("fake.py", fake)}
for want in ("텔레그램 봇 토큰", "구글 API 키(Gemini 등)", "Apps Script 웹앱 주소", "Cloudflare Worker 주소", "주소 안 key= 값", "텔레그램 그룹 chat id"):
    check(want in labels, f"검사기가 가짜 {want}를 잡음")
check(not scan_text("fake.py", "KEY = os.environ.get('GEMINI_API_KEY', '')\nsecrets['APPS_SCRIPT_URL']\nworkers.dev 주소는 Secrets에"), "비밀값이 아닌 평범한 글은 통과")

# 2) 저장소 전체
total, bad = 0, []
for p in files():
    try:
        text = p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    total += 1
    for ln, label, val in scan_text(p.name, text):
        bad.append(f"{p.relative_to(ROOT)}:{ln} {label}처럼 보임 ({val[:6]}…)")
for b in bad[:30]:
    print("   " + b)
check(not bad, f"저장소 글 파일 {total}개에 비밀값처럼 보이는 글 없음" + (f" — {len(bad)}곳 걸림" if bad else ""))

# 3) 비밀 파일이 무시 목록에 있는지
gi = (ROOT / ".gitignore").read_text(encoding="utf-8") if (ROOT / ".gitignore").exists() else ""
check(re.search(r"(?m)^\.streamlit/secrets\.toml\s*$|^\.streamlit/\s*$|^secrets\.toml\s*$", gi) is not None, ".gitignore에 .streamlit/secrets.toml이 있음")
check(not (ROOT / ".env").exists() or ".env" in gi, ".env 파일이 있으면 .gitignore에 있음")

print(f"\n{'통과' if not fails else '실패'}: {len(fails)}건")
sys.exit(1 if fails else 0)
