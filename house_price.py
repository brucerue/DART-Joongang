"""시군구 아파트 시세 한 번 받기 (손으로 실행, 결과는 비공개 저장소 paper-private query/house/에).

1) 국토교통부 아파트 매매 실거래가(공공데이터포털 RTMSDataSvcAptTrade): 시군구 × 최근 12개월 거래를 받아
   시군구별 거래 건수·중위 거래가·㎡당 중위가를 낸다(해제된 거래 제외). 하루 호출 한도에 걸리면 받은 데까지 저장하고 다음 실행이 이어받음.
2) 한국부동산원 전국주택가격동향조사 시군구 매매가격지수(KOSIS 408 / DT_30404_C012): 최근 36개월(변동률 계산용, 한 번에 4만 칸 제한).
시군구 목록(법정동 앞 5자리)은 KOSIS 주민등록인구 표(101 / DT_1B040A3)의 지역 코드에서 얻는다.
필요한 환경변수: CUSTOMS_API_KEY(공공데이터포털 일반 인증키), KOSIS_API_KEY. 로그엔 건수만 남긴다.
사용: python house_price.py --out /tmp/house [--prev 지난결과폴더] [--months 12]
"""
import argparse
import csv
import gzip
import json
import os
import re
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import requests

import kosis_data as kd

KST = timezone(timedelta(hours=9))
RTMS = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade"


class Quota(Exception):
    pass


def months_back(n, lag=1):
    """지난달(신고 30일 감안해 lag개월 더 앞)부터 거꾸로 n개월 YYYYMM"""
    d = datetime.now(KST).replace(day=1)
    out = []
    for _ in range(lag + n):
        d = (d - timedelta(days=1)).replace(day=1)
        out.append(d.strftime("%Y%m"))
    return sorted(out[lag:])


def rtms_month(key, sgg, ym, s):
    rows, page = [], 1
    while True:
        for attempt in range(6):  # 503(SERVICETIMEOUT)·끊김은 쉬었다 다시
            try:
                r = s.get(RTMS, params={"serviceKey": key, "LAWD_CD": sgg, "DEAL_YMD": ym, "numOfRows": 1000, "pageNo": page}, timeout=60)
                if r.status_code in (502, 503, 504) and attempt < 5:
                    time.sleep(5 * (attempt + 1))
                    continue
                break
            except requests.RequestException:
                if attempt == 5:
                    raise
                time.sleep(5 * (attempt + 1))
        txt = r.text
        if r.status_code != 200 or "<resultCode>" not in txt:
            if re.search(r"LIMITED|EXCEED|22", txt[:500]) and "SERVICE" in txt[:500].upper():
                raise Quota(txt[:120])
            raise RuntimeError(f"HTTP {r.status_code} {re.sub(r'serviceKey=[^&]+', '', txt[:160])}")
        root = ET.fromstring(txt)
        code = (root.findtext(".//resultCode") or "").strip()
        if code not in ("00", "000"):
            msg = (root.findtext(".//resultMsg") or "").strip()
            if code in ("22", "21") or "LIMIT" in msg.upper():
                raise Quota(f"{code} {msg}")
            raise RuntimeError(f"{code} {msg}")
        for it in root.iter("item"):
            g = lambda t: (it.findtext(t) or "").strip()
            if g("cdealType"):  # 해제된 거래
                continue
            try:
                rows.append([ym, int(g("dealAmount").replace(",", "")), float(g("excluUseAr")), g("umdNm"), g("buildYear")])
            except ValueError:
                continue
        total = int(root.findtext(".//totalCount") or 0)
        if page * 1000 >= total:
            return rows
        page += 1


