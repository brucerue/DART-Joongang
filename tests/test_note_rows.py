"""note_rows: 가짜 응답으로 보고서 고르기·원문 표에서 줄 찾기(연결/별도·단위·머리글)·매출 받기 확인"""
import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import note_rows as nr

XML = """<DOCUMENT><TITLE ATOC="Y">3. 연결재무제표 주석</TITLE>
<P>판매비와관리비 (단위 : 백만원)</P>
<TABLE><TR><TH>구 분</TH><TH>당기</TH><TH>전기</TH></TR>
<TR><TD>급여</TD><TD>100</TD><TD>90</TD></TR>
<TR><TD>가 나 비</TD><TD>1,234</TD><TD>567</TD></TR></TABLE>
<TITLE ATOC="Y">5. 재무제표 주석</TITLE>
<TABLE><TR><TD>(단위: 천원)</TD></TR><TR><TH>구분</TH><TH>당기</TH></TR>
<TR><TD>가나비</TD><TD>(12)</TD></TR><TR><TD>본문에 가나비 언급</TD><TD>1</TD></TR></TABLE>
<TABLE><TR><TD>다른 표</TD><TD>가나비</TD></TR></TABLE></DOCUMENT>"""

rows = nr.find_rows(XML, ["가나비"])
assert [r["note"] for r in rows] == ["연결", "별도", "별도"], rows
assert rows[0]["cells"] == ["가 나 비", "1,234", "567"] and rows[0]["unit"] == "백만원", rows[0]
assert rows[0]["head"][0] == ["구 분", "당기", "전기"] and rows[0]["title"] == "3. 연결재무제표 주석"
assert rows[1]["cells"] == ["가나비", "(12)"] and rows[1]["unit"] == "천원", rows[1]
assert len(rows) == 3  # 첫 칸에 낱말이 없는 '다른 표' 줄은 뺌


class Res:
    def __init__(self, jo=None, content=b""):
        self._jo, self.content = jo, content

    def json(self):
        return self._jo


calls = []


def fake_get(url, params=None, timeout=None):
    calls.append((url.rsplit("/", 1)[-1], dict(params)))
    if url == nr.LIST_URL:
        return Res({"status": "000", "total_page": 1, "list": [
            {"report_nm": "사업보고서 (2025.12)", "rcept_no": "20260320000001"},
            {"report_nm": "[기재정정]사업보고서 (2025.12)", "rcept_no": "20260401000009"},
            {"report_nm": "분기보고서 (2026.09)", "rcept_no": "20261114000002"},
            {"report_nm": "반기보고서 (2026.06)", "rcept_no": "20260814000003"}]})
    if url == nr.DOC_URL:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(params["rcept_no"] + ".xml", XML.encode("utf-8"))
        return Res(content=buf.getvalue())
    return Res({"status": "000", "list": [
        {"fs_div": "CFS", "account_nm": "매출액", "thstrm_amount": "1,000", "frmtrm_amount": "900"},
        {"fs_div": "CFS", "account_nm": "영업이익", "thstrm_amount": "10"}]})


nr.time.sleep = lambda s: None
data = nr.collect("k", ["00000001"], ["가나비"], ["2025.12", "2026.09", "2024.12"], get=fake_get)
d = data["00000001"]
assert d["2025.12"]["rcept"] == "20260401000009", d["2025.12"]  # 정정본(접수번호 큰 것)
assert d["2026.09"]["rcept"] == "20261114000002" and len(d["2026.09"]["rows"]) == 3
assert d["2024.12"] == {"error": "보고서 없음"}
assert d["2025.12"]["revenue"] == [{"fs": "CFS", "nm": "매출액", "th": "1,000", "fr": "900", "bf": "", "th_add": "", "fr_add": ""}]
acnt = [p for u, p in calls if u == "fnlttSinglAcnt.json"]
assert [(p["bsns_year"], p["reprt_code"]) for p in acnt] == [("2025", "11011"), ("2026", "11014")], acnt

for bad in (["--corps", "1", "--words", "x", "--reports", "2025.12", "--out", "/tmp/x"],
            ["--corps", "00000001", "--words", "x", "--reports", "2025.11", "--out", "/tmp/x"]):
    try:
        nr.main(bad)
        raise AssertionError("입력 확인이 빠짐")
    except SystemExit as e:
        assert "입력 확인" in str(e)
print("ok test_note_rows")
