"""경제 지표(econ 브랜치 econ.json: 한국은행 ECOS) 계산 — 화면 없음. 앱 오늘의 현황의 '시장 한 줄'과 섹터 카드 '업황 지표'가 쓴다.

econ.json: fx{이름: [[YYYYMMDD, 값]...]}, rate[[YYYYMMDD, 값]], bsi{업종코드: {name, act[[YYYYMM, 값]], out[[YYYYMM, 값]]}},
           ppi/xpi/mpi{계정코드: {name, s[[YYYYMM, 값]]}} (생산자·수출·수입물가, 2020=100)
"""

FX_ORDER = ("원/달러", "원/100엔", "원/유로", "원/위안")
FX_SHORT = {"원/달러": "달러", "원/100엔": "100엔", "원/유로": "유로", "원/위안": "위안"}
PRICE_NAMES = {"ppi": "생산자물가", "xpi": "수출물가", "mpi": "수입물가"}


def last_two(seq):
    """[[시점, 값], ...] -> (마지막, 그 앞) (없으면 None)"""
    seq = [x for x in (seq or []) if isinstance(x, (list, tuple)) and len(x) == 2]
    return (seq[-1] if seq else None), (seq[-2] if len(seq) > 1 else None)


def market_items(econ):
    """시장 한 줄 -> [{'name','value','diff','date'}] (환율은 전일 대비 원, 기준금리는 %)"""
    out = []
    for name in FX_ORDER:
        cur, prev = last_two((econ.get("fx") or {}).get(name))
        if cur:
            out.append({"name": FX_SHORT.get(name, name), "value": cur[1], "diff": (cur[1] - prev[1]) if prev else None, "date": cur[0], "kind": "fx"})
    cur, prev = last_two(econ.get("rate"))
    if cur:
        out.append({"name": "기준금리", "value": cur[1], "diff": (cur[1] - prev[1]) if prev else None, "date": cur[0], "kind": "rate"})
    return out


def year_ago(seq, ym):
    """월별 시계열에서 ym(YYYYMM)의 1년 전 값 (없으면 None)"""
    want = f"{int(ym[:4]) - 1}{ym[4:]}"
    return next((v for t, v in (seq or []) if t == want), None)


def bsi_line(econ, code):
    """업종 BSI -> {'name','ym','value','diff'(전월比 포인트),'out_ym','out'} 또는 None"""
    row = (econ.get("bsi") or {}).get(code) or {}
    cur, prev = last_two(row.get("act"))
    if not cur:
        return None
    out_cur, _ = last_two(row.get("out"))
    return {"name": row.get("name", code), "ym": cur[0], "value": cur[1], "diff": (cur[1] - prev[1]) if prev else None,
            "out_ym": out_cur[0] if out_cur else None, "out": out_cur[1] if out_cur else None}


def price_line(econ, kind, code):
    """물가지수 -> {'kind','label','name','ym','value','yoy'(전년 같은 달 대비 %)} 또는 None"""
    row = (econ.get(kind) or {}).get(code) or {}
    cur, _ = last_two(row.get("s"))
    if not cur:
        return None
    base = year_ago(row.get("s"), cur[0])
    return {"kind": kind, "label": PRICE_NAMES.get(kind, kind), "name": row.get("name", code), "ym": cur[0], "value": cur[1],
            "yoy": (cur[1] / base - 1) * 100 if base else None}


def sector_indicators(econ, spec):
    """섹터 설정 {'bsi': [업종코드], 'ppi': [...], 'xpi': [...], 'mpi': [...]} -> {'bsi': [...], 'prices': [...]} (자료 없는 항목은 뺌)"""
    bsi = [b for b in (bsi_line(econ, c) for c in spec.get("bsi", [])) if b]
    prices = [p for kind in ("ppi", "xpi", "mpi") for p in (price_line(econ, kind, c) for c in spec.get(kind, [])) if p]
    return {"bsi": bsi, "prices": prices}


def month_label(ym):
    """'202611' -> '11월' (해가 다르면 '25.11월')"""
    return f"{int(ym[4:])}월" if ym and len(ym) >= 6 else ""


TREND_PERIODS = {"1개월": 31, "3개월": 92, "6개월": 183, "1년": 366, "3년": 1096, "5년": 1827, "10년": 3653}


def trend_key(name):
    """화면 이름(달러·100엔·유로·위안·기준금리) -> ('fx', '원/달러') 또는 ('rate', None) (모르면 None)"""
    if name == "기준금리":
        return ("rate", None)
    full = next((k for k, v in FX_SHORT.items() if v == name), None)
    return ("fx", full) if full else None


