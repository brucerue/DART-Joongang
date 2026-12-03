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


def probe(key, out, fname="regional_catalog.json", name_re=NAME_RE):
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
    tables = [t for t in found.values() if name_re.search(str(t["name"])) and str(t.get("end") or "") >= "2022"]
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
    with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
        json.dump({"tables": tables, "all_found": len(found), "notes": notes}, f, ensure_ascii=False, indent=1)
    print(f"후보 통계표 {len(tables)}개(전체 검색 {len(found)}) · 항목 확인 {sum(1 for t in tables if t.get('objs'))} · 참고 {len(notes)}")


SIDO = ["00", "11", "21", "22", "23", "24", "25", "26", "29", "31", "32", "33", "34", "35", "36", "37", "38", "39"]
MFG = ["C"] + [f"C{n}" for n in range(10, 35)]  # 제조업 + 중분류(10~34)
# (파일 이름, 설명, 기관, 표, 항목, [분류1, 분류2, ...], 주기, 최근 몇 개)
JOBS = [
    ("1_GRDP_경제활동별", "시도별 경제활동별 지역내총생산(명목·실질, 백만원)", "101", "DT_1C91", ["T1", "T2"], [SIDO, "ALL"], "Y", 5),
    ("2_제조업_시도x업종", "광업·제조업조사 시도×업종 사업체수·출하액·생산액·부가가치(10인 이상)", "101", "DT_1FS1104", ["T01", "T02", "T07", "T08"], [SIDO, ["0"] + MFG], "Y", 5),
    ("3_생산지수_시도x업종_월별", "시도/산업별 광공업생산지수(원지수, 2020=100)", "101", "DT_1F02001", ["T10"], [SIDO, MFG], "M", 25),
    ("4_사업체_종사자_시도x산업", "전국사업체조사 시도×산업대분류 사업체수·종사자수", "101", "DT_1K52F01", ["T1", "T2"], [SIDO, ["0"] + list("ABCDEFGHIJKLMNOPQRSTU"), ["0"]], "Y", 5),
]
PROBE2_WORDS = ("지역별고용조사 시도 직업별 취업자", "시도 산업별 취업자", "시도별 직업별 취업자", "주민등록인구 시도 연령별", "고령인구비율 시도",
                "시도별 1인당 진료비", "건강보험 시도별 진료비", "지역사회건강조사 비만율", "비만율 시도")
COLS = ["C1", "C1_NM", "C2", "C2_NM", "C3", "C3_NM", "ITM_ID", "ITM_NM", "UNIT_NM", "PRD_DE", "DT"]


