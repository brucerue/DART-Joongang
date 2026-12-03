"""수업 과제용 온비드 공매 입찰결과(부동산·매각) 월별 수집 → 비공개 저장소 paper-private query/auction/.

- 차세대 온비드 물건 입찰결과목록(B010003/OnbidCltrBidRsltListSrvc2/getCltrBidRsltList2)을 개찰월별로 모두 받는다.
- 이미 받은 달(--prev 의 onbid_results.json.gz)은 건너뛰고, 하루 호출 한도(개발계정 1,000)에 걸리면 받은 데까지 저장.
- 온비드 지역별 통계분석 CSV(파일데이터 15054749, 시도·연도)도 함께 받는다.
로그엔 건수만. 키: CUSTOMS_API_KEY(공공데이터포털 일반 인증키).
사용: python auction_onbid.py --out /tmp/auction --prev 이전폴더 --start 202401 --end 202611
"""
import argparse
import gzip
import json
import os
import re
import time
T0 = time.time()
BUDGET = 40 * 60  # 초: 이만큼 지나면 받은 데까지 저장
import urllib.parse
from datetime import date

import requests

URL = "https://apis.data.go.kr/B010003/OnbidCltrBidRsltListSrvc2/getCltrBidRsltList2"
PRPT = "0007,0010,0005,0004,0002,0003,0006,0008,0011,0013"
KEEP = ["cltrMngNo", "pbctCdtnNo", "onbidCltrNm", "prptDivNm", "cltrUsgLclsCtgrNm", "cltrUsgMclsCtgrNm", "cltrUsgSclsCtgrNm",
        "landSqms", "bldSqms", "pbctNsq", "usbdNft", "apslEvlAmt", "lowstBidPrcIndctCont", "apslPrcCtrsLowstBidRto",
        "apslPrcCtrsScfbPrcRto", "lowstBidCtrsScfbPrcRto", "scfbAmt", "cltrOpbdDt", "pbctStatNm", "vldBddrNope", "nfctBddrNope",
        "alcYn", "cptnMthodNm", "orgNm", "lctnSdnm", "lctnSggnm", "lctnEmdNm"]
UA = {"User-Agent": "Mozilla/5.0 (data-class)"}


class Quota(Exception):
    pass


def months(a, b):
    y, m = int(a[:4]), int(a[4:])
    while f"{y}{m:02d}" <= b:
        yield f"{y}{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def call(s, key, ym, page, n, calls):
    last = (date(int(ym[:4]) + (ym[4:] == "12"), 1 if ym[4:] == "12" else int(ym[4:]) + 1, 1).toordinal() - 1)
    end = min(date.fromordinal(last), date.fromordinal(date.today().toordinal() - 1)).strftime("%Y%m%d")
    p = {"serviceKey": key, "pageNo": page, "numOfRows": n, "resultType": "json", "cltrTypeCd": "0001", "prptDivCd": PRPT,
         "dspsMthodCd": "0001", "opbdDtStart": ym + "01", "opbdDtEnd": end}
    for t in range(4):
        calls[0] += 1
        try:
            r = s.get(URL, params=p, timeout=25)
            txt = r.text
            if "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS" in txt:
                raise Quota()
            j = r.json()
            body = j.get("body") or j.get("response", {}).get("body") or {}
            it = (body.get("items") or {})
            it = it.get("item", []) if isinstance(it, dict) else it
            if isinstance(it, dict):
                it = [it]
            return int(body.get("totalCount") or 0), it
        except Quota:
            raise
        except Exception as e:
            err = f"{type(e).__name__} {re.sub(r'serviceKey=[^&]+', '', str(e))[:120]}"
            time.sleep(3 * (t + 1))
    raise RuntimeError(err)


