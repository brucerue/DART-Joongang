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
# 광업제조업동향(통계청, 월별, 2020=100, 원지수) — 업종코드(KSIC) -> 이름. 앱 경제 지표 탭이 섹터별로 골라 쓴다(app.py ECON_TAB_SECTORS)
IND_TABLE = ("101", "DT_1F02001")   # 시도/산업별 광공업생산지수: 항목 T10 생산 · T11 출하 · T12 재고 (원지수), 시도 00 전국
UTIL_TABLE = ("101", "DT_1F32001")  # 제조업 생산능력 및 가동률지수: T20 가동률지수(원지수)
AVG_UTIL = ("101", "DT_1F32002", "T50", "C")  # 제조업 평균가동률(%)
INV_RATIO = ("101", "DT_1F02013", "T12", "6C")  # 제조업 재고율(%)
SVC_TABLE = ("101", "DT_1KC2020")   # 산업별 서비스업생산지수: T2 불변지수
INDUSTRIES = {"C": "제조업", "C30": "자동차", "C303": "자동차 부품", "C282": "축전지(배터리)", "C311": "선박", "C24": "1차 금속",
              "C241": "1차 철강", "C29": "기계장비", "C252": "무기·총포탄(방산)", "C192": "석유정제", "C20": "화학제품", "C21": "의약품",
              "C261": "반도체", "C262": "전자부품", "C264": "통신·방송장비", "C285": "가정용 기기", "C313": "항공기·부품", "C10": "식료품",
              "D351": "전기업"}
NO_UTIL = {"D351"}  # 가동률지수가 없는 업종 (제조업만 있음)
SERVICES = {"T": "서비스업 전체", "G46": "도매", "G47": "소매", "H51": "항공운송", "J61": "우편·통신", "J62": "SW·시스템통합", "J63": "정보서비스"}
N_MONTHS = 125  # 최근 10년 + 여유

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


def data(key, org, tbl, itm, objs, prd="M", n=N_MONTHS, session=None):
    """objs: [objL1, objL2, ...] (코드 목록 또는 'ALL'). -> 원자료 줄 목록.
    여러 코드는 KOSIS 방식대로 '+'로 잇는다(주소에 '+' 글자 그대로 — requests가 %2B로 바꾸지 않게 주소를 직접 만든다)"""
    q = [("method", "getList"), ("apiKey", key), ("orgId", org), ("tblId", tbl), ("prdSe", prd), ("newEstPrdCnt", str(n)),
         ("format", "json"), ("jsonVD", "Y")]
    from urllib.parse import quote
    parts = [f"{k}={quote(v, safe='')}" for k, v in q]
    join = lambda v: v if isinstance(v, str) else "+".join(v) + "+"
    parts.append(f"itmId={join(itm)}")
    parts += [f"objL{i}={join(o)}" for i, o in enumerate(objs, 1)]
    js = get_json(f"{BASE}/Param/statisticsParameterData.do?" + "&".join(parts), None, session)
    if isinstance(js, dict) and js.get("err"):
        raise RuntimeError(f"KOSIS {js.get('err')} {js.get('errMsg', '')}"[:120])
    return js if isinstance(js, list) else []


def rows_by(rows, *keys):
    """원자료 줄 -> {(keys 값들): [[YYYYMM, 값], ...]} (시점 순, 숫자 아닌 값은 뺌)"""
    out = {}
    for r in rows:
        try:
            v = float(str(r.get("DT", "")).replace(",", ""))
        except ValueError:
            continue
        out.setdefault(tuple(r.get(k) for k in keys), []).append([str(r.get("PRD_DE")), v])
    for v in out.values():
        v.sort()
    return out


def collect(key, out):
    s = requests.Session()
    res, notes = {"updated": datetime.now(KST).strftime("%Y-%m-%dT%H:%M"), "ind": {}, "svc": {}, "mfg": {}}, []
    codes = list(INDUSTRIES)
    try:  # 생산·출하·재고 (전국)
        got = rows_by(data(key, IND_TABLE[0], IND_TABLE[1], ["T10", "T11", "T12"], [["00"], codes], session=s), "C2", "ITM_ID")
        for c, name in INDUSTRIES.items():
            res["ind"][c] = {"name": name, "prod": got.get((c, "T10"), []), "ship": got.get((c, "T11"), []), "inv": got.get((c, "T12"), [])}
    except Exception as e:
        notes.append(f"생산·출하·재고: {type(e).__name__} {str(e)[:100]}")
    try:  # 가동률지수
        got = rows_by(data(key, UTIL_TABLE[0], UTIL_TABLE[1], ["T20"], [[c for c in codes if c not in NO_UTIL]], session=s), "C1")
        for c in codes:
            res["ind"].setdefault(c, {"name": INDUSTRIES[c]})["util"] = got.get((c,), [])
    except Exception as e:
        notes.append(f"가동률지수: {type(e).__name__} {str(e)[:100]}")
    for tag, (org, tbl, itm, obj) in (("avg_util", AVG_UTIL), ("inv_ratio", INV_RATIO)):
        try:
            got = rows_by(data(key, org, tbl, [itm], [[obj]], session=s), "C1")
            res["mfg"][tag] = got.get((obj,), [])
        except Exception as e:
            notes.append(f"{tag}: {type(e).__name__} {str(e)[:100]}")
    try:  # 서비스업생산 (불변지수)
        got = rows_by(data(key, SVC_TABLE[0], SVC_TABLE[1], ["T2"], [list(SERVICES)], session=s), "C1")
        for c, name in SERVICES.items():
            res["svc"][c] = {"name": name, "prod": got.get((c,), [])}
    except Exception as e:
        notes.append(f"서비스업생산: {type(e).__name__} {str(e)[:100]}")
    res["notes"] = notes
    with open(os.path.join(out, "kosis.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
    last = max((v["prod"][-1][0] for v in res["ind"].values() if v.get("prod")), default="-")
    print(f"업종 {sum(1 for v in res['ind'].values() if v.get('prod'))}/{len(INDUSTRIES)} (생산 최신 {last})"
          f" · 가동률 {sum(1 for v in res['ind'].values() if v.get('util'))} · 평균가동률 {len(res['mfg'].get('avg_util', []))}개월"
          f" · 재고율 {len(res['mfg'].get('inv_ratio', []))}개월 · 서비스업 {sum(1 for v in res['svc'].values() if v.get('prod'))}/{len(SERVICES)} · 참고 {len(notes)}")
    for n in notes:
        print("  " + n)
    if not any(v.get("prod") for v in res["ind"].values()):
        sys.exit(1)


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
    collect(key, args.out)


if __name__ == "__main__":
    main()