def collect(key, out):
    import csv
    s = requests.Session()
    summary, notes = [], []
    for name, desc, org, tbl, itm, objs, prd, n in JOBS:
        try:
            rows = kd.data(key, org, tbl, itm, objs, prd=prd, n=n, session=s)
        except Exception as e:
            notes.append(f"{name}: {type(e).__name__} {str(e)[:100]}")
            continue
        with open(os.path.join(out, f"{name}.csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["시도코드", "시도", "분류코드", "분류", "분류2코드", "분류2", "항목코드", "항목", "단위", "시점", "값"])
            for r in rows:
                w.writerow([r.get(c, "") for c in COLS])
        prds = sorted({r.get("PRD_DE") for r in rows})
        summary.append({"파일": f"{name}.csv", "설명": desc, "통계표": tbl, "줄 수": len(rows), "기간": f"{prds[0]}~{prds[-1]}" if prds else "-"})
    # 수업 과제용 후보 통계표(고용·고령·진료비·비만율) 코드 확인
    global PROBE_WORDS
    PROBE_WORDS = PROBE2_WORDS
    probe(key, out, fname="catalog_health_jobs.json", name_re=re.compile(r"취업자|인구|고령|진료비|비만"))
    with open(os.path.join(out, "README.json"), "w", encoding="utf-8") as f:
        json.dump({"받은 때": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "출처": "통계청 KOSIS OpenAPI", "파일": summary, "참고": notes}, f, ensure_ascii=False, indent=1)
    print("받음: " + " · ".join(f"{x['파일']} {x['줄 수']}줄({x['기간']})" for x in summary) + f" · 참고 {len(notes)}")
    for nt in notes:
        print("  " + nt)


# 시도 17행 기초 통계(직업 구성·고령인구·비만율·진료비): 표마다 항목·주기를 먼저 읽고 전부(ALL) 받아 원자료로 저장 → 엑셀은 따로 만든다
CLASS_TABLES = [
    ("c1_직업별취업자_지역별고용조사", "101", "DT_1ES3B06J"),
    ("c2_직업별취업자_경활", "101", "DT_1DA7E34S_NEW"),
    ("c3_고령인구비율", "101", "DT_1YL20631"),
    ("c4_비만율_자가보고", "177", "DT_H_OBE_OBE"),
    ("c5_진료현황_시도", "350", "TX_35003_A004"),  # 건보공단 지역별 의료이용통계(거주지 기준)
    ("c6_진료현황_시도x연령", "350", "TX_35003_A008"),
    ("c7_진료형태별_시도", "101", "DT_1YL202115E"),
]
CARE_WORDS = ("시도별 1인당 진료비", "지역별 의료이용통계", "시도별 건강보험 진료실적", "시군구별 건강보험 진료실적", "지역별 진료비",
              "시도별 진료실인원", "건강보험 지역별 1인당 진료비", "시도별 요양급여비용", "지역별 건강보험 적용인구 진료비", "시·군·구별 진료비")


def table_meta(key, org, tbl, s):
    m = kd.meta(key, org, tbl, "ITM", s)
    objs = {}
    for x in (m if isinstance(m, list) else []):
        objs.setdefault(str(x.get("OBJ_ID")), {"name": x.get("OBJ_NM"), "codes": []})["codes"].append([x.get("ITM_ID"), x.get("ITM_NM")])
    prd = []
    try:
        pm = kd.meta(key, org, tbl, "PRD", s)
        prd = sorted({str(x.get("PRD_SE")) for x in pm if isinstance(x, dict) and x.get("PRD_SE")}) if isinstance(pm, list) else []
    except Exception:
        pass
    return objs, prd


def fetch_all(key, org, tbl, s, n=4):
    import csv
    objs, prds = table_meta(key, org, tbl, s)
    levels = [k for k in objs if k != "ITEM"]
    rows, err = [], ""
    for prd in (prds or []) + [p for p in ("Y", "H", "Q", "M") if p not in prds]:
        try:
            rows = kd.data(key, org, tbl, "ALL", ["ALL"] * max(1, len(levels)), prd=prd, n=n, session=s)
        except Exception as e:
            err = f"{prd}: {type(e).__name__} {str(e)[:80]}"
            continue
        if rows:
            break
    return objs, prds, rows, err


def collect_class(key, out, only_care=False):
    import csv
    s = requests.Session()
    found, seen = {}, {}
    for w in CARE_WORDS:
        try:
            for r in kd.search(key, w, s):
                nm = str(r.get("TBL_NM"))
                if re.search(r"진료|급여비|의료이용", nm) and str(r.get("END_PRD_DE") or "") >= "2021":
                    seen.setdefault(r.get("TBL_ID"), [r.get("ORG_ID"), nm, r.get("STRT_PRD_DE"), r.get("END_PRD_DE"), w])
                    if re.search(r"시도|시·도|지역|시군구|시·군·구", nm) and not re.search(r"장애|암 |상병", nm):
                        found.setdefault((r.get("ORG_ID"), r.get("TBL_ID")), nm)
        except Exception:
            pass
    with open(os.path.join(out, "class17_care_catalog.json"), "w", encoding="utf-8") as f:
        json.dump(seen, f, ensure_ascii=False, indent=1)
    tables = list(CLASS_TABLES) + ([(f"c9_진료비_{i}", o, t) for i, (o, t) in enumerate(list(found)[:8], 1)] if only_care else [])
    info, cols = [], ["C1", "C1_NM", "C2", "C2_NM", "C3", "C3_NM", "C4", "C4_NM", "ITM_ID", "ITM_NM", "UNIT_NM", "PRD_SE", "PRD_DE", "DT"]
    for name, org, tbl in tables:
        try:
            objs, prds, rows, err = fetch_all(key, org, tbl, s)
        except Exception as e:
            info.append({"파일": name, "통계표": f"{org}/{tbl}", "오류": f"{type(e).__name__} {str(e)[:80]}"})
            continue
        if rows:
            with open(os.path.join(out, f"{name}.csv"), "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(cols + ["TBL_NM"])
                for r in rows:
                    w.writerow([r.get(c, "") for c in cols] + [r.get("TBL_NM", "")])
        info.append({"파일": name, "통계표": f"{org}/{tbl}", "표 이름": found.get((org, tbl)) or (rows[0].get("TBL_NM") if rows else ""),
                     "주기": prds, "줄 수": len(rows), "기간": sorted({r.get("PRD_DE") for r in rows})[-4:] if rows else [],
                     "분류": {k: {"name": v["name"], "n": len(v["codes"]), "codes": v["codes"][:80]} for k, v in objs.items()}, "오류": err})
    with open(os.path.join(out, "class17_care_meta.json" if only_care else "class17_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"받은 때": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "표": info}, f, ensure_ascii=False, indent=1)
    print("받음: " + " · ".join(f"{x['파일']} {x.get('줄 수', 0)}줄" for x in info))


def find(key, out, words, name_re, fname):
    """검색어로 통계표를 찾아 항목·분류 코드(앞 80개)와 주기까지 적어 둔다 (코드 확인용)"""
    s = requests.Session()
    found = {}
    for w in words:
        try:
            for r in kd.search(key, w, s):
                k = (r.get("ORG_ID"), r.get("TBL_ID"))
                if k[1] and k not in found and re.search(name_re, str(r.get("TBL_NM"))) and str(r.get("END_PRD_DE") or "") >= "2024":
                    found[k] = {"org": k[0], "tbl": k[1], "name": r.get("TBL_NM"), "word": w, "start": r.get("STRT_PRD_DE"), "end": r.get("END_PRD_DE")}
        except Exception:
            pass
    tables = list(found.values())
    for t in tables[:60]:
        try:
            objs, prds = table_meta(key, t["org"], t["tbl"], s)
            t["prd"] = prds
            t["objs"] = {k: {"name": v["name"], "n": len(v["codes"]), "codes": v["codes"][:80]} for k, v in objs.items()}
        except Exception as e:
            t["meta_err"] = f"{type(e).__name__} {str(e)[:80]}"
    with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
        json.dump(tables, f, ensure_ascii=False, indent=1)
    print(f"찾은 통계표 {len(tables)}개 · 코드 확인 {sum(1 for t in tables if t.get('objs'))}")

# 수업 과제 변수 추가(시군구): 지역사회건강조사 걷기·신체활동·음주·흡연, 국세청 시군구 근로소득 → 표를 찾아 원자료까지 받는다
VAR_WORDS = {
    "v1_걷기실천율": ("시·군·구별 걷기실천율", "걷기 실천율 시군구", "지역사회건강조사 걷기"),
    "v2_신체활동": ("시·군·구별 중등도 이상 신체활동 실천율", "중등도이상 신체활동 실천율", "신체활동 실천율 시군구"),
    "v3_고위험음주": ("시·군·구별 고위험음주율", "고위험음주율", "월간음주율 시군구"),
    "v4_흡연": ("시·군·구별 현재흡연율", "현재흡연율", "일반담배 현재흡연율 시군구"),
    "v5_근로소득": ("시군구별 근로소득 연말정산", "근로소득 연말정산 신고현황 시군구", "주소지별 근로소득", "시군구 근로소득", "1인당 근로소득"),
}
VAR_RE = {"v1_걷기실천율": r"걷기", "v2_신체활동": r"신체활동", "v3_고위험음주": r"고위험음주|월간음주", "v4_흡연": r"흡연",
          "v5_근로소득": r"근로소득"}


def collect_vars(key, out):
    import csv
    s = requests.Session()
    cat, info = {}, []
    cols = ["C1", "C1_NM", "C2", "C2_NM", "C3", "C3_NM", "C4", "C4_NM", "ITM_ID", "ITM_NM", "UNIT_NM", "PRD_SE", "PRD_DE", "DT"]
    for name, words in VAR_WORDS.items():
        found = {}
        for w in words:
            try:
                for r in kd.search(key, w, s):
                    nm = str(r.get("TBL_NM"))
                    k = (r.get("ORG_ID"), r.get("TBL_ID"))
                    if k[1] and k not in found and re.search(VAR_RE[name], nm) and str(r.get("END_PRD_DE") or "") >= "2023":
                        found[k] = {"org": k[0], "tbl": k[1], "name": nm, "word": w, "start": r.get("STRT_PRD_DE"), "end": r.get("END_PRD_DE")}
            except Exception:
                pass
        cat[name] = list(found.values())
        # 시군구 표만, 앞 3개까지 받는다 (원자료 그대로, 고르는 건 나중에)
        pick = [t for t in found.values() if re.search(r"시.?군.?구|시군구|주소지", t["name"])][:3]
        for i, t in enumerate(pick, 1):
            fn = f"{name}_{i}"
            try:
                objs, prds, rows, err = fetch_all(key, t["org"], t["tbl"], s)
                if not rows:
                    objs, prds, rows, err = fetch_all(key, t["org"], t["tbl"], s, n=1)
            except Exception as e:
                info.append({"파일": fn, "통계표": f"{t['org']}/{t['tbl']}", "표 이름": t["name"], "오류": f"{type(e).__name__} {str(e)[:80]}"})
                continue
            if rows:
                with open(os.path.join(out, f"{fn}.csv"), "w", encoding="utf-8-sig", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(cols + ["TBL_NM"])
                    for r in rows:
                        w.writerow([r.get(c, "") for c in cols] + [r.get("TBL_NM", "")])
            info.append({"파일": fn, "통계표": f"{t['org']}/{t['tbl']}", "표 이름": t["name"], "주기": prds, "줄 수": len(rows),
                         "기간": sorted({r.get("PRD_DE") for r in rows})[-4:] if rows else [],
                         "분류": {k: {"name": v["name"], "n": len(v["codes"]), "codes": v["codes"][:40]} for k, v in objs.items()}, "오류": err})
    with open(os.path.join(out, "vars_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"받은 때": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "표": info, "찾은 표": cat}, f, ensure_ascii=False, indent=1)
    print("찾은 표 " + " · ".join(f"{k} {len(v)}" for k, v in cat.items()) + " | 받음: " + " · ".join(f"{x['파일']} {x.get('줄 수', 0)}줄" for x in info))


# 새 주제 후보(고령화·의료 수요·근골격·정신건강·산업·혼인) 시군구 표가 있는지 이름만 훑는다 → topic_catalog.json
TOPIC_WORDS = ("시·군·구별 관절염 진단 경험률", "관절염 시군구", "시·군·구별 주관적 건강수준 인지율", "시·군·구별 미충족의료율", "연간 미충족의료율",
               "시·군·구별 우울감 경험률", "시·군·구별 스트레스 인지율", "삶의 만족도 시군구", "주관적 행복감", "행복지수",
               "시·군·구별 고혈압 진단 경험률", "시·군·구별 당뇨병 진단 경험률", "저작불편호소율", "낙상 경험률", "시·군·구별 건강생활실천율",
               "지역사회건강조사 요통", "지역사회건강조사 근골격", "거북목", "경추", "척추 질환 시군구", "근골격계 질환 진료", "자세",
               "시군구별 주요질환 진료현황", "시군구별 연령별 진료현황", "시군구 1인당 진료비", "시군구별 의료기관 수", "시군구별 의사 수",
               "인구 천명당 의료기관 병상수 시군구", "인구 천명당 의사수 시군구", "시군구 조혼인율", "시군구 혼인율", "시군구 미혼 인구",
               "시군구 산업별 사업체수 종사자수", "시군구 산업대분류 종사자수", "시군구 산업별 취업자", "시군구 직업별 취업자", "노령화지수 시군구",
               "독거노인 비율 시군구", "시군구 기대수명", "건강수명 시군구", "스마트폰 과의존", "시군구 장애인 등록 지체")


def collect_topic(key, out):
    s = requests.Session()
    found, miss = {}, []
    for w in TOPIC_WORDS:
        try:
            rs = kd.search(key, w, s)
        except Exception as e:
            miss.append(f"{w}: {type(e).__name__}")
            continue
        for r in rs:
            k = (r.get("ORG_ID"), r.get("TBL_ID"))
            if k[1] and k not in found and str(r.get("END_PRD_DE") or "") >= "2022":
                found[k] = {"org": k[0], "tbl": k[1], "name": r.get("TBL_NM"), "stat": r.get("STAT_NM"), "word": w,
                            "start": r.get("STRT_PRD_DE"), "end": r.get("END_PRD_DE")}
    tables = list(found.values())
    n = 0
    for t in tables:
        if n >= 70 or not re.search(r"시.?군.?구|시군|진료현황|행복|만족|관절|근골격|척추|요통|혼인|사업체|취업자", str(t["name"])):
            continue
        n += 1
        try:
            objs, prds = table_meta(key, t["org"], t["tbl"], s)
            t["prd"] = prds
            t["objs"] = {k: {"name": v["name"], "n": len(v["codes"]), "codes": v["codes"][:30]} for k, v in objs.items()}
        except Exception as e:
            t["meta_err"] = f"{type(e).__name__} {str(e)[:80]}"
    with open(os.path.join(out, "topic_catalog.json"), "w", encoding="utf-8") as f:
        json.dump({"받은 때": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "tables": tables, "notes": miss}, f, ensure_ascii=False, indent=1)
    print(f"찾은 통계표 {len(tables)}개 · 코드 확인 {n} · 검색 실패 {len(miss)}")


# 과제 「고령화 × 신체 변화 × 의료 수요」 원자료(시군구): 건보공단 지역별 의료이용통계(권역별 표 4개씩) + 지역사회건강조사
AGING_TABLES = [(f"a1_주요질환_{i}", "350", t, 1) for i, t in enumerate(("TX_35003_A039", "TX_35003_A068", "TX_35003_A097", "TX_35003_A126"), 1)] + \
    [(f"a2_연령별진료_{i}", "350", t, 1) for i, t in enumerate(("TX_35003_A035", "TX_35003_A064", "TX_35003_A093", "TX_35003_A122"), 1)] + \
    [(f"a3_관내진료_{i}", "350", t, 1) for i, t in enumerate(("DT_35003_A8", "DT_35003_A16", "DT_35003_A24", "DT_35003_A33"), 1)] + [
    ("k1_미충족의료", "177", "DT_117075_NECE_NTR02", 4), ("k2_저작불편_65세이상", "177", "DT_H_OR_INCONV", 4),
    ("k3_고혈압진단", "177", "DT_HYPER_DOCTOR", 4), ("k4_당뇨진단", "177", "DT_DIA_DOCTOR", 4),
    ("k5_우울감", "177", "DT_H_MENTAL_DEPRESS", 4), ("k6_스트레스", "177", "DT_H_MENTAL_STRESS", 4)]


def collect_aging(key, out):
    import csv
    s = requests.Session()
    info = []
    cols = ["C1", "C1_NM", "C2", "C2_NM", "C3", "C3_NM", "C4", "C4_NM", "ITM_ID", "ITM_NM", "UNIT_NM", "PRD_SE", "PRD_DE", "DT"]
    for name, org, tbl, n in AGING_TABLES:
        try:
            objs, prds, rows, err = fetch_all(key, org, tbl, s, n=n)
        except Exception as e:
            info.append({"파일": name, "통계표": f"{org}/{tbl}", "오류": f"{type(e).__name__} {str(e)[:80]}"})
            continue
        if rows:
            with open(os.path.join(out, f"{name}.csv"), "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(cols + ["TBL_NM"])
                for r in rows:
                    w.writerow([r.get(c, "") for c in cols] + [r.get("TBL_NM", "")])
        info.append({"파일": name, "통계표": f"{org}/{tbl}", "표 이름": rows[0].get("TBL_NM") if rows else "", "주기": prds, "줄 수": len(rows),
                     "기간": sorted({r.get("PRD_DE") for r in rows})[-4:] if rows else [],
                     "분류": {k: {"name": v["name"], "n": len(v["codes"]), "codes": v["codes"][:40]} for k, v in objs.items()}, "오류": err})
    with open(os.path.join(out, "aging_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"받은 때": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "표": info}, f, ensure_ascii=False, indent=1)
    print("받음: " + " · ".join(f"{x['파일']} {x.get('줄 수', 0)}줄" for x in info))


HOUSE_WORDS = ("아파트 평균매매가격 시군구", "평균매매가격", "평균전세가격", "㎡당 평균매매가격", "지역별 평균 매매가격", "주택 매매가격지수 시군구",
               "아파트 매매가격지수", "아파트 전세가격지수", "중위매매가격", "아파트 실거래가격지수", "주택가격동향조사", "부동산 시군구 매매가격")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/regional")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--class17", action="store_true", help="시도 17행 기초 통계(직업·고령·비만율·진료비) 원자료")
    args = ap.parse_args()
    key = os.environ.get("KOSIS_API_KEY", "").strip()
    if not key:
        sys.exit("KOSIS_API_KEY가 없어요")
    os.makedirs(args.out, exist_ok=True)
    if args.probe:
        probe(key, args.out)
        return
    if os.environ.get("FIND") == "vars":
        collect_vars(key, args.out)
        return
    if os.environ.get("FIND") == "topic":
        collect_topic(key, args.out)
        return
    if os.environ.get("FIND") == "aging":
        collect_aging(key, args.out)
        return
    if os.environ.get("FIND") == "house":
        find(key, args.out, HOUSE_WORDS, r"매매|전세|가격|실거래", "house_catalog.json")
        return
    if args.class17:
        collect_class(key, args.out, only_care=os.environ.get("CARE_ONLY") == "1")
        return
    collect(key, args.out)


if __name__ == "__main__":
    main()
