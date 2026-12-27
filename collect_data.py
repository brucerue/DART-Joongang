"""기사·공시를 미리 모아 두는 수집기: 앱이 빠르게 보여주고, 1년치를 쌓아 '타임라인'에 쓴다.

- GitHub Actions(.github/workflows/collect_data.yml)가 매시간 실행한다.
- 모든 섹터의 통신·단독 기사와 주요 공시를 모아 data/archive.json(1년치)과 data/recent.json(최근 7일)에 쓴다.
- '일반'(단독 표기 없는 기사 전부)은 양이 많아 1년치에는 넣지 않고, 섹터별 파일 data/general/<이름>.json에 최근 3일만 둔다(앱 산업 뉴스 '일반'이 바로 보여 줌).
- 결과 파일은 워크플로가 저장소의 별도 'data' 브랜치에 올린다(앱이 올라간 main 브랜치는 건드리지 않아 앱이 다시 배포되지 않는다).
- 섹터·기업·언론사 같은 데이터는 news_digest.py(→ app.py)를 그대로 써서 알람과 같은 기준으로 모은다.
필요한 환경변수: DART_API_KEY (공시용, 없으면 기사만), NAVER_CLIENT_ID/NAVER_CLIENT_SECRET (선택)
사용: python collect_data.py [--out data] [--days 365] [--modes 통신,단독,일반] [--no-disc] [--dump fresh.json]
  텔레그램 발송(news_digest.yml)이 정해진 회차마다 먼저 이걸 돌려 저장하고(--dump), 같은 결과로 알람을 보낸다(검색을 두 번 하지 않게).
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timedelta

import requests

import gnews_calc as gc
import news_digest as nd

KST = nd.KST
KEEP_DAYS = 365  # 1년
RECENT_DAYS = 7
SECTORS = list(nd.A["NEWS_SECTORS"])  # 산업 뉴스의 모든 섹터 (앱이 저장분을 바로 보여 주므로 빠짐없이)
GENERAL_DAYS = 3  # '일반' 기사 보관 일수 (양이 많아 섹터별 파일에 최근 며칠만)
QUICK_WIRE = "통신빠름"  # --modes에 넣으면 연합뉴스 RSS로 통신을 가볍게 모은다(15·30·45분 회차, 구글 통신 검색 대신)
REPOST_GAP_HOURS = 12  # 단독 기사: 같은 매체의 이보다 오래된 기사와 제목이 같거나(앞부분만 잘린 것 포함) 같으면 다시 올라온 것(사진 페이지 등)으로 보고 뺀다
LOOKBACK_HOURS = 48  # 매시간 돌지만, 실패한 회차가 있어도 메워지도록 이틀 전까지 훑는다
FMT = "%Y-%m-%dT%H:%M"


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def to_row(item, kind, sector):
    return {
        "t": item["title"], "u": item["url"], "p": item["publisher"], "k": kind,
        "d": item["dt"].astimezone(KST).strftime(FMT),
        "s": [sector], "g": list(item.get("tags") or []),
    }


GEMINI_DEFAULT_MODEL = "gemini-3.6-flash"  # app.py의 GEMINI_MODEL 기본값과 같게 (GitHub Secrets/환경변수 GEMINI_MODEL로 바꿀 수 있음)
GEMINI_LITE_MODEL = "gemini-3.5-flash-lite"


GOOGLE_SKIP = "구글 뉴스가 잠시 막혀 건너뜀"
# 시간 예산(초, 수집 시작부터): 발송 전 '기사 모아두기' 단계는 6분 제한이라, 넘기면 저장도 못 하고 발송이 직접 검색해
# 사진 페이지·다시 올라온 [단독]을 거르지 못한 채 알림이 감(2026.12.19 10·16·17시 이투데이 사진 페이지). 늦어지면 일반·외신을 이번 회차엔 줄인다
GENERAL_UNTIL_SEC = 150  # 이 시간이 지나면 남은 섹터의 '일반'은 건너뜀 (다음 정각에 48시간치를 다시 훑음)
GLOBAL_UNTIL_SEC = 200   # 이 시간이 지나면 외신은 이번 회차 건너뜀
GLOBAL_STOP_SEC = 270    # 외신 검색 중 이 시간이 지나면 남은 검색은 시작하지 않음
_T0 = time.time()


def elapsed():
    return time.time() - _T0


GLOBAL_NIGHT_EVERY = 2  # 밤(한국시간 8~19시 밖)에는 외신을 이 시간마다만 모은다 (구글이 밤에 막는 일이 잦아 검색 수를 줄임, 2026.11.28)
BLOCK_ALERT_STREAK = 3  # 실패가 전부 '구글이 막음'이면 이만큼 연달아 막혀야 실패 알림을 보낸다
BLOCK_FILE = "gblock.json"  # 연달아 막힌 회차 수 (data 브랜치)


def global_due(now):
    """이번 회차에 외신을 모을지: 낮(8~19시)은 매시, 밤은 GLOBAL_NIGHT_EVERY시간마다"""
    return 8 <= now.hour <= 19 or now.hour % GLOBAL_NIGHT_EVERY == 0


def google_block_error(msg):
    """실패 한 줄이 '구글이 막음'(503·429·응답 없음 또는 그래서 건너뜀)인지"""
    if msg.startswith("외신 "):
        tail = msg.rsplit(": ", 1)[-1]
        return tail == GOOGLE_SKIP or tail.endswith((" 503", " 429")) or "Timeout" in tail or "Connection" in tail
    if "구글 뉴스" not in msg:
        return False
    return any(w in msg for w in ("잠시 막혀", "503", "429", "timed out", "Timeout", "Connection"))


def block_verdict(errors, limit, out_dir):
    """-> (실패로 끝낼지, 안내 문구). 거의 전부 실패했어도 원인이 모두 구글 막힘이면 BLOCK_ALERT_STREAK회 연속일 때만 실패로.
    연속 횟수는 out_dir/BLOCK_FILE에 적는다(정상 회차엔 0으로)."""
    path = os.path.join(out_dir, BLOCK_FILE)
    streak = int(load_json(path).get("streak", 0) or 0)
    total = bool(errors) and len(errors) >= limit
    blocked = total and all(google_block_error(e) for e in errors)
    streak = streak + 1 if blocked else 0
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"streak": streak}, f)
    if not total:
        return False, ""
    if not blocked:
        return True, "거의 전부 실패 — 실패 알림"
    if streak >= BLOCK_ALERT_STREAK:
        return True, f"구글 뉴스가 {streak}회 연속 막음 — 실패 알림"
    return False, f"구글 뉴스가 막아 이번 회차는 거의 못 모음({streak}회 연속, {BLOCK_ALERT_STREAK}회부터 알림) — 다음 회차가 48시간을 다시 훑어 메움"


def collect_global(out_dir, now, errors, gmap=None):
    """외신을 모아 섹터별 파일(global/·korea/)에 최근 7일 쌓는다. 기업별 = 해외 섹터 기업의 별칭이 제목에 든 기사,
    한국 관련 = 한국 낱말 + 섹터 낱말로 본문까지 찾은 기사. 새 제목은 Gemini로 한글 제목을 붙인다(GEMINI_API_KEY 없으면 건너뜀 — 앱이 볼 때 옮김).
    -> (새로 들어온 건수, 새로 옮긴 제목 수)"""
    from concurrent.futures import ThreadPoolExecutor
    groups = gc.global_sectors(nd.A["OVERSEAS_GROUPS"], nd.A["FOREIGN_ENGLISH"], nd.A["OVERSEAS_NAMES"])
    doms = list(gc.GNEWS_OUTLETS.values())
    jobs = [("global", g, t, c) for g, terms in groups.items() for t in terms for c in gc.domain_chunks(doms)]
    jobs += [("china", sec, core, c) for sec in gc.CHINA_TOPICS for core in gc.china_cores(sec) for c in gc.domain_chunks(doms)]  # 중국 동향 (2026.12.27) — 본문 언급(korea)보다 먼저: 시간이 모자라면 뒤쪽부터 다음 회차로
    jobs += [("korea", sec, core, c) for sec in gc.KOREA_TOPICS for core in gc.korea_cores(sec) for c in gc.domain_chunks(doms)]

    skipped = []

    def one(job):  # (종류, 섹터, 기업 또는 한국 검색식, 언론사 묶음) 하나 — 언론사·섹터 낱말이 많아 나눠 검색
        kind, sec, term, chunk = job
        if elapsed() > GLOBAL_STOP_SEC:  # 시간이 다 됐으면 남은 검색은 다음 회차에 (실패로 치지 않음)
            skipped.append(job)
            return job, None
        core = gc.company_core(term) if kind == "global" else term
        label = f"외신 {sec}/{term if kind == 'global' else ('중국' if kind == 'china' else '한국')}"
        if nd.google_down():  # 구글이 막혀 쉬는 중이면 묻지 않고 건너뜀 (국내 검색과 같은 기록)
            errors.append(f"{label}: {GOOGLE_SKIP}")
            return job, None
        try:
            r = requests.get(gc.GNEWS_URL, params={"q": gc.query(core, 2, chunk), "hl": "en-US", "gl": "US", "ceid": "US:en"},
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
            r.raise_for_status()
            items = gc.parse_rss(r.content, chunk, 2, now, gc.aliases(term) if kind == "global" else None)
        except Exception as e:
            nd.google_note(e)
            code = getattr(getattr(e, "response", None), "status_code", None)
            errors.append(f"{label}: {type(e).__name__}" + (f" {code}" if code else ""))
            return job, None
        nd.google_note(None)
        if kind == "korea":
            items = [i for i in items if not gc.korea_noise(i["title"], i.get("publisher", ""))]
        elif kind == "china":
            items = [i for i in items if not gc.china_noise(i["title"], i.get("publisher", ""))]
        return job, items

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one, jobs))
    if skipped:
        print(f"외신: 시간이 모자라 검색 {len(skipped)}/{len(jobs)}개는 다음 회차에", flush=True)
    if gmap is not None:  # 외신도 구글 뉴스 주소 -> 원문 주소 (국내 다음 순서, GURL_GLOBAL_SEC초까지)
        g_ok, g_fail = resolve_urls([items for _, items in results if items], gmap, now, budget=GURL_GLOBAL_SEC)
        print(f"외신 원문 주소: 새로 {g_ok}건 바꿈, 못 바꿈 {g_fail}건")
    keep_from = (now - timedelta(days=gc.GLOBAL_KEEP_DAYS)).strftime(FMT)
    files = {}  # 파일 경로 -> (kind, 섹터, {주소: 줄})
    noise = {"korea": gc.korea_noise, "china": gc.china_noise}
    for kind, sec in [("global", g) for g in groups] + [("korea", s2) for s2 in gc.KOREA_TOPICS] + [("china", s3) for s3 in gc.CHINA_TOPICS]:
        path = os.path.join(out_dir, gc.file_name(kind, sec))
        files[path] = (kind, sec, {r["u"]: r for r in load_json(path).get("items", [])
                                   if r.get("d", "") >= keep_from and not noise.get(kind, gc.is_junk)(r.get("t", ""), r.get("p", "")) and not gc.is_junk_url(r.get("u"))
                                   and (not r.get("c") or any(gc.title_has(r.get("t", ""), gc.aliases(c)) for c in r["c"]))})  # 규칙이 바뀌면 모아 둔 것도 다시 거름
    if gmap is not None:
        for _, _, st in files.values():
            rekey_store(st, gmap)
    added = 0
    for (kind, sec, term, _), items in results:
        store = files[os.path.join(out_dir, gc.file_name(kind, sec))][2]
        for it in items or []:
            if gc.is_junk_url(it["url"]):  # 원문 주소가 주가·재무표·회사 소개 쪽이면 기사가 아님 (2026.12.27)
                continue
            row = store.get(it["url"])
            if row is None:
                row = {"t": it["title"], "u": it["url"], "p": it["publisher"], "d": it["dt"].astimezone(KST).strftime(FMT), "ko": ""}
                store[it["url"]] = row
                added += 1
            if kind == "global" and term:
                row["c"] = list(dict.fromkeys((row.get("c") or []) + [term]))  # 어느 기업 기사인지 (기업별)
    need = list(dict.fromkeys(r["t"] for _, _, st in files.values() for r in st.values() if not r.get("ko")))
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    ko = gc.gemini_translate(need, key, os.environ.get("GEMINI_MODEL", "").strip() or GEMINI_DEFAULT_MODEL, requests.post) if need and key else {}
    rest = [t for t in need if t not in ko]
    if rest and key:  # 기본 모델이 붐비거나 없으면 가벼운 모델로 한 번 더
        ko.update(gc.gemini_translate(rest, key, GEMINI_LITE_MODEL, requests.post))
    for path, (kind, sec, store) in files.items():
        for r in store.values():
            if not r.get("ko") and ko.get(r["t"]):
                r["ko"] = ko[r["t"]]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        rows = sorted(store.values(), key=lambda r: r["d"], reverse=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"updated": now.strftime(FMT), "kind": kind, "sector": sec, "items": rows}, f, ensure_ascii=False, separators=(",", ":"))
    return added, len(ko)


def title_key(title):
    """다시 올라온 기사 판정용 제목 열쇠: '[단독]' 표시·공백·문장부호를 뺀 글자"""
    t = re.sub(r"^\s*[\[\(【<]?\s*단독\s*[\]\)】>]?\s*", "", title or "")
    return re.sub(r"[\W_]+", "", t).lower()


def repost_index(rows):
    """모아 둔 줄 -> {매체: [(날짜, 제목 열쇠, 주소)]}"""
    idx = {}
    for r in rows:
        k = title_key(r.get("t", ""))
        if r.get("p") and len(k) >= 8:
            idx.setdefault(r["p"], []).append((r.get("d", ""), k, r.get("u")))
    return idx


def is_repost(title, publisher, when, url, idx):
    """같은 매체가 REPOST_GAP_HOURS 넘게 전에 낸 기사와 제목이 같거나, 그 제목의 앞부분만 남은 것이면 True.
    예: 10/23 '[단독] 포스코 노사 대표 오늘 마주 앉는다…넉 달 임금협상 매듭 짓나'의 사진 페이지가 11/10 '[단독] 포스코 노사 대표 오늘 마주'로 다시 잡힘."""
    key = title_key(title)
    if len(key) < 8:
        return False
    limit = (datetime.strptime(when, FMT) - timedelta(hours=REPOST_GAP_HOURS)).strftime(FMT)
    return any(d < limit and u != url and (k == key or k.startswith(key)) for d, k, u in idx.get(publisher, []))


def drop_photo_pages(found, store):
    """찾은 기사(found {(종류, 섹터): [기사]})와 모아 둔 것(store {주소: 줄})에서 사진·화보 페이지 주소를 지운다 -> 지운 건수 (2026.12.06)"""
    n = 0
    for key, items in found.items():
        keep = [i for i in items if not nd.A["is_photo_url"](i.get("url"))]
        n += len(items) - len(keep)
        found[key] = keep
    for u in [u for u in store if nd.A["is_photo_url"](u)]:
        store.pop(u)
        n += 1
    return n


def drop_reposts(store):
    """이미 모아 둔 것 중 최근 7일에 들어온, 다시 올라온 기사를 지운다 -> 지운 건수"""
    idx = repost_index(store.values())
    recent_from = (datetime.now(KST) - timedelta(days=RECENT_DAYS)).strftime(FMT)
    bad = [u for u, r in store.items() if r.get("k") == "단독" and r.get("d", "") >= recent_from
           and is_repost(r.get("t", ""), r.get("p", ""), r["d"], u, idx)]
    for u in bad:
        store.pop(u, None)
    return len(bad)


GURL_FILE = "gurl.json"  # 구글 뉴스 주소 -> 원문 주소 짝 (한 번 바꾼 건 다시 묻지 않게, 최근 GURL_KEEP_DAYS일)
GURL_KEEP_DAYS = 7
GURL_BUDGET_SEC = 60  # 한 회차에 원문 주소 바꾸기에 쓰는 최대 시간 (발송 전 '기사 모아두기'가 6분 안에 끝나야 함)
GURL_FULL_SEC = 30  # 외신까지 모으는 정각 회차의 국내 원문 주소 바꾸기 시간(초). 정각 회차가 6분 제한에 붙어(2026.12.02 17시 6분 13초로 끊김) 줄임 — 못 바꾼 건 다음 15분 회차가 이어서
GURL_GLOBAL_SEC = 25  # 외신에 쓰는 시간(초) — 정각 회차에만 돈다 (45→25, 같은 이유)
GURL_GAP = 0.3  # 구글에 묻는 간격(초)
_GURL_RE = re.compile(r"news\.google\.com/(?:rss/)?articles/([^?/#]+)")


def google_id(url):
    """구글 뉴스 기사 주소 -> 기사 번호(없으면 None)"""
    m = _GURL_RE.search(str(url or ""))
    return m.group(1) if m else None


def decode_google(session, gid):
    """구글 뉴스 기사 번호 -> 언론사 원문 주소 (못 바꾸면 None). 기사 페이지의 서명(data-n-a-sg)·시각(data-n-a-ts)으로
    구글 뉴스 내부 주소(batchexecute)에 물어본다. 2026.11.21 GitHub 서버에서 시험: 최근 단독 30건 모두 성공."""
    r = session.get(f"https://news.google.com/rss/articles/{gid}", timeout=15)
    sg = re.search(r'data-n-a-sg="([^"]+)"', r.text)
    ts = re.search(r'data-n-a-ts="([^"]+)"', r.text)
    if not (sg and ts):
        return None
    inner = ('["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],"X","X",1,[1,1,1],1,1,null,0,0,null,0],'
             f'"{gid}",{ts.group(1)},"{sg.group(1)}"]')
    body = "f.req=" + urllib.parse.quote(json.dumps([[["Fbv4je", inner, None, "generic"]]]))
    r2 = session.post("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=body,
                      headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"}, timeout=15)
    m = re.search(r'\[\\"garturlres\\",\\"(.*?)\\"', r2.text)
    if not m:
        return None
    url = m.group(1)
    for _ in range(3):  # 두 겹으로 이스케이프돼 있다(\\u003d -> \u003d -> =)
        if "\\" not in url:
            break
        try:
            url = json.loads('"' + url.replace('"', '\\"') + '"')  # 한글 주소도 깨지지 않게 JSON 규칙으로 푼다
        except ValueError:
            return None
    return clean_url(url) if url.startswith(("http://", "https://")) and "news.google.com" not in url else None


YNA_MIRROR_RE = re.compile(r"^https?://cb\.yna\.co\.kr/gate/big5/(?:m-)?cn\.yna\.co\.kr/view/([A-Z]{3}\d{8,})\S*$")  # 구글 뉴스가 새 시각으로 다시 올림
YNA_ID_RE = re.compile(r"yna\.co\.kr/view/[A-Z]{3}(20\d{6})")  # 연합뉴스 기사 번호 앞 8자리 = 기사를 만든 날
YNA_STALE_DAYS = 7  # 기사 번호의 날짜보다 이만큼 넘게 늦은 시각으로 잡힌 연합 기사는 옛 기사가 다시 올라온 것
# (2 -> 7, 2026.12.27: 주말 기획 기사는 며칠 전 번호로 미리 써 두고 내보냄 — 24일 번호 '철강업계, 저성장 속 생존경쟁'이 27일 06:35 송고됐는데 빠졌음.
#  다시 올라온 옛 기사는 보통 몇 주~몇 달 전 것: 12/1→12/21, 11/7→12/19, 7월→12/19)


def yna_stale(url, when):
    """연합뉴스 주소의 기사 번호 날짜가 잡힌 시각(when 'YYYY-MM-DDTHH:MM' 또는 datetime)보다 YNA_STALE_DAYS일 넘게 앞서면 True"""
    m = YNA_ID_RE.search(str(url or ""))
    if not m:
        return False
    try:
        made = datetime.strptime(m.group(1), "%Y%m%d").date()
        seen = (when.astimezone(KST) if hasattr(when, "astimezone") else datetime.strptime(str(when)[:10], "%Y-%m-%d")).date()
    except ValueError:
        return False
    return (seen - made).days >= YNA_STALE_DAYS


def drop_stale_yna(found, store):
    """찾은 기사와 모아 둔 것에서 옛 연합 기사(중국어판 사본 등이 새 시각으로 다시 올라온 것)를 지운다 -> 지운 건수 (2026.12.21: 12/1 기사가 12/21 07:00 통신으로)"""
    n = 0
    for key, items in found.items():
        keep = [i for i in items if i.get("rss") or not yna_stale(i.get("url"), i["dt"])]  # 연합 RSS는 송고 시각이 정확하니 거르지 않음
        n += len(items) - len(keep)
        found[key] = keep
    for u in [u for u, r in store.items() if yna_stale(u, r.get("d", ""))]:
        store.pop(u)
        n += 1
    return n


def clean_url(url):
    """원문 주소 다듬기: 모바일 AMP 주소를 보통 주소로 (같은 기사가 /view/와 /amp/view/ 두 줄로 쌓이지 않게)"""
    url = re.sub(r"(?<=[a-z])/amp(?=/)", "", url, count=1)  # yna.co.kr/amp/view/… -> yna.co.kr/view/…
    url = re.sub(r"/amp/?$", "", url)
    url = YNA_MIRROR_RE.sub(r"https://www.yna.co.kr/view/\1", url)  # 연합뉴스 중국어판 게이트웨이 사본 -> 본래 기사 주소 (2026.12.21)
    url = re.sub(r"^(https?://(?:www\.|m\.)?yna\.co\.kr/view/[A-Z]{3}\d{8,})\?\S*$", r"\1", url)  # 연합 기사 주소 뒤 ?section=… 꼬리 떼기 (RSS 주소와 같은 기사가 두 줄로 쌓이지 않게, 2026.12.27)
    url = re.sub(r"([?&])(amp|outputType=amp)(&|$)", lambda m: m.group(1) if m.group(3) else "", url).rstrip("?&")
    return url


def resolve_urls(item_lists, gmap, now, session=None, budget=GURL_BUDGET_SEC, gap=GURL_GAP, decoder=decode_google):
    """기사 목록들(앞쪽이 먼저: 단독 -> 통신 -> 일반)의 구글 뉴스 주소를 원문 주소로 바꾼다(제자리에서). 처음 보는 기사만 구글에 묻고
    (budget초까지), 답은 gmap{기사번호: [원문 주소, 날짜]}에 적어 둔다. 못 바꾼 기사는 구글 주소 그대로. -> (새로 바꾼 수, 못 바꾼 수)"""
    session = session or requests.Session()
    session.headers.setdefault("User-Agent", "Mozilla/5.0")
    todo = []
    for items in item_lists:
        for it in items:
            gid = google_id(it.get("url"))
            if gid and gid not in gmap and gid not in todo:
                todo.append(gid)
    start, ok, fail, streak = time.time(), 0, 0, 0
    for gid in todo:
        if time.time() - start > budget or streak >= 3:  # 시간이 다 됐거나 연달아 막히면 다음 회차에
            break
        try:
            got = decoder(session, gid)
        except Exception:
            got = None
        if got:
            gmap[gid] = [got, now.strftime("%Y-%m-%d")]
            ok, streak = ok + 1, 0
        else:
            fail, streak = fail + 1, streak + 1
        time.sleep(gap)
    for items in item_lists:
        for it in items:
            gid = google_id(it.get("url"))
            if gid in gmap:
                it["url"] = clean_url(gmap[gid][0])
    return ok, fail


def rekey_store(store, gmap):
    """모아 둔 줄(store: {주소: 줄}) 중 구글 주소인데 원문 주소를 알게 된 것은 원문 주소로 옮긴다(같은 기사가 이미 있으면 섹터·꼬리표를 합침) -> 옮긴 수"""
    n = 0
    for u in list(store):
        gid = google_id(u)
        if gid not in gmap:
            continue
        new = gmap[gid][0]
        r = store.pop(u)
        r["u"] = new
        cur = store.get(new)
        if cur is None:
            store[new] = r
        else:
            for k in ("s", "g", "c"):  # 섹터·꼬리표·(외신) 기업을 합친다
                if r.get(k):
                    cur[k] = list(dict.fromkeys((cur.get(k) or []) + r[k]))
        n += 1
    return n


STALE_FIRST_SEEN_HOURS = 24  # 처음 보는 기사인데 구글 날짜가 이보다 오래됐으면 구글 날짜가 틀린 것(연합이 미리 써 둔 기사 등)으로 보고 처음 찾은 시각을 쓴다


def fix_stale_dates(items, known, now, hours=STALE_FIRST_SEEN_HOURS):
    """처음 보는 기사(known에 주소가 없음)인데 날짜가 hours시간보다 오래됐으면 날짜를 지금(처음 찾은 시각)으로 바꾼다(제자리에서) -> 바꾼 수.
    2026.11.22: 연합뉴스 '차세대 원전 SMR…'(11/22 07:33 송고)을 구글이 기사 번호를 만든 11/20 16:00으로 알려 줘 '오늘'·오늘의 현황에서 빠졌음.
    한두 회차 놓친 기사(몇 시간 전)는 그대로 둔다."""
    n = 0
    for it in items:
        if it.get("url") in known:
            continue
        dt = it.get("dt")
        if dt is not None and dt < now - timedelta(hours=hours):
            it["dt"] = now
            n += 1
    return n


def general_file(sector):
    """섹터의 '일반' 기사 파일 이름 (한글·중간점 없는 이름: 앱의 general_file과 같은 규칙)"""
    return "general/" + hashlib.md5(sector.encode("utf-8")).hexdigest()[:10] + ".json"


def merge(store, rows):
    """store: {url: row}. 같은 기사가 여러 섹터에 걸리면 섹터·꼬리표를 합친다. 새로 들어온 건수를 돌려준다."""
    added = 0
    for r in rows:
        cur = store.get(r["u"])
        if cur is None:
            store[r["u"]] = r
            added += 1
        else:
            cur["s"] = list(dict.fromkeys(cur["s"] + r["s"]))
            cur["g"] = list(dict.fromkeys(cur["g"] + r["g"]))
    return added


def disclosure_rows(feed, sector):
    out = []
    for it in nd.disclosure_items(feed, sector, use_skip=False):
        no = it["key"]
        try:
            when = datetime.strptime(no[:8], "%Y%m%d").replace(tzinfo=KST)
        except ValueError:
            continue
        corp = it["title"].split("]")[0].lstrip("[")
        out.append({"t": it["title"], "u": it["url"], "p": "DART", "k": "공시", "d": when.strftime(FMT),
                    "s": [sector], "g": [corp] if corp else []})
    return out


def write_dump(path, dump):
    """이번 회차에 찾은 기사(종류|섹터 -> 기사들)를 발송용 파일에 쓴다"""
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({k: [dict(i, dt=i["dt"].isoformat() if hasattr(i["dt"], "isoformat") else i["dt"]) for i in v] for k, v in dump.items()}, f, ensure_ascii=False)


def main():
    global _T0
    _T0 = time.time()
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--days", type=int, default=KEEP_DAYS)
    ap.add_argument("--modes", default="통신,단독,일반,외신", help="모을 기사 종류(쉼표). 15분 회차는 단독만")
    ap.add_argument("--no-disc", action="store_true", help="공시는 건너뜀 (15분 회차)")
    ap.add_argument("--dump", default="", help="이번에 찾은 기사를 (종류|섹터)별로 이 파일에 써 둔다 — 텔레그램 발송이 다시 검색하지 않고 쓴다")
    args = ap.parse_args()
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    dump = {}
    now = datetime.now(KST)
    cutoff = now - timedelta(hours=LOOKBACK_HOURS)
    os.makedirs(args.out, exist_ok=True)
    path = os.path.join(args.out, "archive.json")
    store = {r["u"]: r for r in load_json(path).get("items", [])}
    before = len(store)

    errors, added = [], 0
    removed = drop_reposts(store)
    idx = repost_index(store.values())
    found = {}  # (종류, 섹터) -> 기사들
    for sector in SECTORS:
        for mode in [m for m in ("통신", "단독") if m in modes]:
            try:
                items = nd.collect(mode, sector, cutoff)
            except Exception as e:  # 한 곳이 실패해도 나머지는 계속 (발송은 이 칸만 직접 검색한다)
                errors.append(f"{sector}/{mode}: {e}")
                continue
            if mode == "단독":  # 통신은 같은 제목이 날마다 새로 나오기도 해서([인사]·[그래픽] 등) 단독만
                items = [i for i in items if not is_repost(i["title"], i.get("publisher", ""), i["dt"].astimezone(KST).strftime(FMT), i["url"], idx)]
            found[(mode, sector)] = items
        if QUICK_WIRE in modes and "통신" not in modes:  # 15·30·45분: 연합뉴스 RSS로 통신을 가볍게 (2026.12.07)
            try:
                found[("통신", sector)] = nd.wire_quick(sector, cutoff)
            except Exception as e:
                errors.append(f"{sector}/통신(RSS): {e}")
    print(f"[{elapsed():.0f}초] 통신·단독 검색 끝", flush=True)
    general_skip = []
    for sector in (SECTORS if "일반" in modes else []):
        if elapsed() > GENERAL_UNTIL_SEC:  # 늦어지면 남은 섹터의 일반은 이번 회차 건너뜀 (발송은 그 칸만 직접 검색)
            general_skip.append(sector)
            continue
        try:
            found[("일반", sector)] = nd.collect("일반", sector, cutoff)
        except Exception as e:
            errors.append(f"{sector}/일반: {e}")
    if general_skip:
        print(f"[{elapsed():.0f}초] 시간이 모자라 일반 {len(general_skip)}개 섹터는 이번 회차 건너뜀", flush=True)
    # 구글 뉴스 주소 -> 원문 주소 (단독 먼저). 못 바꾼 건 구글 주소 그대로, 다음 회차에 다시
    gpath_map = os.path.join(args.out, GURL_FILE)
    gmap = {k: [clean_url(v[0]), v[1]] for k, v in load_json(gpath_map).items() if isinstance(v, list) and len(v) == 2
            and v[1] >= (now - timedelta(days=GURL_KEEP_DAYS)).strftime("%Y-%m-%d")}
    for u in [u for u in store if clean_url(u) != u and "news.google.com" not in u]:  # 예전에 AMP 주소로 저장된 줄도 보통 주소로 합침
        r = store.pop(u)
        r["u"] = clean_url(u)
        cur = store.get(r["u"])
        if cur is None:
            store[r["u"]] = r
        else:
            for k in ("s", "g"):
                cur[k] = list(dict.fromkeys((cur.get(k) or []) + (r.get(k) or [])))
    order = [v for (m, _), v in found.items() if m == "단독"] + [v for (m, _), v in found.items() if m == "통신"] + [v for (m, _), v in found.items() if m == "일반"]
    g_ok, g_fail = resolve_urls(order, gmap, now, budget=GURL_FULL_SEC if ("외신" in modes and global_due(now)) else GURL_BUDGET_SEC)
    moved = rekey_store(store, gmap)
    for items in found.values():  # RSS 등에서 바로 온 원문 주소도 같은 규칙으로 다듬기 (연합 ?section= 꼬리 등, 2026.12.27)
        for it in items:
            if "news.google.com" not in str(it.get("url", "")):
                it["url"] = clean_url(it["url"])
    photo = drop_photo_pages(found, store)  # 원문 주소가 사진 페이지면 기사가 아님(옛 [단독] 사진 페이지가 새 시각으로 다시 올라온 것) — 알림·저장 모두 뺌
    old_yna = drop_stale_yna(found, store)  # 옛 연합 기사(중국어판 사본)가 새 시각으로 다시 올라온 것 — 알림·저장 모두 뺌
    if old_yna:
        print(f"옛 연합 기사 {old_yna}건 뺌", flush=True)
    print(f"원문 주소: 새로 {g_ok}건 바꿈, 못 바꿈 {g_fail}건, 모아 둔 것 {moved}건 옮김, 기억 {len(gmap)}건, 사진 페이지 {photo}건 뺌")
    stale = 0
    for (mode, sector), items in found.items():
        if mode == "일반":
            continue
        stale += fix_stale_dates(items, store, now)
        dump[f"{mode}|{sector}"] = items  # 텔레그램 발송도 이걸 쓰므로 다시 올라온 기사는 알림도 안 감
        added += merge(store, [to_row(i, mode, sector) for i in items])
    write_dump(args.dump, dump)  # 통신·단독은 여기서 먼저 써 둔다 — 뒤(일반·외신)에서 시간 제한에 걸려도 발송은 거른 결과를 씀
    print(f"[{elapsed():.0f}초] 원문 주소·사진 거르기 끝", flush=True)
    general_from = (now - timedelta(days=GENERAL_DAYS)).strftime(FMT)
    general_n = 0
    for sector in (SECTORS if "일반" in modes else []):  # '일반'은 섹터별 파일에 최근 GENERAL_DAYS일만
        gpath = os.path.join(args.out, general_file(sector))
        gstore = {r["u"]: r for r in load_json(gpath).get("items", []) if r.get("d", "") >= general_from}
        rekey_store(gstore, gmap)
        for u in [u for u in gstore if nd.A["is_photo_url"](u) or yna_stale(clean_url(u), gstore[u].get("d", ""))]:
            gstore.pop(u)
        for u in [u for u in gstore if clean_url(u) != u and "news.google.com" not in u]:  # 연합 중국어판 사본 주소 등은 본래 주소로
            r = gstore.pop(u)
            r["u"] = clean_url(u)
            gstore.setdefault(r["u"], r)
        items = found.get(("일반", sector))
        if items is not None:
            stale += fix_stale_dates(items, gstore, now)
            dump[f"일반|{sector}"] = items
            general_n += merge(gstore, [to_row(i, "일반", sector) for i in items])
        os.makedirs(os.path.dirname(gpath), exist_ok=True)
        grows = sorted((r for r in gstore.values() if r["d"] >= general_from), key=lambda r: r["d"], reverse=True)
        with open(gpath, "w", encoding="utf-8") as f:
            json.dump({"updated": now.strftime(FMT), "sector": sector, "items": grows}, f, ensure_ascii=False, separators=(",", ":"))
    if "외신" in modes and elapsed() > GLOBAL_UNTIL_SEC:
        modes = [m for m in modes if m != "외신"]
        print(f"[{elapsed():.0f}초] 시간이 모자라 외신은 이번 회차 건너뜀", flush=True)
    if "외신" in modes and not global_due(now):
        modes = [m for m in modes if m != "외신"]
        print(f"외신: 밤에는 {GLOBAL_NIGHT_EVERY}시간마다만 모아 이번 회차는 건너뜀")
    if "외신" in modes:
        g_added, g_ko = collect_global(args.out, now, errors, gmap)
        print(f"외신: 새로 {g_added}건, 한글 제목 {g_ko}건")
    with open(gpath_map, "w", encoding="utf-8") as f:  # 바꾼 주소 짝 저장 (국내·외신)
        json.dump(gmap, f, ensure_ascii=False, separators=(",", ":"))
    if args.no_disc:
        pass
    elif os.environ.get("DART_API_KEY", "").strip():
        try:
            feed = nd.fetch_dart_feed(now, wide=True)
            for sector in SECTORS:
                added += merge(store, disclosure_rows(feed, sector))
        except Exception as e:
            errors.append(f"공시: {e}")
    else:
        print("DART_API_KEY가 없어 공시는 건너뜀", file=sys.stderr)

    keep_from = (now - timedelta(days=args.days)).strftime(FMT)
    rows = sorted((r for r in store.values() if r["d"] >= keep_from), key=lambda r: r["d"], reverse=True)
    stamp = now.strftime(FMT)
    recent_from = (now - timedelta(days=RECENT_DAYS)).strftime(FMT)
    wire_ok = any(m == "통신" for (m, _) in found)  # 이번 회차에 통신을 모았으면(정각 구글 또는 15분 RSS) 통신 갱신 시각도 지금으로
    wire_stamp = stamp if wire_ok else load_json(os.path.join(args.out, "recent.json")).get("wire_updated", "")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"updated": stamp, "wire_updated": wire_stamp, "items": rows}, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(args.out, "recent.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": stamp, "wire_updated": wire_stamp, "items": [r for r in rows if r["d"] >= recent_from]}, f, ensure_ascii=False, separators=(",", ":"))
    write_dump(args.dump, dump)
    print(f"[{elapsed():.0f}초] 저장 끝", flush=True)
    print(f"구글 날짜가 하루 넘게 지난 새 기사 {stale}건은 처음 찾은 시각으로")
    print(f"수집 완료: 다시 올라온 기사 {removed}건 지움, 새로 {added}건, 보관 {len(rows)}건(이전 {before}건), 일반 새로 {general_n}건, 실패 {len(errors)}곳")
    for e in errors:
        print("  실패:", e, file=sys.stderr)
    fail, note = block_verdict(errors, len(SECTORS) * len([m for m in modes if m != "외신"]) + (182 if "외신" in modes else 0), args.out)
    if note:
        print(note)
    if fail:  # 거의 전부 실패했으면 오류로 끝내 알림이 가게 한다 (구글 막힘만이면 연속일 때만)
        sys.exit(1)


if __name__ == "__main__":
    main()
