/**
 * Cloudflare Worker: 텔레그램 -> (즉시 200 OK) -> 구글 Apps Script
 *
 * 구글 웹앱은 요청에 302를 돌려줘서 텔레그램이 "실패"로 보고 재전송을 미룬다.
 * 이 Worker가 텔레그램에게는 바로 200을 돌려주고, 같은 내용을 뒤에서 Apps Script로 넘긴다.
 *
 * Worker의 '변수 및 보안 암호(Variables and Secrets)'에 넣을 값 (유형: Secret):
 *   TG_SECRET        텔레그램이 보내는 비밀 헤더 값 (영문·숫자·_·- 만, 예: wH9kQ2LmZx7vB4nR). Apps Script 속성 WORKER_SECRET과 같은 값
 *   APPS_SCRIPT_URL  Apps Script 웹앱 주소 + ?key=SECRET  (…/exec?key=…)
 *   GH_TOKEN         (정시 발송용) GitHub 토큰: 이 저장소의 Actions 쓰기 권한만 준 Fine-grained token. 유형: Secret
 *   GH_REPO          (정시 발송용) 저장소 이름 "계정/저장소" (예: brucerue/DART-Joongang). 유형: 텍스트
 *   그리고 Settings -> Triggers -> Cron Triggers 에 Cron expression으로 별-슬래시-15 형태(아래 CRON 상수 참고)를 한 줄 추가. 정각만 쓰던 기존 줄은 지우세요.
 *
 * 정시 발송: 한국시간 평일 8~19시에
 *   - 매시 정각(:00)      -> 통신·단독·공시 전체 발송
 *   - :15, :30, :45       -> '단독'만 확인해서, 단독을 켜 둔 사람에게 새 단독 기사가 있으면 바로 발송
 * GitHub Actions의 '산업 뉴스 텔레그램 발송'을 바로 실행시킨다.
 * (GitHub 자체 예약은 20~30분씩 밀려서, 시각 지키는 일을 여기서 맡는다.)
 * 장중 시세: 같은 15분 틱에서 평일 09:15~16:15(한국시간)에는 '장중 시세 모으기'(intraday.yml)도 실행시킨다.
 * 정해진 시각 작업(TIMED): 지면 목록·지면 본문·아침 브리핑, 월 1회 산업부 수출입 잠정치·현대차·기아 판매 실적도 여기서 정시에 실행시킨다(GitHub 예약이 밀리거나 아예 건너뛰어서, 2026.11~12).
 *   15분 틱에 맞춰 07:40→07:45, 10:40→10:45 등으로 둔다. 각 워크플로의 GitHub 예약은 예비로 남겨 둠(겹쳐 돌아도 같은 결과로 덮어씀).
 */
