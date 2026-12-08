"""Cloudflare Worker 정시 작업(TIMED): 지면·브리핑에 더해 월 1회 산업부 수출입 잠정치(1일 12:15·15:15·18:15, 2일 09:15, auto 입력)와
현대차·기아 판매 실적(1~3일 16:30·18:30)을 그 시각에만 실행시키는지 (node로 실행, GitHub 접속 없음)"""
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
const env = { GH_REPO: "o/r", GH_TOKEN: "t", APPS_SCRIPT_URL: "https://script.example/exec" };
async function at(y, mo, da, h, mi) {  // 한국시간
  const calls = [];
  globalThis.fetch = async (u, o) => { const m = String(u).match(/workflows\/([^/]+)\/dispatches/); if (m) calls.push({ file: m[1], inputs: JSON.parse(o.body).inputs || null }); return new Response(null, { status: 204 }); };
  const ps = [];
  await w.scheduled({ scheduledTime: Date.UTC(y, mo - 1, da, h - 9, mi) }, env, { waitUntil: (p) => ps.push(p) });
  await Promise.all(ps);
  return calls.filter((c) => c.file !== "news_digest.yml" && c.file !== "intraday.yml" && c.file !== "collect_data.yml");
}
console.log(JSON.stringify({
  m1_1215: await at(2026, 12, 1, 12, 15), m1_1200: await at(2026, 12, 1, 12, 0), m1_1815: await at(2026, 12, 1, 18, 15),
  m2_0915: await at(2027, 1, 2, 9, 15), m3_0915: await at(2027, 1, 3, 9, 15), m15_1215: await at(2026, 12, 15, 12, 15),
  s1_1630: await at(2026, 12, 1, 16, 30), s3_1830: await at(2027, 1, 3, 18, 30), s4_1630: await at(2027, 1, 4, 16, 30),
  paper: await at(2026, 12, 4, 4, 30), sun_paper: await at(2026, 12, 6, 4, 30), p630: await at(2026, 12, 8, 6, 30), sun_p630: await at(2026, 12, 6, 6, 30),
}));
''', encoding="utf-8")
r = subprocess.run(["node", str(d / "run.mjs")], capture_output=True, text=True, timeout=60)
check(r.returncode == 0, f"worker 실행 {r.stderr[-300:]}")
o = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {}
files = lambda k: [c["file"] for c in o.get(k, [])]
check(o.get("m1_1215") == [{"file": "motie_flash.yml", "inputs": {"auto": "true"}}], "1일 12:15 산업부 잠정치(auto=true)")
check(files("m1_1200") == [], "1일 12:00엔 실행 안 함")
check(files("m1_1815") == ["motie_flash.yml"], "1일 18:15 산업부 잠정치")
check(files("m2_0915") == ["motie_flash.yml"] and files("m3_0915") == [], "2일 09:15만 마지막 시도(3일엔 없음)")
check(files("m15_1215") == [], "15일엔 산업부 잠정치 없음")
check(o.get("s1_1630") == [{"file": "sales_data.yml", "inputs": None}], "1일 16:30 판매 실적(입력 없음)")
check(files("s3_1830") == ["sales_data.yml"] and files("s4_1630") == [], "1~3일만 판매 실적")
check(files("paper") == ["paper_data.yml"] and files("sun_paper") == [], "기존 지면 목록(월~토 04:30) 그대로")
check(o.get("p630") == [{"file": "paper_data.yml", "inputs": {"partial_only": "true"}}] and files("sun_p630") == [], "월~토 06:30 덜 올라온 지면만 다시(partial_only=true), 일요일 없음")
check("partial_only" in (REPO / ".github/workflows/paper_data.yml").read_text(encoding="utf-8"), "paper_data.yml에 partial_only 입력")
wf = (REPO / ".github/workflows/motie_flash.yml").read_text(encoding="utf-8")
check("inputs.auto" in wf and "auto:" in wf, "motie_flash.yml에 auto 입력(정시 실행은 마지막 시도로 치지 않음)")
print(f"\n{'통과' if not fails else '실패'}: {len(fails)}건")
sys.exit(1 if fails else 0)
