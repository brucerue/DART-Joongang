"""정기보고서(사업·분기·반기) 원문의 표에서 낱말이 들어간 줄을 찾아 온다 (기획 취재용 즉석 조회).

- 재무제표 본문에 없는 주석 항목(판매비와관리비·비용의 성격별 분류 안의 줄 등)은 DART 재무 API로 안 나와서 원문 표를 직접 읽는다.
- 회사마다 계정 이름·표 모양이 달라 값을 하나로 정하지 않는다. 낱말이 들어간 줄을 모두, 그 줄이 든 표의 머리글·단위·
  앞선 제목(연결/별도 주석 구분)과 함께 돌려준다. 어느 줄을 쓸지는 읽는 쪽에서 원문과 대조해 정한다.
- 매출은 DART 주요계정 API(연결)에서 함께 받는다(비율 계산용).
- 결과는 워크플로(.github/workflows/note_rows.yml)가 비공개 저장소 paper-private의 query/ 폴더에 올린다.
  (취재 주제가 공개 저장소에 드러나지 않게 결과는 공개 저장소에 두지 않고, 낱말·회사도 입력으로만 받는다)
- 로그에는 건수만 남긴다.
필요한 환경변수: DART_API_KEY
사용: python note_rows.py --corps 00000000,11111111 --words 낱말1,낱말2 --reports 2025.12,2023.12,2026.09 --out out.json
"""
import argparse
import io
import json
import os
import re
import sys
import time
import zipfile
from datetime import datetime, timedelta, timezone

import requests

KST = timezone(timedelta(hours=9))
LIST_URL = "https://opendart.fss.or.kr/api/list.json"
DOC_URL = "https://opendart.fss.or.kr/api/document.xml"
ACNT_URL = "https://opendart.fss.or.kr/api/fnlttSinglAcnt.json"
REPRT_CODE = {"12": "11011", "03": "11013", "06": "11012", "09": "11014"}  # 결산월 12월 회사 기준
KIND = {"12": "사업보고서", "03": "분기보고서", "06": "반기보고서", "09": "분기보고서"}
MAX_ROWS = 60  # 문서 하나에서 돌려줄 줄 수 상한

TAG_RE = re.compile(r"<[^>]+>")
TABLE_RE = re.compile(r"<TABLE\b.*?</TABLE>", re.S | re.I)
TR_RE = re.compile(r"<TR\b.*?</TR>", re.S | re.I)
CELL_RE = re.compile(r"<(?:TD|TH|TE|TU)\b[^>]*>(.*?)</(?:TD|TH|TE|TU)>", re.S | re.I)
TITLE_RE = re.compile(r"<TITLE\b[^>]*>(.*?)</TITLE>", re.S | re.I)
UNIT_RE = re.compile(r"단위\s*[:：]?\s*([^)<\]]{1,20})")
NOTE_RE = re.compile(r"(연결\s*)?재무제표\s*주석")


def dart_key():
    key = os.environ.get("DART_API_KEY", "").strip()
    if not key:
        raise SystemExit("DART_API_KEY가 없어요 (GitHub Secrets)")
    return key


def clean(s):
    """태그·공백 정리"""
    s = TAG_RE.sub(" ", s).replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", s).strip()


def cells(tr):
    return [clean(c) for c in CELL_RE.findall(tr)]


def find_rows(xml, words, max_rows=MAX_ROWS):
    """원문 글자 -> 낱말이 첫 칸에 든 줄 목록 [{note, title, unit, head, cells}]

    note: 그 표 앞에서 가장 가까운 '연결재무제표 주석'/'재무제표 주석' 제목(연결·별도 구분용, 없으면 '')
    title: 표 바로 앞 제목, unit: 표 안(없으면 표 앞 400자에서 가장 가까운) '단위', head: 표 첫 두 줄(당기·전기 칸 확인용)
    """
    titles = [(m.start(), clean(m.group(1))) for m in TITLE_RE.finditer(xml)]
    out = []
    for m in TABLE_RE.finditer(xml):
        tbl = m.group(0)
        flat = re.sub(r"\s+", "", TAG_RE.sub("", tbl))
        if not any(w in flat for w in words):
            continue
        rows = [cells(tr) for tr in TR_RE.findall(tbl)]
        rows = [r for r in rows if r]
        hits = [r for r in rows if any(w in r[0].replace(" ", "") for w in words)]
        if not hits:
            continue
        before = [t for p, t in titles if p < m.start()]
        note = ""
        for t in reversed(before):
            nm = NOTE_RE.search(t)
            if nm:
                note = "연결" if nm.group(1) else "별도"
                break
        units = UNIT_RE.findall(clean(tbl)[:300]) or UNIT_RE.findall(clean(xml[max(0, m.start() - 400):m.start()]))[-1:]
        for r in hits:
            out.append({"note": note, "title": before[-1] if before else "", "unit": units[0].strip() if units else "",
                        "head": rows[:2], "cells": r})
            if len(out) >= max_rows:
                return out
    return out


def get_json(url, params, get=requests.get):
    for attempt in range(3):
        try:
            return get(url, params=params, timeout=30).json()
        except Exception:
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("DART 응답을 받지 못했어요")