const SEND_HOURS = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19]; // 한국시간
// Cron Triggers에 넣을 값(UTC 기준, 15분마다):  */15 * * * *
const WORKFLOW_FILE = "news_digest.yml";
// 장중 시세 모으기(intraday.yml)도 여기서 15분마다 실행시킨다: 한국시간 평일 09:15 ~ 16:15 (GitHub 예약은 늦거나 빠져서)
// 야후 5분봉이 15~20분 늦게 나오므로 09:00 회차는 건너뛰고, 16:00·16:15 회차는 마감 뒤 일봉 종가 보정용
const INTRADAY_FILE = "intraday.yml";
const INTRADAY_FROM = 9 * 60 + 15, INTRADAY_TO = 16 * 60 + 15; // 분 단위(한국시간)
// 기사·공시 모아두기(collect_data.yml): 발송 시간(8~19시)에는 발송 작업이 15분마다 같은 수집을 하며 저장하므로, 그 밖의 시간에만 매시 정각에 실행시킨다(주말 포함)
const COLLECT_FILE = "collect_data.yml";
// 정해진 시각(한국시간 "HH:MM", 15분 단위)에 실행할 워크플로. days: 0=일 … 6=토 / dates: 그달 며칠(월 1회 작업) / inputs: 워크플로 입력
const MON_SAT = [1, 2, 3, 4, 5, 6], MON_FRI = [1, 2, 3, 4, 5], EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];
const TIMED = [
  { file: "paper_data.yml", at: ["04:30", "07:45", "10:45"], days: MON_SAT },  // 신문 지면 목록 (첫 수집 + 재시도)
  { file: "paper_data.yml", at: ["06:30"], days: MON_SAT, inputs: { partial_only: "true" } },  // 덜 올라온 신문만 다시 (06:51 아침 브리핑 전, 2026.12.08)
  { file: "paper_body.yml", at: ["05:00", "08:15", "11:15"], days: MON_SAT },  // 지면 기사 본문 (첫 수집 + 재시도)
  { file: "brief_data.yml", at: ["05:30", "06:15"], days: EVERY_DAY },         // 아침 브리핑 자료 (06:15는 06시 수집분 반영)
  { file: "price_history.yml", at: ["09:45", "13:15"], days: MON_FRI },         // KRX 일별 시세 (2026.12.08 GitHub 예약이 건너뛰어 전일 종가가 금요일 것으로 남음)
  // 월 1회 (2026.12.03 옮김 — 한 달에 한 번뿐이라 GitHub 예약이 건너뛰면 그달 자료가 통째로 늦어짐). 이미 받은 달·본 공시는 건너뛰므로 GitHub 예비 예약과 겹쳐도 됨
  { file: "motie_flash.yml", at: ["12:15", "15:15", "18:15"], dates: [1], inputs: { auto: "true" } },  // 산업부 '○월 수출입 동향' (18:15가 그날 마지막)
  { file: "motie_flash.yml", at: ["09:15"], dates: [2], inputs: { auto: "true" } },                    // 다음 날 마지막 시도 (못 받으면 알림)
  { file: "sales_data.yml", at: ["16:30", "18:30"], dates: [1, 2, 3] },                                // 현대차·기아 판매 실적 공시
];

function timedDue(kst) {
  const hm = String(kst.getUTCHours()).padStart(2, "0") + ":" + String(kst.getUTCMinutes()).padStart(2, "0");
  return TIMED.filter((t) => (t.dates ? t.dates.includes(kst.getUTCDate()) : t.days.includes(kst.getUTCDay())) && t.at.includes(hm));
}

function intradayDue(kst) {
  const day = kst.getUTCDay(); // 0=일 … 6=토 (한국시간으로 옮긴 Date라 UTC getter가 한국 요일)
  if (day === 0 || day === 6) return false;
  const m = kst.getUTCHours() * 60 + kst.getUTCMinutes();
  return m >= INTRADAY_FROM && m <= INTRADAY_TO;
}

