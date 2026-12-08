"""신문 지면 기사 목록 수집기 (네이버 뉴스 '신문 보기', 화면 없음). 결과는 'paper' 브랜치에 쌓는다 — 기획 도우미가 읽어 감.

- 파일: paper/YYYY-MM-DD/{oid}.json  {date, oid, paper, collected_at, pages_found, status, items:[{pg, title, url[, posted]}]}
  · 제목이 [사진]으로 시작하는 기사는 뺀다.
  · 목록 페이지에 기사 시각이 보이고 그 날짜가 지면 날짜와 다르면(네이버 재게시·오분류) 기사는 그대로 두고 "posted"에 그 시각을 적는다.
    목록에 시각이 없으면 posted는 비워 둔다(기사 페이지는 열지 않는다 — 요청은 목록 페이지만).
  · status: ok / empty(그날 지면 목록이 비어 있음) / name_mismatch(언론사 번호와 신문명이 다름) / error: …  → ok가 아니면 다음 실행 때 다시 받는다.
- 인덱스: paper/index.json {updated, dates: {날짜: {oid: {status, n, pages, paper, at(받은 시각)[, partial, usual]}}}}
  · 덜 올라옴(partial, 2026.12.08): ok인데 면 수가 지난 4주 같은 요일 평균(usual_pages)의 절반 미만이거나 1면(A1 · 서경 1 · 중앙SUNDAY T1) 기사가 없으면
    신문 json에 partial: true·usual_pages·partial_why, 인덱스에 partial: true·usual을 적는다. 동아가 새벽에 B면만 올리는 날이 있음(11/23, 12/8).
    --partial-only(06:30 실행)는 오늘자 중 partial(또는 ok 아님·아직 없음)인 신문만 다시 받는다. 다시 받아도 그대로면 partial 그대로.
  · 그날 10:00(한국시간) 전에 받은 지면은 덜 올라와 있을 수 있어, ok라도 다음 실행 때 다시 받는다.
- 요청은 언론사·날짜마다 목록 페이지 하나뿐, 간격 0.5~1초.
사용: python paper_data.py --root out [--start 2026-11-01 --end 2026-11-09] [--oids 023,025] [--retry-days 3]
"""
import argparse
import html
import json
import os
import random
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone

import requests

KST = timezone(timedelta(hours=9))
PAPERS = {"023": "조선일보", "025": "중앙일보", "020": "동아일보", "015": "한국경제", "009": "매일경제", "011": "서울경제", "353": "중앙SUNDAY"}
WEEKDAYS = {"025": (0, 1, 2, 3, 4), "353": (5,)}  # 받는 요일(월=0). 중앙일보 토요일자는 네이버에서 매거진 '중앙SUNDAY'(353)로 나뉘어 있다. 적지 않은 곳은 월~토
LIST_URL = "https://media.naver.com/press/{oid}/newspaper?date={ymd}"
ARTICLE_URL = "https://n.news.naver.com/article/{oid}/{aid}"  # 저장용 주소 (열지 않음)
TIME_RE = re.compile(r"(20\d\d)[.\-/](\d{1,2})[.\-/](\d{1,2})\.?\s*(?:\S*\s*)?(\d{1,2}):(\d{2})")  # 목록에 보이는 시각 (예: 2026.11.08. 오후 6:00은 오전/오후 처리)
DONE_AFTER = "10:00"  # 지면 날짜의 이 시각(한국시간) 이후에 받은 ok만 다시 받지 않는다
FRONT_PAGE = {"011": "1", "353": "T1"}  # 1면 표기 (적지 않은 곳은 A1)
USUAL_WEEKS = 4  # 평소 면 수: 지난 4주 같은 요일 평균
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}


def pause():
    time.sleep(random.uniform(0.5, 1.0))


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            res = requests.get(url, headers=UA, timeout=30)
            if res.status_code == 200:
                return res.text
            last = f"HTTP {res.status_code}"
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(3 * (i + 1))
    raise RuntimeError(last or "실패")


