"""AI 검색(재무·공시) 공통 계산 (화면 없음).

AI는 질문을 '조회 조건'으로 바꾸거나 원문에서 '그대로 옮긴 글'을 고르기만 한다.
여기 함수들은 AI가 준 조건을 허용된 값으로 걸러내고, AI가 옮겼다는 숫자가 원문에 정말 있는지(그리고 단위와 항목 이름까지 맞는지) 확인한다.
"""
import re
from datetime import date, datetime, timedelta


def pick_known(values, allowed, limit=None):
    """AI가 준 목록 중 허용된 값만, 순서 유지·중복 제거"""
    out = []
    for v in values or []:
        v = str(v).strip()
        if v in allowed and v not in out:
            out.append(v)
    return out[:limit] if limit else out


def clean_names(values, limit):
    """회사명 목록: 공백 정리, 빈 값·중복 제거, 최대 limit개"""
    out = []
    for v in values or []:
        v = re.sub(r"\s+", " ", str(v)).strip()
        if v and v not in out:
            out.append(v)
    return out[:limit]


def year_range(start, end, lo, hi, default_end, default_span, max_span):
    """AI가 준 연도 -> (시작, 끝). 이상하면 기본값(default_end에서 default_span년), 너무 길면 끝에서 max_span년만"""
    def as_year(v):
        try:
            y = int(str(v).strip()[:4])
        except (TypeError, ValueError):
            return None
        return y if lo <= y <= hi else None

    s, e = as_year(start), as_year(end)
    if e is None:
        e = default_end
    if s is None:
        s = e - default_span + 1
    if s > e:
        s, e = e, s
    s = max(s, lo, e - max_span + 1)
    return s, e