def list_periodic(key, corp, since, get=requests.get):
    """정기공시 목록 {('사업보고서','2025.12'): 접수번호} (최종 보고서만, 같은 기간이면 접수번호 큰 것)"""
    out, page = {}, 1
    while True:
        jo = get_json(LIST_URL, {"crtfc_key": key, "corp_code": corp, "bgn_de": since, "pblntf_ty": "A",
                                 "last_reprt_at": "Y", "page_no": page, "page_count": 100}, get)
        if jo.get("status") == "013":
            break
        if jo.get("status") != "000":
            raise RuntimeError(f"DART 오류 {jo.get('status')}")
        for r in jo.get("list", []):
            m = re.search(r"(사업보고서|반기보고서|분기보고서)\s*\((\d{4}\.\d{2})\)", str(r.get("report_nm", "")))
            if m:
                k = (m.group(1), m.group(2))
                out[k] = max(out.get(k, ""), str(r["rcept_no"]))
        if page >= int(jo.get("total_page", 1) or 1):
            break
        page += 1
    return out


def doc_files(key, rcept_no, get=requests.get):
    """원문 zip -> [(파일 이름, 글자)]"""
    last = None
    for attempt in range(3):
        try:
            res = get(DOC_URL, params={"crtfc_key": key, "rcept_no": rcept_no}, timeout=120)
            zf = zipfile.ZipFile(io.BytesIO(res.content))
            out = []
            for n in zf.namelist():
                raw = zf.read(n)
                try:
                    out.append((n, raw.decode("utf-8")))
                except UnicodeDecodeError:
                    out.append((n, raw.decode("euc-kr", errors="replace")))
            return out
        except Exception as e:  # zip이 아니면(오류 응답) 다시
            last = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"원문을 받지 못했어요: {type(last).__name__}")


def revenue(key, corp, period, get=requests.get):
    """주요계정(연결 우선)에서 매출 줄 -> [{fs, nm, th, fr, th_add, fr_add}] (글자 그대로)"""
    y, mm = period.split(".")
    jo = get_json(ACNT_URL, {"crtfc_key": key, "corp_code": corp, "bsns_year": y, "reprt_code": REPRT_CODE[mm]}, get)
    out = []
    for r in jo.get("list", []) or []:
        if re.search(r"매출액|영업수익|수익\(매출액\)", str(r.get("account_nm", ""))):
            out.append({"fs": r.get("fs_div", ""), "nm": r.get("account_nm", ""), "th": r.get("thstrm_amount", ""),
                        "fr": r.get("frmtrm_amount", ""), "bf": r.get("bfefrmtrm_amount", ""),
                        "th_add": r.get("thstrm_add_amount", ""), "fr_add": r.get("frmtrm_add_amount", "")})
    return out


def collect(key, corps, words, periods, get=requests.get):
    """{회사코드: {기간: {rcept, rows, revenue} 또는 {error}}}"""
    data = {}
    since = f"{min(int(p[:4]) for p in periods)}0101"
    for corp in corps:
        reports = list_periodic(key, corp, since, get)
        per = data.setdefault(corp, {})
        for p in periods:
            rcept = reports.get((KIND[p[5:]], p))
            if not rcept:
                per[p] = {"error": "보고서 없음"}
                continue
            try:
                rows = []
                for name, text in doc_files(key, rcept, get):
                    for r in find_rows(text, words):
                        r["file"] = name
                        rows.append(r)
                per[p] = {"rcept": rcept, "rows": rows[:MAX_ROWS * 2], "revenue": revenue(key, corp, p, get)}
            except Exception as e:
                per[p] = {"rcept": rcept, "error": type(e).__name__}
            time.sleep(0.5)
    return data


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--corps", required=True)
    ap.add_argument("--words", required=True)
    ap.add_argument("--reports", required=True)
    ap.add_argument("--tag", default="")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    corps = [c.strip() for c in a.corps.split(",") if c.strip()]
    words = [w.strip().replace(" ", "") for w in a.words.split(",") if w.strip()]
    periods = [p.strip() for p in a.reports.split(",") if p.strip()]
    if not corps or not words or not all(c.isdigit() and len(c) == 8 for c in corps) \
            or not all(re.fullmatch(r"\d{4}\.(03|06|09|12)", p) for p in periods) or len(corps) > 40 or len(periods) > 8:
        raise SystemExit("입력 확인: 회사 고유번호 8자리(쉼표), 낱말(쉼표), 보고서 기간 YYYY.MM(쉼표, 03·06·09·12)")
    tag = re.sub(r"[^0-9A-Za-z_-]", "", a.tag) or datetime.now(KST).strftime("%Y%m%d_%H%M")
    data = collect(dart_key(), corps, words, periods)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"tag": tag, "made": datetime.now(KST).strftime("%Y-%m-%dT%H:%M"), "words": words, "data": data},
                  f, ensure_ascii=False, separators=(",", ":"))
    docs = [v for per in data.values() for v in per.values()]
    ok = sum(1 for v in docs if "rows" in v)
    print(f"회사 {len(data)}곳, 보고서 {ok}/{len(docs)}건, 줄 {sum(len(v.get('rows', [])) for v in docs)}개")
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