def press_name(page_html):
    """'신문 보기' 페이지의 언론사 이름 (없으면 '')"""
    for m in re.finditer(r'press_name[^>]*>\s*([^<]*?)\s*<', page_html):
        if m.group(1).strip():
            return html.unescape(m.group(1).strip())
    return ""


def list_time(item_html):
    """목록 항목 안에 보이는 시각 -> 'YYYY-MM-DD HH:MM' (없으면 None). '오후 6:00' 같은 표기는 24시간으로"""
    text = html.unescape(re.sub(r"<[^>]+>", " ", item_html))
    m = TIME_RE.search(text)
    if not m:
        return None
    y, mo, d, hh, mm = (int(x) for x in m.groups())
    if "오후" in m.group(0) and hh < 12:
        hh += 12
    if "오전" in m.group(0) and hh == 12:
        hh = 0
    return f"{y:04d}-{mo:02d}-{d:02d} {hh:02d}:{mm:02d}"


def parse_list(page_html, oid):
    """'신문 보기' 페이지 -> [{pg, title, url[, time]}] (면 순서대로, [사진] 제외). time은 목록에 시각이 보일 때만"""
    out = []
    for blk in re.split(r'<span class="page_notation">', page_html)[1:]:
        m = re.match(r'\s*<em>([^<]+)</em>', blk)
        if not m:
            continue
        pg = m.group(1).strip()
        for li in re.findall(r"<li[^>]*>(.*?)</li>", blk, re.S):
            a = re.search(rf'article/newspaper/{oid}/(\d+)\?date=\d+', li)
            t = re.search(r"<strong[^>]*>(.*?)</strong>", li, re.S)
            if not a or not t:
                continue
            title = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", t.group(1)))).strip()
            if not title or title.startswith("[사진]"):
                continue
            item = {"pg": pg, "title": title, "url": ARTICLE_URL.format(oid=oid, aid=a.group(1))}
            when = list_time(li)
            if when:
                item["time"] = when
            out.append(item)
    return out


def collect_one(oid, d, fetch=get, now=None, wait=pause):
    """언론사 하나·날짜 하루 -> 저장할 dict"""
    now = now or datetime.now(KST)
    rec = {"date": d.isoformat(), "oid": oid, "paper": PAPERS.get(oid, ""), "collected_at": now.strftime("%Y-%m-%dT%H:%M"),
           "pages_found": 0, "status": "ok", "items": []}
    try:
        page = fetch(LIST_URL.format(oid=oid, ymd=d.strftime("%Y%m%d")))
    except Exception as e:
        rec["status"] = f"error: 목록 {e}"
        return rec
    name = press_name(page)
    if PAPERS.get(oid) and name and name != PAPERS[oid]:
        rec["status"] = f"name_mismatch: {name}"
        return rec
    items = parse_list(page, oid)
    rec["pages_found"] = len({i["pg"] for i in items})
    if not items:
        rec["status"] = "empty"
        return rec
    for it in items:  # 목록에 보이는 시각이 지면 날짜와 다르면 표시만 한다 (없으면 posted 없음)
        t = it.pop("time", None)
        if t and t[:10] != d.isoformat():
            it["posted"] = t
    rec["items"] = items
    return rec


