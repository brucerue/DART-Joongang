"""Cloudflare Worker 앱 입구 페이지: GET이면 앱을 화면 가득(embed) 띄우는 페이지·설치 정보(이름·'산' 아이콘)·아이콘을 주고,
주소 뒤 ?sec=…는 앱과 설치 시작 주소에 그대로 넘긴다. 텔레그램(POST)은 예전처럼 비밀 헤더를 확인한다 (node로 실행, 실서버 접속 없음)"""
import pathlib, subprocess, sys, json, shutil, tempfile
REPO = pathlib.Path(__file__).resolve().parents[1]
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
if not shutil.which("node"):
    print("node가 없어 건너뜀"); sys.exit(0)
d = pathlib.Path(tempfile.mkdtemp())
shutil.copy(REPO / "apps_script" / "worker.js", d / "worker.mjs")
(d / "run.mjs").write_text(r'''
import w from "./worker.mjs";
const fetched = [];
globalThis.fetch = async (u, o) => { fetched.push(String(u)); return new Response("PNG", { status: 200 }); };
const ctx = { waitUntil() {} };
const env = { TG_SECRET: "s", APPS_SCRIPT_URL: "https://script.example/exec" };
const get = async (p) => { const r = await w.fetch(new Request("https://x.workers.dev" + p), env, ctx); return { status: r.status, type: r.headers.get("Content-Type"), body: await r.text() }; };
const out = {
  page: await get("/?sec=" + encodeURIComponent("차·배터리,중후장대")),
  plain: await get("/"),
  man: await get("/manifest.webmanifest?sec=" + encodeURIComponent("차·배터리")),
  icon: await get("/icon-512.png"),
  lab: await get("/admin/manifest.webmanifest"),
  labpage: await get("/admin/"),
  oldlab: (await w.fetch(new Request("https://x.workers.dev/?lab=1&sec=" + encodeURIComponent("항공")), env, ctx)).headers.get("Location"),
  sw: await get("/sw.js"),
  post_bad: (await w.fetch(new Request("https://x.workers.dev/", { method: "POST", body: "{}" }), env, ctx)).status,
  post_ok: (await w.fetch(new Request("https://x.workers.dev/", { method: "POST", body: "{}", headers: { "X-Telegram-Bot-Api-Secret-Token": "s" } }), env, ctx)).status,
  fetched,
};
console.log(JSON.stringify(out));
''', encoding="utf-8")
r = subprocess.run(["node", str(d / "run.mjs")], capture_output=True, text=True, timeout=60)
check(r.returncode == 0, f"worker 실행 {r.stderr[-300:]}")
o = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {}
page = o.get("page", {}).get("body", "")
check("<title>산업 취재 도우미</title>" in page and "text/html" in (o.get("page", {}).get("type") or ""), "입구 페이지 제목")
check("dartjoongang.streamlit.app/?sec=" in page and "embed=true" in page, "앱을 embed로 띄우고 sec를 넘김")
check('rel="manifest" href="/manifest.webmanifest?sec=' in page and 'rel="manifest" href="/manifest.webmanifest"' in o.get("plain", {}).get("body", ""), "설치 정보에 sec를 넘김(없으면 그냥)")
m = json.loads(o.get("man", {}).get("body", "{}") or "{}")
check(m.get("name") == "산업 취재 도우미" and m.get("display") == "standalone" and m.get("start_url", "").startswith("/?sec="), f"설치 정보: 이름·화면 가득·시작 주소 {m.get('start_url')}")
sizes = {(i["sizes"], i.get("purpose")) for i in m.get("icons", [])}
check({("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= sizes, "아이콘 192·512·maskable")
check(o.get("icon", {}).get("type") == "image/png" and any("raw.githubusercontent.com/brucerue/DART-Joongang/main/pwa/icon-512.png" in u for u in o.get("fetched", [])), "아이콘은 공개 저장소 pwa/에서")
check(o.get("sw", {}).get("status") == 200, "서비스 워커")
lm = json.loads(o.get("lab", {}).get("body", "{}") or "{}")
check(lm.get("name") == "산업 취재 도우미 (관리자)" and lm.get("scope") == "/admin/" and lm.get("id") == "/admin/" and lm.get("start_url") == "/admin/"
      and m.get("scope") == "/" and m.get("id") == "/", f"관리자 앱은 /admin/ 범위라 일반 앱과 따로 깔림 {lm.get('name')} {lm.get('scope')}")
check(all(i["src"].startswith("/admin-icon") for i in lm.get("icons", [])) and 'href="/admin-apple-touch-icon.png"' in o.get("labpage", {}).get("body", ""), "관리자 앱은 '관' 아이콘")
lp = o.get("labpage", {}).get("body", "")
check("lab=1" in lp and "embed=true" in lp and "(관리자)</title>" in lp and 'href="/admin/manifest.webmanifest"' in lp, "관리자 입구 페이지는 앱에 lab=1을 넘김")
check((o.get("oldlab") or "").endswith("/admin/?sec=%ED%95%AD%EA%B3%B5"), f"예전 주소 /?lab=1은 /admin/으로 {o.get('oldlab')}")
check(o.get("post_bad") == 403 and o.get("post_ok") == 200, "텔레그램(POST)은 예전처럼 비밀 헤더 확인")
for f in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png", "admin-icon-192.png", "admin-icon-512.png", "admin-icon-maskable-512.png", "admin-apple-touch-icon.png"):
    check((REPO / "pwa" / f).exists(), f"pwa/{f} 있음")
print("실패:", fails) if fails else print("모두 통과")
sys.exit(1 if fails else 0)
