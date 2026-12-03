"""AI가 원문에서 옮긴 값 검사: 숫자 + 단위(숫자 뒤·같은 줄 항목 칸·문서 '단위:') + 항목 근처 (가짜 원문, 실서버 접속 없음)"""
import pathlib as _pl
import os, sys
REPO = str(_pl.Path(__file__).resolve().parents[1])
sys.path.insert(0, REPO)
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "fake")
import ai_search as ais
import news_digest as nd
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)

DOC = ("단일판매ㆍ공급계약체결 | 계약금액(원) | 1,234,500,000,000 | 최근 매출액 대비(%) | 12.3 | 계약기간 2026-11-01 ~ 2028-12-31\n"
       "기타 투자금 1,234 백만원 | 신주의 수 | 5,000,000")
TABLE = "(단위 : 백만원)\n매출액 | 1,000 | 영업이익 | 50\n" + "기타 " * 200 + "\n순이익 | 777"

check(ais.check_value("1,234,500,000,000원", DOC, "계약금액") == (True, ""), "항목 칸의 (원)과 같은 단위 → 확인")
check(ais.check_value("12.3%", DOC, "최근 매출액 대비") == (True, ""), "항목 칸의 (%)와 같은 단위 → 확인")
check(ais.check_value("1,234억원", DOC, "투자금") == (False, "단위 다름"), "원문은 1,234백만원인데 1,234억원 → 단위 다름")
check(ais.check_value("1,234백만원", DOC, "투자금")[0], "숫자 바로 뒤 같은 단위 → 확인")
check(ais.check_value("5,000,000주", DOC, "신주의 수")[0], "원문에 단위 근거가 없으면 통과(앞 줄의 (%)를 근거로 쓰지 않음)")
check(ais.check_value("12.3억원", DOC, "매출액 대비") == (False, "단위 다름"), "12.3(%)을 12.3억원으로 → 단위 다름")
check(ais.check_value("9,999원", DOC, "계약금액") == (False, "원문에 없음"), "원문에 없는 숫자 → 원문에 없음")
check(ais.check_value("1,000백만원", TABLE, "매출액")[0], "표 머리글 '(단위 : 백만원)'과 같으면 확인")
check(ais.check_value("1,000억원", TABLE, "매출액") == (False, "단위 다름"), "표 머리글 단위와 다르면 단위 다름")
check(ais.check_value("1,000", TABLE, "매출액")[0], "단위 없이 옮긴 값은 숫자·항목만 본다")
check(ais.check_value("777", TABLE, "매출액") == (False, "항목 근처에 없음"), "다른 항목(순이익) 줄의 숫자를 매출액으로 → 항목 근처에 없음")
check(ais.check_value("777", TABLE, "자본총계")[0], "항목 이름이 원문에 아예 없으면 항목 판단은 하지 않음")
check(ais.value_in("1,234백만원", DOC) and not ais.value_in("2,345", "1,234,500"), "기존 value_in 동작 유지")
check(ais.split_value("1조2,345억원") is None and ais.unit_ok("1조2,345억원", DOC), "숫자가 여러 개인 값은 단위 판단 안 함")

# 텔레그램 공시 한 줄 요약도 단위까지
check(nd.summary_ok("계약금액 1,234,500,000,000원, 매출 대비 12.3%", DOC), "요약: 숫자·단위가 원문과 같으면 통과")
check(not nd.summary_ok("투자 1,234억원", DOC), "요약: 1,234백만원을 1,234억원으로 쓰면 버림")
check(nd.summary_ok("신주 5,000,000주 발행", DOC), "요약: 원문에 단위 근거가 없는 숫자+단위는 통과")
check(not nd.summary_ok("계약금액 9,999원", DOC), "요약: 원문에 없는 숫자는 버림(기존)")

print(f"\n{'통과' if not fails else '실패'}: {len(fails)}건")
sys.exit(1 if fails else 0)