def sgg_list(kkey, s, out=None):
    m = kd.meta(kkey, "101", "DT_1B040A3", "ITM", s)
    if out:
        with open(os.path.join(out, "sgg_meta_sample.json"), "w", encoding="utf-8") as f:
            json.dump(m[:60] if isinstance(m, list) else m, f, ensure_ascii=False, indent=1)
    xs = [x for x in (m if isinstance(m, list) else []) if x.get("OBJ_ID") != "ITEM"]
    sido = {str(x.get("ITM_ID")): str(x.get("ITM_NM")).strip() for x in xs if re.fullmatch(r"\d{2}", str(x.get("ITM_ID")))}
    five = {str(x.get("ITM_ID")): x for x in xs if re.fullmatch(r"\d{5}", str(x.get("ITM_ID")))}
    parents = {str(x.get("UP_ITM_ID")) for x in five.values()}
    out = {}
    for c, x in five.items():
        if c in parents:  # 구가 있는 시(수원시 등)는 구로 받는다
            continue
        up = str(x.get("UP_ITM_ID") or "")
        out[c] = (str(x.get("ITM_NM")).strip(), five[up]["ITM_NM"].strip() if up in five else "")
    return {c: {"name": n, "city": city, "sido": sido.get(c[:2], "")} for c, (n, city) in out.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/house")
    ap.add_argument("--prev", default="")
    ap.add_argument("--months", type=int, default=12)
    a = ap.parse_args()
    key = os.environ.get("CUSTOMS_API_KEY", "").strip()
    key = urllib.parse.unquote(key) if "%" in key else key
    kkey = os.environ.get("KOSIS_API_KEY", "").strip()
    if not key or not kkey:
        sys.exit("CUSTOMS_API_KEY·KOSIS_API_KEY가 필요해요")
    os.makedirs(a.out, exist_ok=True)
    s = requests.Session()
    notes = []
    # 시군구 목록
    sggs = sgg_list(kkey, s, a.out)
    print(f"시군구 {len(sggs)}곳")
    try:  # 키 시험: 강남구 한 달
        print(f"실거래 시험(강남구 {months_back(1)[0]}): {len(rtms_month(key, '11680', months_back(1)[0], s))}건")
    except Exception as e:
        print(f"실거래 시험 실패: {type(e).__name__} {str(e)[:150]}")
    # 2) 가격지수
    try:
        rows = kd.data(kkey, "408", "DT_30404_C012", "ALL", ["ALL", "ALL"], prd="M", n=36, session=s)
        with open(os.path.join(a.out, "index_매매가격지수_시군구.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            cols = ["C1", "C1_NM", "C2", "C2_NM", "ITM_ID", "ITM_NM", "UNIT_NM", "PRD_DE", "DT"]
            w.writerow(cols)
            for r in rows:
                w.writerow([r.get(c, "") for c in cols])
        print(f"가격지수 {len(rows)}줄")
    except Exception as e:
        notes.append(f"가격지수: {type(e).__name__} {str(e)[:100]}")
    # 1) 실거래 (이어받기)
    months = months_back(a.months)
    raw_path = os.path.join(a.out, "rtms_apt_trades.json.gz")
    store = {}
    prev = os.path.join(a.prev, "rtms_apt_trades.json.gz") if a.prev else ""
    if prev and os.path.exists(prev):
        old = json.load(gzip.open(prev, "rt", encoding="utf-8"))
        if old.get("months") == months:
            store = old.get("data", {})
    done = {k for k, v in store.items() if v.get("ok")}
    calls, stop = 0, ""
    try:
        for c in sorted(sggs):
            if c in done:
                continue
            got = store.get(c, {"rows": [], "months": []})
            for ym in months:
                if ym in got["months"]:
                    continue
                got["rows"] += rtms_month(key, c, ym, s)
                got["months"].append(ym)
                calls += 1
            got["ok"] = True
            store[c] = got
    except Quota as e:
        stop = f"하루 호출 한도: {str(e)[:60]}"
    except RuntimeError as e:
        stop = f"실거래 API 오류: {str(e)[:120]}"
    with gzip.open(raw_path, "wt", encoding="utf-8") as f:
        json.dump({"months": months, "sgg": sggs, "data": store}, f, ensure_ascii=False)
    ok = sum(1 for v in store.values() if v.get("ok"))
    n_deals = sum(len(v["rows"]) for v in store.values())
    with open(os.path.join(a.out, "README.json"), "w", encoding="utf-8") as f:
        json.dump({"받은 때": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "기간": f"{months[0]}~{months[-1]}", "시군구": len(sggs),
                   "끝난 시군구": ok, "거래": n_deals, "이번 호출": calls, "멈춤": stop, "참고": notes}, f, ensure_ascii=False, indent=1)
    print(f"실거래 {months[0]}~{months[-1]}: 끝난 시군구 {ok}/{len(sggs)} · 거래 {n_deals}건 · 이번 호출 {calls}" + (f" · 멈춤: {stop}" if stop else ""))
    for nt in notes:
        print("  " + nt)
    if ok < len(sggs):
        open(os.path.join(a.out, ".unfinished"), "w").close()


if __name__ == "__main__":
    main()
