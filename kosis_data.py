"""통계청 KOSIS 업종 지표를 모아 'kosis' 브랜치(kosis.json)에 저장한다. 앱 '경제 지표' 탭(관리자 주소)이 읽는다(화면은 app.py).

- 광업제조업동향: 업종별 생산·출하·재고 지수, 제조업 평균가동률 (월별, 최근 10년)
- --probe: 통계표·항목 코드 확인용 목록(kosis_catalog.json)만 만든다 (이 작업 환경에선 kosis.kr 접속이 막혀 GitHub에서 확인)
필요한 환경변수: KOSIS_API_KEY (GitHub Secrets). 로그엔 건수만 남긴다(키는 출력하지 않음).
사용: python kosis_data.py --out out_dir [--probe]
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

KST = timezone(timedelta(hours=9))
BASE = "https://kosis.kr/openapi"
PROBE_WORDS = ("광업제조업동향", "산업별 생산", "생산·출하·재고", "출하지수", "재고지수", "평균가동률", "제조업 생산능력", "서비스업생산지수", "소매판매액지수")


def get_json(url, params, session=None, tries=3):
    s = session or requests
    for attempt in range(tries):
        try:
            r = s.get(url, params=params, timeout=40)
            r.raise_for_status()
            txt = r.text.strip()
            try:
                return json.loads(txt)
            except ValueError:  # jsonVD 없이 오면 키에 따옴표가 없다
                return json.loads(re.sub(r'([{,])\s*([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1"\2":', txt))
        except (requests.RequestException, ValueError):
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def search(key, word, session=None):
    js = get_json(f"{BASE}/statisticsSearch.do", {"method": "getList", "apiKey": key, "searchNm": word, "format": "json",
                                                   "jsonVD": "Y", "resultCount": 40, "sort": "RANK"}, session)
    return js if isinstance(js, list) else []


def meta(key, org, tbl, kind="ITM", session=None):
    js = get_json(f"{BASE}/statisticsData.do", {"method": "getMeta", "type": kind, "apiKey": key, "orgId": org, "tblId": tbl,
                                                 "format": "json", "jsonVD": "Y"}, session)
    return js if isinstance(js, list) else js


def data(key, org, tbl, itm, objs, prd="M", n=125, session=None):
    """objs: [objL1, objL2, ...] (코드를 '+'로 이은 글 또는 'ALL'). -> 원자료 줄 목록"""
    p = {"method": "getList", "apiKey": key, "orgId": org, "tblId": tbl, "itmId": itm, "prdSe": prd, "newEstPrdCnt": n,
         "format": "json", "jsonVD": "Y"}
    for i, o in enumerate(objs, 1):
        p[f"objL{i}"] = o
    js = get_json(f"{BASE}/Param/statisticsParameterData.do", p, session)
    if isinstance(js, dict) and js.get("err"):
        raise RuntimeError(f"KOSIS {js.get('err')} {js.get('errMsg', '')}"[:120])
    return js if isinstance(js, list) else []


def probe(key, out):
    s = requests.Session()
    found, notes = {}, []
    for w in PROBE_WORDS:
        try:
            for r in search(key, w, s):
                k = (r.get("ORG_ID"), r.get("TBL_ID"))
                if k[1] and k not in found:
                    found[k] = {"org": k[0], "tbl": k[1], "name": r.get("TBL_NM"), "word": w, "start": r.get("STRT_PRD_DE"),
                                "end": r.get("END_PRD_DE"), "prd": r.get("PRD_SE") or r.get("STAT_PRD_SE")}
        except Exception as e:
            notes.append(f"검색 {w}: {type(e).__name__} {str(e)[:80]}")
    tables = list(found.values())
    for t in tables:  # 이름이 맞는 표만 항목·분류를 붙인다
        if t["org"] == "101" and re.search(r"생산|출하|재고|가동", str(t["name"])):
            for kind in ("ITM",):
                try:
                    m = meta(key, t["org"], t["tbl"], kind, s)
                    t["meta"] = [{k: v for k, v in x.items() if k in ("OBJ_ID", "OBJ_NM", "ITM_ID", "ITM_NM", "UP_ITM_ID", "UNIT_NM", "OBJ_ID_SN")}
                                 for x in (m if isinstance(m, list) else [])][:400]
                    t["meta_n"] = len(m) if isinstance(m, list) else 0
                    if not isinstance(m, list):
                        t["meta_raw"] = str(m)[:300]
                except Exception as e:
                    t["meta_err"] = f"{type(e).__name__} {str(e)[:80]}"
    with open(os.path.join(out, "kosis_catalog.json"), "w", encoding="utf-8") as f:
        json.dump({"tables": tables, "notes": notes}, f, ensure_ascii=False, indent=1)
    print(f"통계표 후보 {len(tables)}개 · 항목 확인 {sum(1 for t in tables if t.get('meta'))}개 · 참고 {len(notes)}")
    for n in notes:
        print("  " + n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="kosis_out")
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()
    key = os.environ.get("KOSIS_API_KEY", "").strip()
    if not key:
        sys.exit("KOSIS_API_KEY가 없어요")
    os.makedirs(args.out, exist_ok=True)
    if args.probe:
        probe(key, args.out)
        return


if __name__ == "__main__":
    main()