def as_date(v):
    try:
        return datetime.strptime(str(v).strip()[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def date_range(start, end, today, default_days=30, max_days=366):
    """AI가 준 날짜 -> (시작, 끝). 끝은 오늘을 넘지 않고, 기간은 max_days까지"""
    e = as_date(end) or today
    e = min(e, today)
    s = as_date(start) or (e - timedelta(days=default_days - 1))
    if s > e:
        s, e = e, s
    s = max(s, e - timedelta(days=max_days - 1))
    return s, e


def squash(text):
    """비교용: 공백·표 구분자를 모두 없앤 글"""
    return re.sub(r"[\s|]+", "", str(text or ""))


def value_in(value, text):
    """뽑은 값이 원문에 있는지. 숫자가 있으면 숫자 덩어리(쉼표 포함)가 원문에 그대로 있어야 한다"""
    v = str(value or "").strip()
    if not v:
        return False
    body = squash(text)
    if squash(v) in body:
        return True
    nums = re.findall(r"\d[\d,.]*\d|\d", v)
    return bool(nums) and all(n in body for n in nums) and len("".join(nums)) >= 3


NUM_RE = r"\d[\d,]*(?:\.\d+)?"
UNIT_RE = r"(조원|조|억원|억|백만원|천만원|천원|만원|원|%|퍼센트|배|달러|USD|주|명)"
_UNIT_NORM = {"조원": "조", "억원": "억", "퍼센트": "%", "USD": "달러"}


def _unit(u):
    return _UNIT_NORM.get(u, u) if u else None


def split_value(value):
    """'1,234억원' -> ('1,234', '억'). 숫자가 하나가 아니면(1조2,345억원 등) None"""
    v = squash(value)
    nums = re.findall(NUM_RE, v)
    if len(nums) != 1:
        return None
    m = re.search(f"({NUM_RE}){UNIT_RE}?", v)
    return m.group(1), _unit(m.group(2))


def _spots(num, body):
    """원문(squash)에서 숫자 덩어리가 통째로 나온 자리들 (더 긴 숫자의 일부는 뺌)"""
    rx = re.compile(r"(?<![\d,.])" + re.escape(num) + r"(?![\d]|[,.]\d)")
    return [(m.start(), m.end()) for m in rx.finditer(body)]


def unit_ok(value, text):
    """뽑은 값에 단위가 붙어 있을 때, 원문의 같은 숫자에 '다른' 단위가 분명히 적혀 있으면 False.
    단위 근거: 숫자 바로 뒤 단위 > 같은 줄 바로 앞 칸(항목 이름)의 '(단위)'·'단위: …' > 문서 전체의 '단위: …'(하나뿐일 때).
    같은 숫자가 여러 번 나오면 한 곳이라도 맞거나 근거가 없으면 통과(True). 단위 없는 값·숫자가 여러 개인 값은 따지지 않음"""
    sv = split_value(value)
    if not sv or not sv[1]:
        return True
    num, unit = sv
    body = re.sub(r"[ \t\u00a0]+", "", str(text or ""))  # 칸(|)·줄 구분은 남긴다 — 단위 근거를 같은 줄 바로 앞 칸에서만 찾으려고
    spots = _spots(num, body)
    if not spots:
        return True  # 숫자 자체 확인은 value_in이 한다
    declared = {_unit(u) for u in re.findall(r"단위[:：]?\(?" + UNIT_RE, body)}
    for a, b in spots:
        after = re.match(UNIT_RE, body[b:b + 4])
        if after:
            got = _unit(after.group(1))
        else:
            line = body[max(0, a - 120):a].split("\n")[-1]
            near = "|".join(line.split("|")[-3:])  # 같은 줄, 바로 앞 두 칸(항목 이름 칸)까지
            hints = re.findall(r"\(" + UNIT_RE + r"\)|단위[:：]?\(?" + UNIT_RE, near)
            got = _unit(hints[-1][0] or hints[-1][1]) if hints else (next(iter(declared)) if len(declared) == 1 else None)
        if got is None or got == unit:
            return True
    return False


def label_near(value, label, text, before=300, after=80):
    """원문에서 그 숫자가 항목 이름 근처(앞 300자·뒤 80자)에 나오는지. 항목 이름이 원문에 아예 없으면 판단하지 않음(None)"""
    sv = split_value(value)
    nums = [sv[0]] if sv else re.findall(NUM_RE, squash(value))
    body = squash(text)
    lab = squash(label)
    words = {lab} | {w for w in re.split(r"[·,/()\[\]]", lab) if len(w) >= 2}
    labs = [m.start() for w in words if w for m in re.finditer(re.escape(w), body)]
    if not labs or not nums:
        return None
    spots = [a for n in nums for a, _ in _spots(n, body)]
    return any(-after <= q - p <= before for q in spots for p in labs)


def check_value(value, text, label=None):
    """AI가 원문에서 옮겼다는 값 검사 -> (확인됨, 사유). 사유: '' / '원문에 없음' / '단위 다름' / '항목 근처에 없음'"""
    if not value_in(value, text):
        return False, "원문에 없음"
    if not unit_ok(value, text):
        return False, "단위 다름"
    if label and label_near(value, label, text) is False:
        return False, "항목 근처에 없음"
    return True, ""


UNIT_WORDS = (("조원", 1e12), ("억원", 1e8), ("백만원", 1e6), ("천원", 1e3), ("만원", 1e4), ("원", 1))


def parse_won(value):
    """'123,456,789,000' / '1조2,345억원' / '3,000억원' / '1,234백만원' -> 원 단위 숫자. 못 읽으면 None.
    달러 등 원화가 아닌 금액은 None (합계에 섞지 않는다)"""
    v = str(value or "").replace(" ", "")
    if not v or re.search(r"USD|US\$|\$|달러|EUR|유로|엔|JPY|위안|CNY", v, re.I):
        return None
    total, found = 0.0, False
    for word, mult in (("조", 1e12), ("억", 1e8)):
        m = re.search(r"([\d,.]+)" + word, v)
        if m:
            try:
                total += float(m.group(1).replace(",", "")) * mult
                found = True
            except ValueError:
                return None
            v = v.replace(m.group(0), "", 1)
    if found:
        rest = re.match(r"([\d,]+)만", v)
        if rest:
            total += float(rest.group(1).replace(",", "")) * 1e4
        return total
    m = re.match(r"^([\d,]+(?:\.\d+)?)(백만원|천원|만원|원)?$", v)
    if not m:
        return None
    mult = dict(UNIT_WORDS).get(m.group(2) or "원", 1)
    try:
        return float(m.group(1).replace(",", "")) * mult
    except ValueError:
        return None


def match_report(name, keywords):
    """보고서명(공백·괄호 무시)에 낱말 중 하나라도 들어 있는지"""
    key = re.sub(r"[\s·ㆍ()\[\]]", "", str(name).lower())
    return any(re.sub(r"[\s·ㆍ()\[\]]", "", str(k).lower()) in key for k in keywords if str(k).strip())
