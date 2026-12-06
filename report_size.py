"""정기보고서 분량 재기 (손으로 실행, 공개 자료): DART API로 사업보고서 원문(document.xml)을 받아 글자 수·표 수·장별 분량을 센다.
DART 원문은 웹 문서라 'PDF 쪽수'가 정해져 있지 않다 — 쪽수는 글자 수로 어림한 값(A4 한 쪽 약 1,500~2,000자)만 함께 적는다.
필요한 환경변수: DART_API_KEY
사용: python report_size.py --corp 00126380 --years 2025,2024
"""
import argparse, io, os, re, sys, zipfile
import requests

LIST_URL = "https://opendart.fss.or.kr/api/list.json"
DOC_URL = "https://opendart.fss.or.kr/api/document.xml"
TAG = re.compile(r"<[^>]+>")
TABLE = re.compile(r"<TABLE\b", re.I)
TR = re.compile(r"<TR\b", re.I)
SEC = re.compile(r"<TITLE\b[^>]*>(.*?)</TITLE>", re.S | re.I)
ROMAN = re.compile(r"^(?:[IVX]+|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+)\s*\.")


def find_report(key, corp, year):
    """사업연도 year의 사업보고서(정정 전 원본 우선, 없으면 정정) 접수번호"""
    r = requests.get(LIST_URL, params={"crtfc_key": key, "corp_code": corp, "bgn_de": f"{year + 1}0101", "end_de": f"{year + 1}1231",
                                       "pblntf_detail_ty": "A001", "page_count": 100}, timeout=30).json()
    rows = [x for x in r.get("list", []) if f"({year}.12)" in x.get("report_nm", "")]
    rows.sort(key=lambda x: ("정정" in x["report_nm"], x["rcept_no"]))
    return rows[0] if rows else None


def measure(key, rno):
    z = zipfile.ZipFile(io.BytesIO(requests.get(DOC_URL, params={"crtfc_key": key, "rcept_no": rno}, timeout=120).content))
    out = []
    for name in z.namelist():
        raw = z.read(name).decode("utf-8", "replace")
        text = re.sub(r"\s+", " ", TAG.sub(" ", raw))
        secs = []
        parts = re.split(r"(<TITLE\b[^>]*>.*?</TITLE>)", raw, flags=re.S | re.I)
        cur = "(머리)"
        for p in parts:
            m = SEC.match(p)
            if m:
                cur = re.sub(r"\s+", " ", TAG.sub("", m.group(1))).strip()
                continue
            n = len(re.sub(r"\s+", "", TAG.sub("", p)))
            if n:
                secs.append((cur, n, len(TABLE.findall(p))))
        out.append({"file": name, "chars": len(text.replace(" ", "")), "tables": len(TABLE.findall(raw)), "rows": len(TR.findall(raw)), "secs": secs})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corp", required=True)
    ap.add_argument("--years", required=True)
    a = ap.parse_args()
    key = os.environ.get("DART_API_KEY", "").strip()
    if not key:
        sys.exit("DART_API_KEY가 없어요")
    for y in [int(x) for x in a.years.split(",") if x.strip()]:
        rep = find_report(key, a.corp, y)
        if not rep:
            print(f"{y} 사업연도: 사업보고서를 찾지 못함")
            continue
        files = measure(key, rep["rcept_no"])
        main_f = next((f for f in files if re.fullmatch(r"\d{14}\.xml", f["file"])), max(files, key=lambda f: f["chars"]))  # 본문 = 접수번호.xml (첨부는 _번호가 붙음)
        tot = sum(f["chars"] for f in files)
        print(f"== {rep['corp_name']} {rep['report_nm']} (접수 {rep['rcept_dt']}, {rep['rcept_no']})")
        print(f"   파일 {len(files)}개(본문 + 첨부 감사보고서 등) · 전체 글자(공백 제외) {tot:,}자 · 표 {sum(f['tables'] for f in files):,}개 · 표 줄 {sum(f['rows'] for f in files):,}줄")
        print(f"   본문만: {main_f['chars']:,}자 · 표 {main_f['tables']:,}개 → A4 어림 {main_f['chars'] // 2000:,}~{main_f['chars'] // 1500:,}쪽 (표가 많아 실제 PDF는 더 길 수 있음)")
        agg = {}
        for name, n, t in main_f["secs"]:
            top = name if ROMAN.match(name) else None
            if top:
                agg[top] = [n, t]
                last = top
            elif agg:
                agg[last][0] += n
                agg[last][1] += t
        print("   파일: " + ", ".join(f"{f['file']} {f['chars']:,}자" for f in files))
        for name, (n, t) in agg.items():
            print(f"   - {name[:30]}: {n:,}자 ({n / max(main_f['chars'], 1) * 100:.0f}%) · 표 {t}개")


if __name__ == "__main__":
    main()