def usual_pages(root, oid, d):
    """지난 USUAL_WEEKS주 같은 요일 같은 신문의 평균 면 수 (ok이고 덜 올라옴이 아닌 날만). 자료가 없으면 None"""
    vals = []
    for w in range(1, USUAL_WEEKS + 1):
        try:
            with open(os.path.join(root, "paper", (d - timedelta(days=7 * w)).isoformat(), f"{oid}.json"), encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            continue
        if old.get("status") == "ok" and not old.get("partial") and old.get("pages_found"):
            vals.append(old["pages_found"])
    return round(sum(vals) / len(vals), 1) if vals else None


def mark_partial(rec, usual):
    """ok인 지면이 덜 올라왔는지 판정해 rec에 적는다 (partial·usual_pages·partial_why). 판정 결과 True/False"""
    for k in ("partial", "partial_why"):
        rec.pop(k, None)
    if usual is not None:
        rec["usual_pages"] = usual
    if rec.get("status") != "ok":
        return False
    why = []
    front = FRONT_PAGE.get(rec["oid"], "A1")
    if not any(i["pg"] == front for i in rec["items"]):
        why.append(f"1면({front}) 없음")
    if usual and rec["pages_found"] < usual / 2:
        why.append(f"면 {rec['pages_found']}개 < 평소 {usual}개의 절반")
    if why:
        rec["partial"], rec["partial_why"] = True, why
    return bool(why)


def load_index(root):
    path = os.path.join(root, "paper", "index.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"dates": {}}


def run(root, days, oids, fetch=get, now=None, wait=pause, partial_only=False):
    """days: 받을 날짜들(일요일은 뺌). 이미 ok인 날은 건너뛴다 -> (새로 받은 수, 실패 수)
    partial_only: 덜 올라옴(partial)·ok 아님·아직 없음인 지면만 다시 받는다 (06:30 실행). 정상인 신문은 건너뜀"""
    index = load_index(root)
    done, bad = 0, 0
    for d in days:
        if d.weekday() == 6:  # 일요일은 신문이 없다
            continue
        for oid in oids:
            if d.weekday() not in WEEKDAYS.get(oid, (0, 1, 2, 3, 4, 5)):
                continue
            prev = (index["dates"].get(d.isoformat()) or {}).get(oid)
            if partial_only:
                if prev and prev.get("status") == "ok" and not prev.get("partial"):
                    continue
            elif prev and prev.get("status") == "ok" and str(prev.get("at", "")) >= f"{d.isoformat()}T{DONE_AFTER}":
                continue  # 그날 오전 10시 이후에 받은 ok만 '완료' (밤·이른 아침엔 지면이 덜 올라와 있을 수 있음)
            wait()
            rec = collect_one(oid, d, fetch, now, wait)
            partial = mark_partial(rec, usual_pages(root, oid, d))
            folder = os.path.join(root, "paper", d.isoformat())
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, f"{oid}.json"), "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False, indent=1)
            index["dates"].setdefault(d.isoformat(), {})[oid] = {"status": rec["status"], "n": len(rec["items"]), "pages": rec["pages_found"], "paper": rec["paper"],
                                                                 "at": rec["collected_at"], **({"partial": True, "usual": rec.get("usual_pages")} if partial else {})}
            done += 1
            bad += rec["status"] != "ok"
            print(f"{d} {oid} {rec['paper']}: {rec['status']} · 기사 {len(rec['items'])}건 · 면 {rec['pages_found']}개"
                  + (f" · 덜 올라옴({', '.join(rec['partial_why'])})" if partial else ""))
    index["dates"] = dict(sorted(index["dates"].items()))
    index["updated"] = (now or datetime.now(KST)).strftime("%Y-%m-%dT%H:%M")
    index["papers"] = PAPERS
    os.makedirs(os.path.join(root, "paper"), exist_ok=True)
    with open(os.path.join(root, "paper", "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    return done, bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="out")
    ap.add_argument("--start", default="")
    ap.add_argument("--end", default="")
    ap.add_argument("--oids", default="")
    ap.add_argument("--partial-only", action="store_true", help="오늘자 중 덜 올라옴(partial)·ok 아님인 신문만 다시 받음 (06:30 실행)")
    ap.add_argument("--retry-days", type=int, default=3, help="날짜를 안 주면: 오늘 + 이 기간 안에서 ok가 아닌 날을 다시 받음")
    args = ap.parse_args()
    today = datetime.now(KST).date()
    oids = [o.strip() for o in args.oids.split(",") if o.strip()] or list(PAPERS)
    if args.partial_only:
        days = [today]
    elif args.start:
        s = date.fromisoformat(args.start)
        e = date.fromisoformat(args.end) if args.end else s
        days = [s + timedelta(days=i) for i in range((e - s).days + 1)]
    else:
        days = [today - timedelta(days=i) for i in range(args.retry_days, -1, -1)]
    done, bad = run(args.root, days, oids, partial_only=args.partial_only)
    print(f"끝: 받은 지면 {done}개, ok 아닌 것 {bad}개")


if __name__ == "__main__":
    sys.exit(main())