def trend_rows(econ, name, start=None, end=None):
    """추이 팝업용 시계열 [[YYYYMMDD, 값]] (start·end는 YYYYMMDD, 둘 다 포함)"""
    k = trend_key(name)
    if not k or not econ:
        return []
    seq = econ.get("rate") if k[0] == "rate" else (econ.get("fx") or {}).get(k[1])
    seq = [x for x in (seq or []) if isinstance(x, (list, tuple)) and len(x) == 2]
    return [x for x in seq if (not start or x[0] >= start) and (not end or x[0] <= end)]


def trend_summary(rows):
    """기간 요약 {'first','last','diff','pct','hi','hi_d','lo','lo_d','n'} (없으면 None)"""
    if not rows:
        return None
    first, last = rows[0], rows[-1]
    hi = max(rows, key=lambda x: x[1])
    lo = min(rows, key=lambda x: x[1])
    return {"first": first, "last": last, "diff": last[1] - first[1],
            "pct": (last[1] / first[1] - 1) * 100 if first[1] else None,
            "hi": hi[1], "hi_d": hi[0], "lo": lo[1], "lo_d": lo[0], "n": len(rows)}


def rate_changes(rows):
    """기준금리 변경 시점만 [[YYYYMMDD, 값]] (첫 값 포함)"""
    out = []
    for t, v in rows:
        if not out or abs(out[-1][1] - v) > 1e-9:
            out.append([t, v])
    return out


def _ym_dot(t):
    """'202611' -> '2026.11', '20261203' -> '2026.12.03'"""
    t = str(t)
    return f"{t[:4]}.{t[4:6]}" + (f".{t[6:8]}" if len(t) >= 8 else "")


def _months_between(a, b):
    """두 시점(YYYYMM 또는 YYYYMMDD) 사이 개월 수 (b가 뒤)"""
    a, b = str(a), str(b)
    m = (int(b[:4]) - int(a[:4])) * 12 + int(b[4:6]) - int(a[4:6])
    if len(a) >= 8 and len(b) >= 8 and int(b[6:8]) < int(a[6:8]):
        m -= 1
    return max(m, 0)


def gap_text(months):
    """개월 수 -> '2년 3개월' / '5개월' / '1년'"""
    y, m = divmod(int(months), 12)
    return " ".join(p for p in (f"{y}년" if y else "", f"{m}개월" if m else "") if p) or "1개월 미만"


def record_note(seq, min_months=3, unit_word="개월"):
    """기사용 기록 문구 계산 (최신 값 기준).
    -> {'high': {'since','gap','text'} 또는 None, 'low': …, 'streak': n(연속 상승 +, 하락 -), 'streak_text'}
       high: 최신 값이 그 이전 어느 시점 이후 가장 높으면 — 마지막으로 이 값 이상이었던 때(since)와 그 사이(gap).
             자료 안에서 처음이면 since=None(‘자료 시작 이후 최고’). min_months보다 짧으면 None(기록이라 하기 어려움)."""
    seq = [x for x in (seq or []) if isinstance(x, (list, tuple)) and len(x) == 2 and x[1] is not None]
    if len(seq) < 3:
        return None
    t_last, v_last = seq[-1]
    out = {"high": None, "low": None, "streak": 0, "streak_text": ""}
    for side, better in (("high", lambda v: v >= v_last), ("low", lambda v: v <= v_last)):
        prev = next((x for x in reversed(seq[:-1]) if better(x[1])), None)
        if prev is None:
            out[side] = {"since": None, "gap": None, "text": f"자료 시작({_ym_dot(seq[0][0])}) 이후 {'최고' if side == 'high' else '최저'}"}
            continue
        gap = _months_between(prev[0], t_last)
        if gap >= min_months:
            word = "최고" if side == "high" else "최저"
            out[side] = {"since": prev[0], "gap": gap, "text": f"{gap_text(gap)} 만에 {word} ({_ym_dot(prev[0])} {prev[1]:,.2f} 이후)".replace(".00 이후", " 이후")}
    n = 0
    for i in range(len(seq) - 1, 0, -1):
        d = seq[i][1] - seq[i - 1][1]
        if d == 0 or (n > 0 and d < 0) or (n < 0 and d > 0):
            break
        n += 1 if d > 0 else -1
    out["streak"] = n
    if abs(n) >= 2:
        out["streak_text"] = f"{abs(n)}{unit_word} 연속 {'상승' if n > 0 else '하락'}"
    return out


def monthly_change(seq):
    """월별 시계열 -> (전월比, 전년 같은 달 比 %) — 지수면 %, 없으면 None"""
    seq = [x for x in (seq or []) if isinstance(x, (list, tuple)) and len(x) == 2]
    if len(seq) < 2:
        return None, None
    t, v = seq[-1]
    prev = seq[-2][1]
    ya = year_ago(seq, t)
    return (v - prev), ((v / ya - 1) * 100 if ya else None)
