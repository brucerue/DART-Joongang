"""수업 과제용 경매·공매 자료 탐색 (손으로/브랜치 push로 실행, 결과는 비공개 저장소 paper-private query/auction/에).

1) 공공데이터포털 온비드 API 명세(swagger)를 읽어 swagger_<id>.json 으로 저장
2) 목록형 API(GET, 필수 파라미터가 serviceKey·page류뿐인 것)를 한 쪽씩 시험 호출 → sample_<id>_<path>.json
3) 온비드 지역별 통계분석 CSV(파일데이터 15054749) 내려받기
로그엔 건수·상태만 남긴다. 키는 CUSTOMS_API_KEY(공공데이터포털 일반 인증키).
사용: python auction_probe.py --out /tmp/auction
"""
import argparse
import json
import os
import re
import urllib.parse

import requests

API_IDS = ["15157216", "15157222", "15157232", "15157251", "15157252", "15157254", "15157258", "15000851", "15000849"]
FILE_IDS = ["15054749"]
UA = {"User-Agent": "Mozilla/5.0 (data-class-probe)"}
PAGE_KEYS = {"serviceKey", "pageNo", "numOfRows", "resultType", "type", "_type"}


def strip_key(t):
    return re.sub(r"serviceKey=[^&\"'\s]+", "serviceKey=***", t)


def swagger(s, i):
    h = s.get(f"https://www.data.go.kr/data/{i}/openapi.do", headers=UA, timeout=30).text
    title = re.search(r"<title>(.*?)</title>", h, re.S)
    m = re.search(r"swaggerJson\s*=\s*`(.*?)`", h, re.S) or re.search(r"swaggerJson\s*=\s*'(.*?)'\s*;", h, re.S)
    if not m:
        return (title.group(1).strip() if title else ""), None
    try:
        return (title.group(1).strip() if title else ""), json.loads(m.group(1))
    except Exception:
        return (title.group(1).strip() if title else ""), {"raw": m.group(1)[:20000]}


def try_calls(s, key, i, sw, out, notes):
    host = sw.get("host", "apis.data.go.kr")
    base = sw.get("basePath", "")
    for path, ops in (sw.get("paths") or {}).items():
        op = ops.get("get")
        if not op:
            continue
        params = {}
        req = [p for p in op.get("parameters", []) if p.get("required")]
        miss = [p["name"] for p in req if p["name"] not in PAGE_KEYS]
        if miss:
            notes.append(f"{i}{path}: 필수 {miss} → 건너뜀")
            continue
        names = {p["name"] for p in op.get("parameters", [])}
        params["serviceKey"] = key
        for k, v in (("pageNo", 1), ("numOfRows", 20), ("resultType", "json"), ("type", "json"), ("_type", "json")):
            if k in names:
                params[k] = v
        try:
            r = s.get(f"https://{host}{base}{path}", params=params, timeout=60)
            txt = strip_key(r.text)
            fn = f"sample_{i}_{path.strip('/').replace('/', '_')}.txt"
            with open(os.path.join(out, fn), "w", encoding="utf-8") as f:
                f.write(txt[:200000])
            tot = re.search(r'"?totalCount"?\s*[:>]\s*"?(\d+)', txt)
            print(f"{i}{path}: HTTP {r.status_code}, totalCount={tot.group(1) if tot else '?'}, {len(txt)}자")
        except Exception as e:
            notes.append(f"{i}{path}: {type(e).__name__} {str(e)[:100]}")


def file_data(s, i, out, notes):
    h = s.get(f"https://www.data.go.kr/data/{i}/fileData.do", headers=UA, timeout=30).text
    ids = re.findall(r"atchFileId[\"']?\s*[:=]\s*[\"']?(FILE_\w+)", h)
    sns = re.findall(r"fileDetailSn[\"']?\s*[:=]\s*[\"']?(\d+)", h) or ["1"]
    if not ids:
        notes.append(f"{i}: atchFileId 못 찾음")
        with open(os.path.join(out, f"page_{i}.html"), "w", encoding="utf-8") as f:
            f.write(h)
        return
    r = s.get("https://www.data.go.kr/cmm/cmm/fileDownload.do", params={"atchFileId": ids[0], "fileDetailSn": sns[0]}, headers=UA, timeout=60)
    raw = r.content
    for enc in ("utf-8-sig", "cp949"):
        try:
            t = raw.decode(enc)
            break
        except UnicodeDecodeError:
            t = None
    if t is None:
        notes.append(f"{i}: 디코딩 실패 ({len(raw)}바이트)")
        return
    with open(os.path.join(out, f"onbid_region_stats_{i}.csv"), "w", encoding="utf-8-sig") as f:
        f.write(t)
    print(f"파일 {i}: {len(t.splitlines())}줄")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/auction")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    key = os.environ.get("CUSTOMS_API_KEY", "").strip()
    key = urllib.parse.unquote(key) if "%" in key else key
    s = requests.Session()
    notes, catalog = [], {}
    for i in API_IDS:
        try:
            title, sw = swagger(s, i)
            catalog[i] = {"title": title, "swagger": bool(sw)}
            if sw:
                with open(os.path.join(a.out, f"swagger_{i}.json"), "w", encoding="utf-8") as f:
                    json.dump(sw, f, ensure_ascii=False, indent=1)
                if key and "paths" in sw:
                    try_calls(s, key, i, sw, a.out, notes)
            print(f"{i}: 명세 {'있음' if sw else '없음'}")
        except Exception as e:
            notes.append(f"{i}: {type(e).__name__} {str(e)[:100]}")
    for i in FILE_IDS:
        try:
            file_data(s, i, a.out, notes)
        except Exception as e:
            notes.append(f"{i}: {type(e).__name__} {str(e)[:100]}")
    with open(os.path.join(a.out, "probe_notes.json"), "w", encoding="utf-8") as f:
        json.dump({"catalog": catalog, "notes": notes, "has_key": bool(key)}, f, ensure_ascii=False, indent=1)
    print(f"참고 {len(notes)}건")


if __name__ == "__main__":
    main()