def region_file(s, out, notes):
    pk, dpk = "15054749", "uddi:7744bc23-e6f7-4643-b5e8-9ce92190e0fe"
    try:
        j = s.get("https://www.data.go.kr/tcs/dss/selectFileDataDownload.do", headers=UA, timeout=30,
                  params={"publicDataPk": pk, "publicDataDetailPk": dpk, "fileDetailSn": "1"}).json()
        fid = j.get("atchFileId") or (j.get("fileDataRegistVO") or {}).get("atchFileId")
        sn = j.get("fileDetailSn") or (j.get("fileDataRegistVO") or {}).get("fileDetailSn") or 1
        if not fid:
            notes.append(f"시도 통계: atchFileId 없음 {str(j)[:200]}")
            return
        raw = s.get("https://www.data.go.kr/cmm/cmm/fileDownload.do", params={"atchFileId": fid, "fileDetailSn": sn}, headers=UA, timeout=60).content
        for enc in ("utf-8-sig", "cp949"):
            try:
                t = raw.decode(enc)
                break
            except UnicodeDecodeError:
                t = None
        if t:
            with open(os.path.join(out, "onbid_시도통계_2013_2025.csv"), "w", encoding="utf-8-sig") as f:
                f.write(t)
            print(f"시도 통계 CSV {len(t.splitlines())}줄")
    except Exception as e:
        notes.append(f"시도 통계: {type(e).__name__} {str(e)[:120]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/auction")
    ap.add_argument("--prev", default="")
    ap.add_argument("--start", default="202401")
    ap.add_argument("--end", default="202611")
    ap.add_argument("--max-calls", type=int, default=900)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    key = os.environ.get("CUSTOMS_API_KEY", "").strip()
    key = urllib.parse.unquote(key) if "%" in key else key
    s = requests.Session()
    notes = []
    data = {"months": {}, "rows": []}
    pf = os.path.join(a.prev, "onbid_results.json.gz") if a.prev else ""
    if pf and os.path.exists(pf):
        with gzip.open(pf, "rt", encoding="utf-8") as f:
            data = json.load(f)
    done = {m for m, v in data["months"].items() if v.get("complete")}
    calls = [0]
    n = 1000
    try:
        for ym in months(a.start, a.end):
            if ym in done:
                continue
            if time.time() - T0 > BUDGET:
                notes.append("시간 상한 — 다음 실행이 이어받음")
                break
            if calls[0] >= a.max_calls:
                notes.append("호출 상한 도달")
                break
            tot, first = call(s, key, ym, 1, n, calls)
            if first and len(first) < min(n, tot):
                n = len(first)  # 한 쪽 최대치가 더 작으면 맞춤
            rows = [[x.get(k) for k in KEEP] for x in first]
            page = 1
            while len(rows) < tot and calls[0] < a.max_calls and time.time() - T0 < BUDGET:
                page += 1
                _, it = call(s, key, ym, page, n, calls)
                if not it:
                    break
                rows += [[x.get(k) for k in KEEP] for x in it]
            data["rows"] = [r for r in data["rows"] if not str(r[KEEP.index("cltrOpbdDt")] or "").startswith(ym)] + rows
            data["months"][ym] = {"total": tot, "got": len(rows), "complete": len(rows) >= tot}
            print(f"{ym}: {len(rows)}/{tot} (호출 {calls[0]}, {int(time.time()-T0)}초)", flush=True)
            time.sleep(0.3)
    except Quota:
        notes.append("하루 호출 한도 초과 — 내일 다시 실행하면 이어받음")
    except Exception as e:
        notes.append(f"중단: {type(e).__name__} {str(e)[:150]}")
    data["cols"] = KEEP
    data["updated"] = date.today().isoformat()
    with gzip.open(os.path.join(a.out, "onbid_results.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    region_file(s, a.out, notes)
    with open(os.path.join(a.out, "onbid_notes.json"), "w", encoding="utf-8") as f:
        json.dump({"months": data["months"], "calls": calls[0], "page_size": n, "notes": notes}, f, ensure_ascii=False, indent=1)
    print(f"전체 {len(data['rows'])}행 · 호출 {calls[0]} · 참고 {len(notes)}")


if __name__ == "__main__":
    main()
