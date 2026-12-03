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
FX_DAYS = 3660  # 환율·기준금리 일별 최근 10년 (오늘의 현황 추이 팝업)
MONTHS = 122  # 월별 지표(BSI·물가)는 최근 10년 (경제 지표 탭의 ‘○년 만에 최고’ 계산용, 2026.12.03 26→122)
# 업종별 기업경기실사지수: 업황 실적(512Y007 AA)·다음 달 업황 전망(512Y008 BA). 업종코드 -> 이름
BSI_ACT, BSI_OUT = ("512Y007", "AA"), ("512Y008", "BA")
BSI_INDUSTRIES = {"99988": "전산업", "C0000": "제조업", "C3000": "자동차", "C3100": "조선·기타운수", "C2400": "1차 금속",
                  "C1900": "석유정제·코크스", "C2000": "화학물질·제품", "C2600": "전자·영상·통신장비", "H4900": "운수창고업",
                  "J5800": "정보통신업", "G4500": "도소매업", "C1000": "식료품", "C2100": "의료물질·의약품", "F4100": "건설업"}
# 물가지수(2020=100, 월별): 생산자물가(404Y014)·수출물가(402Y014, 원화기준 W)·수입물가(401Y015, 원화기준 W). 계정코드 -> 이름
PPI_TABLE, XPI_TABLE, MPI_TABLE = "404Y014", "402Y014", "401Y015"
PPI_ITEMS = {"*AA": "총지수", "30911AA": "반도체", "3121AA": "자동차및부품", "3071AA": "철강1차제품", "30412AA": "석유정제품",
             "305AA": "화학제품", "3054AA": "의약품", "301AA": "음식료품", "5013AA": "항공운송서비스", "5031AA": "통신서비스", "4011AA": "전력"}
XPI_ITEMS = {"*AA": "총지수", "30911AA": "반도체", "3121AA": "자동차및부품", "3071AA": "철강1차제품", "30412AA": "석유정제품", "305AA": "화학제품"}
MPI_ITEMS = {"*AA": "총지수", "201121AA": "원유", "30412AA": "석유정제품", "3071AA": "철강1차제품"}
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


def series(key, table, cycle, start, end, *items, session=None):
    """한 항목의 시계열 -> [[시점, 값], ...] (값이 숫자가 아니면 뺌). items: 항목 코드(여러 단계면 차례로)"""
    rows = call(key, "StatisticSearch", table, cycle, start, end, *items, start=1, end=10000, session=session)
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
    ap.add_argument("--catalog", action="store_true", help="통계표·항목 코드 목록(catalog.json)도 만든다 (코드 확인용)")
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
            data["fx"][name] = series(key, FX_TABLE, "D", d0, d1, code, session=s)
        except Exception as e:
            notes.append(f"환율 {name}: {type(e).__name__} {str(e)[:80]}")
    try:
        data["rate"] = series(key, RATE_TABLE, "D", d0, d1, RATE_ITEM, session=s)
    except Exception as e:
        notes.append(f"기준금리: {type(e).__name__} {str(e)[:80]}")
    try:
        data["key_stats"] = [{"class": r.get("CLASS_NAME"), "name": r.get("KEYSTAT_NAME"), "value": r.get("DATA_VALUE"),
                              "cycle": r.get("CYCLE"), "unit": r.get("UNIT_NAME")} for r in call(key, "KeyStatisticList", start=1, end=200, session=s)]
    except Exception as e:
        notes.append(f"100대 지표: {type(e).__name__} {str(e)[:80]}")
    m1 = now.strftime("%Y%m")
    m0 = f"{now.year - (MONTHS // 12) - (1 if now.month <= MONTHS % 12 else 0)}{(now.month - MONTHS % 12 - 1) % 12 + 1:02d}"
    data["bsi"] = {}
    for code, name in BSI_INDUSTRIES.items():
        row = {"name": name}
        for tag, (table, item) in (("act", BSI_ACT), ("out", BSI_OUT)):
            try:
                row[tag] = series(key, table, "M", m0, m1, item, code, session=s)
            except Exception as e:
                notes.append(f"BSI {name} {tag}: {type(e).__name__} {str(e)[:60]}")
        data["bsi"][code] = row
    for tag, table, items, extra in (("ppi", PPI_TABLE, PPI_ITEMS, ()), ("xpi", XPI_TABLE, XPI_ITEMS, ("W",)), ("mpi", MPI_TABLE, MPI_ITEMS, ("W",))):
        data[tag] = {}
        for code, name in items.items():
            try:
                data[tag][code] = {"name": name, "s": series(key, table, "M", m0, m1, code, *extra, session=s)}
            except Exception as e:
                notes.append(f"{tag} {name}: {type(e).__name__} {str(e)[:60]}")
    data["notes"] = notes
    with open(os.path.join(args.out, "econ.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    if args.catalog:  # 코드 확인용 (평소엔 안 만듦)
        try:
            cat = build_catalog(key, s)
            with open(os.path.join(args.out, "catalog.json"), "w", encoding="utf-8") as f:
                json.dump(cat, f, ensure_ascii=False, indent=1)
            print(f"통계표 목록 {cat['tables_total']}개 중 후보 {len(cat['tables'])}개")
        except Exception as e:
            print(f"통계표 목록 실패: {type(e).__name__}")
    print("환율 " + ", ".join(f"{k} {len(v)}일" for k, v in data["fx"].items()) + f" · 기준금리 {len(data['rate'])} · 100대 지표 {len(data['key_stats'])}"
          f" · BSI {sum(1 for v in data['bsi'].values() if v.get('act'))}업종 · 생산자물가 {len(data['ppi'])} · 수출물가 {len(data['xpi'])} · 수입물가 {len(data['mpi'])} · 참고 {len(notes)}")
    for n in notes:
        print("  " + n)


if __name__ == "__main__":
    main()
