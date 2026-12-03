"""통계청 KOSIS '지역별 산업구조' 한 번 받기 (손으로 실행, 결과는 비공개 저장소 paper-private query/에).

- --probe: 후보 통계표와 항목·분류 코드 목록만 만든다 (코드 확인용)
- 기본: 시도별 GRDP 경제활동 비중 · 시도×제조업 업종 규모(광업·제조업조사) · 시도×업종 월별 생산지수 · 시도×산업 사업체·종사자
필요한 환경변수: KOSIS_API_KEY. 로그엔 건수만 남긴다.
사용: python kosis_regional.py --out /tmp/regional [--probe]
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import requests

import kosis_data as kd

KST = timezone(timedelta(hours=9))
PROBE_WORDS = ("경제활동별 지역내총생산", "지역내총생산", "시도별 광업제조업", "광업제조업조사 시도", "시도 산업별 사업체수 종사자수",
               "전국사업체조사 시도 산업", "시도 산업중분류 출하액 부가가치")
NAME_RE = re.compile(r"지역내총생산|광업.?제조업|사업체수|종사자|출하액|부가가치")


def probe(key, out):
    s = requests.Session()
    found, notes = {}, []
    for w in PROBE_WORDS:
        try:
            for r in kd.search(key, w, s):
                k = (r.get("ORG_ID"), r.get("TBL_ID"))
                if k[1] and k not in found:
                    found[k] = {"org": k[0], "tbl": k[1], "name": r.get("TBL_NM"), "word": w, "start": r.get("STRT_PRD_DE"), "end": r.get("END_PRD_DE")}
        except Exception as e:
            notes.append(f"검색 {w}: {type(e).__name__} {str(e)[:80]}")
    tables = [t for t in found.values() if t["org"] == "101" and NAME_RE.search(str(t["name"])) and str(t.get("end") or "") >= "2022"]
    for t in tables[:40]:
        try:
            m = kd.meta(key, t["org"], t["tbl"], "ITM", s)
            if isinstance(m, list):
                objs = {}
                for x in m:
                    objs.setdefault(f"{x.get('OBJ_ID')}:{x.get('OBJ_NM')}", []).append(f"{x.get('ITM_ID')}:{x.get('ITM_NM')}")
                t["objs"] = {k: (v[:40], len(v)) for k, v in objs.items()}
        except Exception as e:
            t["meta_err"] = f"{type(e).__name__} {str(e)[:80]}"
    with open(os.path.join(out, "regional_catalog.json"), "w", encoding="utf-8") as f:
        json.dump({"tables": tables, "all_found": len(found), "notes": notes}, f, ensure_ascii=False, indent=1)
    print(f"후보 통계표 {len(tables)}개(전체 검색 {len(found)}) · 항목 확인 {sum(1 for t in tables if t.get('objs'))} · 참고 {len(notes)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/regional")
    ap.add_argument("--probe", action="store_true")
    args = ap.parse_args()
    key = os.environ.get("KOSIS_API_KEY", "").strip()
    if not key:
        sys.exit("KOSIS_API_KEY가 없어요")
    os.makedirs(args.out, exist_ok=True)
    if args.probe:
        probe(key, args.out)
        return
    sys.exit("수집 모드는 통계표 확인 뒤에 채워요")


if __name__ == "__main__":
    main()
