"""한국은행 ECOS 경제 지표를 모아 'econ' 브랜치(econ.json)에 저장한다. 앱 오늘의 현황 '시장 한 줄'·업종 지표가 읽는다(화면은 app.py).

- 환율(원/달러·엔·유로·위안, 일별), 기준금리, ECOS 100대 지표(KeyStatisticList)
- 처음엔 통계표 코드를 확실히 하려고 후보 통계표·항목 목록(catalog.json)도 함께 저장한다(업종별 BSI·생산자물가·수출입물가 코드 확인용).
필요한 환경변수: ECOS_API_KEY (GitHub Secrets). 로그엔 건수만 남긴다(키는 출력하지 않음).
사용: python econ_data.py --out out_dir
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

KST = timezone(timedelta(hours=9))
BASE = "https://ecos.bok.or.kr/api"
FX_TABLE = "731Y001"  # 주요국 통화의 대원화환율 (일별)
FX_ITEMS = {"0000001": "원/달러", "0000002": "원/100엔", "0000003": "원/유로", "0000053": "원/위안"}
RATE_TABLE, RATE_ITEM = "722Y001", "0101000"  # 한국은행 기준금리
FX_DAYS = 400
# 코드 확인용: 이름에 이 낱말이 든 통계표와 그 항목을 catalog.json에 적어 둔다
CATALOG_WORDS = ("대원화환율", "기준금리", "생산자물가지수", "수출물가지수", "수입물가지수", "기업경기실사지수")


def call(key, service, *parts, start=1, end=1000, session=None):
    """ECOS API 한 번 -> row 목록 (자료 없음은 빈 목록, 그 밖의 오류는 RuntimeError)"""
    url = "/".join([BASE, service, key, "json", "kr", str(start), str(end)] + [str(p) for p in parts])
    s = session or requests
    for attempt in range(3):
        try:
            r = s.get(url, timeout=30)
            r.raise_for_status()
            js = r.json()
            break
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    if service in js:
        return js[service].get("row") or []
    res = js.get("RESULT") or {}
    if str(res.get("CODE", "")).startswith("INFO-200"):  # 해당하는 데이터가 없음
        return []
    raise RuntimeError(f"{service}: {res.get('CODE')} {res.get('MESSAGE')}")


def series(key, table, cycle, start, end, item, session=None):
    """한 항목의 시계열 -> [[시점, 값], ...] (값이 숫자가 아니면 뺌)"""
    rows = call(key, "StatisticSearch", table, cycle, start, end, item, start=1, end=5000, session=session)
    out = []
    for r in rows:
        try:
            out.append([r["TIME"], float(str(r["DATA_VALUE"]).replace(",", ""))])
        except (KeyError, ValueError):
            continue
    return out


def build_catalog(key, session=None):
    tables = call(key, "StatisticTableList", start=1, end=10000, session=session)
    hit = [{"code": t.get("STAT_CODE"), "name": t.get("STAT_NAME"), "cycle": t.get("CYCLE"), "srch": t.get("SRCH_YN")}
           for t in tables if any(w in str(t.get("STAT_NAME", "")) for w in CATALOG_WORDS)]
    for t in hit:
        if t["srch"] != "Y":
            continue
        try:
            items = call(key, "StatisticItemList", t["code"], start=1, end=2000, session=session)
        except Exception as e:  # 한 표가 실패해도 나머지는 계속
            t["error"] = type(e).__name__
            continue
        t["items"] = [{"grp": i.get("GRP_NAME"), "code": i.get("ITEM_CODE"), "name": i.get("ITEM_NAME"), "parent": i.get("P_ITEM_CODE"),
                       "cycle": i.get("CYCLE"), "start": i.get("START_TIME"), "end": i.get("END_TIME"), "unit": i.get("UNIT_NAME")} for i in items]
    return {"tables_total": len(tables), "tables": hit}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="econ_out")
    args = ap.parse_args()
    key = os.environ.get("ECOS_API_KEY", "").strip()
    if not key:
        sys.exit("ECOS_API_KEY가 없어요")
    os.makedirs(args.out, exist_ok=True)
    now = datetime.now(KST)
    s = requests.Session()
    data, notes = {"updated": now.strftime("%Y-%m-%dT%H:%M"), "fx": {}, "rate": [], "key_stats": []}, []
    d0, d1 = (now - timedelta(days=FX_DAYS)).strftime("%Y%m%d"), now.strftime("%Y%m%d")
    for code, name in FX_ITEMS.items():
        try:
            data["fx"][name] = series(key, FX_TABLE, "D", d0, d1, code, s)
        except Exception as e:
            notes.append(f"환율 {name}: {type(e).__name__} {str(e)[:80]}")
    try:
        data["rate"] = series(key, RATE_TABLE, "D", (now - timedelta(days=1100)).strftime("%Y%m%d"), d1, RATE_ITEM, s)
    except Exception as e:
        notes.append(f"기준금리: {type(e).__name__} {str(e)[:80]}")
    try:
        data["key_stats"] = [{"class": r.get("CLASS_NAME"), "name": r.get("KEYSTAT_NAME"), "value": r.get("DATA_VALUE"),
                              "cycle": r.get("CYCLE"), "unit": r.get("UNIT_NAME")} for r in call(key, "KeyStatisticList", start=1, end=200, session=s)]
    except Exception as e:
        notes.append(f"100대 지표: {type(e).__name__} {str(e)[:80]}")
    data["notes"] = notes
    with open(os.path.join(args.out, "econ.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    try:
        cat = build_catalog(key, s)
        with open(os.path.join(args.out, "catalog.json"), "w", encoding="utf-8") as f:
            json.dump(cat, f, ensure_ascii=False, indent=1)
        print(f"통계표 목록 {cat['tables_total']}개 중 후보 {len(cat['tables'])}개")
    except Exception as e:
        print(f"통계표 목록 실패: {type(e).__name__}")
    print("환율 " + ", ".join(f"{k} {len(v)}일" for k, v in data["fx"].items()) + f" · 기준금리 {len(data['rate'])} · 100대 지표 {len(data['key_stats'])} · 참고 {len(notes)}")
    for n in notes:
        print("  " + n)


if __name__ == "__main__":
    main()