async function dispatch(env, inputs, file = WORKFLOW_FILE) {
  const url = `https://api.github.com/repos/${env.GH_REPO}/actions/workflows/${file}/dispatches`;
  let last = "";
  for (let i = 0; i < 3; i++) {
    try {
      const r = await fetch(url, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GH_TOKEN}`, Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "news-digest-scheduler", "Content-Type": "application/json",
        },
        body: JSON.stringify(inputs ? { ref: "main", inputs } : { ref: "main" }),
      });
      if (r.status === 204) return true;
      last = `${r.status} ${(await r.text()).slice(0, 200)}`;
    } catch (e) { last = String(e); }
    await new Promise((res) => setTimeout(res, 2000));
  }
  console.error("GitHub 실행 요청 실패: " + last);
  const code = Number(last.slice(0, 3));
  const hint = code === 401 || code === 403 ? "GitHub 토큰(GH_TOKEN)이 만료됐거나 권한이 없어요. 새 토큰을 만들어 GH_TOKEN을 바꿔 주세요."
    : code === 404 ? "저장소 이름(GH_REPO)이나 워크플로 파일 이름을 확인하세요."
    : code === 422 ? "워크플로 설정(입력값)이 맞지 않아요. GitHub의 news_digest.yml이 최신인지 확인하세요."
    : "GitHub에 연결하지 못했어요.";
  await alertAdmin(env, "dispatch", `정시 발송을 시작하지 못했어요 (${last.slice(0, 60)}).\n${hint}`);
  return false;
}

// 관리자(나) 텔레그램으로 오류 알림: 이미 연결된 Apps Script가 대신 보내 준다 (같은 종류는 1시간에 한 번만)
async function alertAdmin(env, kind, text) {
  try {
    await fetch(env.APPS_SCRIPT_URL, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ alert: true, kind, text }), redirect: "manual",
    });
  } catch (e) { console.error("오류 알림 전달 실패: " + e); }
}

// ---- 앱 입구 페이지 (2026.12): 휴대폰 '설치·홈 화면에 추가' 때 Streamlit 기본(빨간 왕관) 대신 우리 이름·'산' 아이콘이 나오게 ----
// 이 Worker 주소(GET)를 열면 앱을 화면 가득 띄운다(?embed=true라 위쪽 Streamlit 툴바도 없음). 주소 뒤 ?sec=… 등은 앱에 그대로 넘긴다.
// 설치하면 그때 주소(예: ?sec=차·배터리,중후장대)가 시작 주소가 되어, 다음에 열 때도 그 섹터로 열린다.
const APP_URL = "https://dartjoongang.streamlit.app";
const APP_NAME = "산업 취재 도우미", APP_SHORT = "산업취재";
const ASSET_BASE = "https://raw.githubusercontent.com/brucerue/DART-Joongang/main/pwa/"; // 아이콘 (공개 저장소 main의 pwa/ 폴더)
const ASSETS = { "/icon-192.png": "icon-192.png", "/icon-512.png": "icon-512.png", "/icon-maskable-512.png": "icon-maskable-512.png",
  "/apple-touch-icon.png": "apple-touch-icon.png", "/favicon.ico": "icon-192.png",
  "/admin-icon-192.png": "admin-icon-192.png", "/admin-icon-512.png": "admin-icon-512.png", "/admin-icon-maskable-512.png": "admin-icon-maskable-512.png",
  "/admin-apple-touch-icon.png": "admin-apple-touch-icon.png" };  // admin-: 관리자 앱(?lab=1)용 남색 '관' 아이콘
const NAVY = "#1f3a68", BG = "#f6f8fb";

function esc(t) { return String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

// 관리자 앱은 주소를 /admin/으로 따로 둔다: 크롬은 같은 범위(scope)의 앱을 하나로 보므로 '/'와 '/admin/'으로 나눠야 둘 다 깔린다(2026.12.02).
// /admin/은 앱에 lab=1을 붙여 열고, 이름 '(관리자)'·'관' 아이콘. 예전 주소 /?lab=1은 /admin/으로 보낸다.
function appQuery(url) {
  const q = new URLSearchParams(url.search);
  q.delete("embed"); q.delete("lab");
  return q;
}

function variant(admin) {
  return admin
    ? { base: "/admin/", name: APP_NAME + " (관리자)", short: "취재(관리)", icon: "/admin-" }
    : { base: "/", name: APP_NAME, short: APP_SHORT, icon: "/" };
}

function entryPage(url, admin) {
  const v = variant(admin), q = appQuery(url), keep = q.toString();
  const inner = new URLSearchParams(q);
  if (admin) inner.set("lab", "1");
  inner.set("embed", "true");
  const src = APP_URL + "/?" + inner.toString();
  return `<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>${esc(v.name)}</title>
<meta name="theme-color" content="${BG}">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="${esc(v.short)}">
<link rel="manifest" href="${v.base}manifest.webmanifest${keep ? "?" + esc(keep) : ""}">
<link rel="icon" href="${v.icon}icon-192.png">
<link rel="apple-touch-icon" href="${v.icon}apple-touch-icon.png">
<style>html,body{margin:0;height:100%;background:${BG}}iframe{border:0;width:100%;height:100%;display:block}</style>
</head><body>
<iframe src="${esc(src)}" title="${esc(v.name)}" allow="clipboard-write" referrerpolicy="no-referrer-when-downgrade"></iframe>
<script>if("serviceWorker" in navigator)navigator.serviceWorker.register("/sw.js").catch(function(){});</script>
</body></html>`;
}

function manifest(url, admin) {
  const v = variant(admin), keep = appQuery(url).toString();
  return JSON.stringify({
    name: v.name, short_name: v.short, lang: "ko", id: v.base,
    start_url: v.base + (keep ? "?" + keep : ""), scope: v.base, display: "standalone",
    background_color: BG, theme_color: BG,
    icons: [
      { src: v.icon + "icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: v.icon + "icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: v.icon + "icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  });
}

const SW = "self.addEventListener('install',function(){self.skipWaiting()});self.addEventListener('fetch',function(){});"; // 설치 조건용(아무것도 저장하지 않음)
const HTML = { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache" };
const MANIFEST = { "Content-Type": "application/manifest+json; charset=utf-8" };

async function serveGet(request) {
  const url = new URL(request.url), path = url.pathname;
  if (ASSETS[path]) {
    const r = await fetch(ASSET_BASE + ASSETS[path], { cf: { cacheTtl: 86400, cacheEverything: true } });
    return new Response(r.body, { status: r.status, headers: { "Content-Type": "image/png", "Cache-Control": "public, max-age=86400" } });
  }
  if (path === "/sw.js") return new Response(SW, { headers: { "Content-Type": "text/javascript; charset=utf-8" } });
  if (path === "/manifest.webmanifest") return new Response(manifest(url, false), { headers: MANIFEST });
  if (path === "/admin/manifest.webmanifest") return new Response(manifest(url, true), { headers: MANIFEST });
  if (path === "/admin") return Response.redirect(url.origin + "/admin/" + url.search, 302);
  if (path === "/admin/") return new Response(entryPage(url, true), { headers: HTML });
  if (path === "/" || path === "/app") {
    if (url.searchParams.get("lab") === "1") {  // 예전 관리자 주소 -> /admin/
      const q = appQuery(url).toString();
      return Response.redirect(url.origin + "/admin/" + (q ? "?" + q : ""), 302);
    }
    return new Response(entryPage(url, false), { headers: HTML });
  }
  return new Response("ok");
}

export default {
  async scheduled(event, env, ctx) {
    const kst = new Date(event.scheduledTime + 9 * 3600 * 1000); // UTC getter로 한국시간을 읽는다
    const hour = kst.getUTCHours();
    for (const t of timedDue(kst)) ctx.waitUntil(dispatch(env, t.inputs || null, t.file)); // 지면 목록·본문·아침 브리핑·월 1회 수집 (정해진 시각)
    if (intradayDue(kst)) ctx.waitUntil(dispatch(env, null, INTRADAY_FILE)); // 장중 시세 모으기 (평일 09:15~16:15)
    if (kst.getUTCMinutes() < 5 && !SEND_HOURS.includes(hour)) ctx.waitUntil(dispatch(env, null, COLLECT_FILE)); // 기사·공시 모아두기 (발송 시간 밖 매시 정각)
    if (!SEND_HOURS.includes(hour)) return;  // 시간 밖은 쉼 (요일은 받는 사람마다 정해요: 기본 월~금, '/요일'로 토·일도 선택)
    const quick = kst.getUTCMinutes() >= 5; // 정각이 아니면 단독만
    ctx.waitUntil(dispatch(env, quick ? { mode: "단독", auto: "true" } : { auto: "true" }));
  },
  async fetch(request, env, ctx) {
    if (request.method === "GET") return serveGet(request); // 앱 입구 페이지·아이콘 (텔레그램은 POST라 아래로)
    if (request.method !== "POST") return new Response("ok");
    if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.TG_SECRET) {
      return new Response("forbidden", { status: 403 });
    }
    const body = await request.text();
    // 텔레그램에는 기다리게 하지 않고, 뒤에서 Apps Script로 넘긴다
    ctx.waitUntil(
      fetch(env.APPS_SCRIPT_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        redirect: "manual",   // Apps Script의 302를 따라가지 않는다(처리는 이미 끝난 뒤)
      }).catch(() => {})
    );
    return new Response("ok");
  },
};
