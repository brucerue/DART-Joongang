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


def contiguous_tail(seq):
    """시계열 [[시점, 값]] -> 시점 순으로 정리(같은 시점은 마지막 값)하고, 끝에서부터 빠진 달·날 없이 이어진 부분만.
    월별('YYYYMM')은 달이 하나라도 비면 거기서 끊는다(빠진 달을 건너 '○개월 연속'으로 세지 않게 — 2026.12.03 외부 검토).
    일별('YYYYMMDD')은 휴일이 있어 그대로 둔다"""
    by = {}
    for x in seq or []:
        if isinstance(x, (list, tuple)) and len(x) == 2:
            by[str(x[0])] = x[1]
    keys = sorted(by)
    if not keys or len(keys[-1]) != 6:
        return [[k, by[k]] for k in keys]
    start = len(keys) - 1
    while start > 0 and _months_between(keys[start - 1], keys[start]) == 1:
        start -= 1
    return [[k, by[k]] for k in keys[start:]]


def gap_text(months):
    """개월 수 -> '2년 3개월' / '5개월' / '1년'"""
    y, m = divmod(int(months), 12)
    return " ".join(p for p in (f"{y}년" if y else "", f"{m}개월" if m else "") if p) or "1개월 미만"


def record_note(seq, min_months=3, unit_word="개월", words=("최고", "최저"), fmt="{:,.1f}"):
    """기사용 기록 문구 계산 (최신 값 기준).
    -> {'high': {'since','gap','text'} 또는 None, 'low': …, 'streak': n(연속 상승 +, 하락 -), 'streak_text'}
       high: 최신 값이 그 이전 어느 시점 이후 가장 높으면 — 마지막으로 이 값 이상이었던 때(since)와 그 사이(gap).
             자료 안에서 처음이면 since=None(‘자료 시작 이후 최고’). min_months보다 짧으면 None(기록이라 하기 어려움)."""
    seq = contiguous_tail([x for x in (seq or []) if isinstance(x, (list, tuple)) and len(x) == 2 and x[1] is not None])
    if len(seq) < 3:
        return None
    t_last, v_last = seq[-1]
    out = {"high": None, "low": None, "streak": 0, "streak_text": ""}
    for side, better in (("high", lambda v: v >= v_last), ("low", lambda v: v <= v_last)):
        prev = next((x for x in reversed(seq[:-1]) if better(x[1])), None)
        if prev is None:
            out[side] = {"since": None, "gap": _months_between(seq[0][0], t_last), "text": f"자료 시작({_ym_dot(seq[0][0])}) 이후 {words[0] if side == 'high' else words[1]}"}
            continue
        gap = _months_between(prev[0], t_last)
        if gap >= min_months:
            word = words[0] if side == "high" else words[1]
            out[side] = {"since": prev[0], "gap": gap, "text": f"{gap_text(gap)} 만에 {word} ({_ym_dot(prev[0])} {fmt.format(prev[1])} 이후)"}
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


def yoy_series(seq):
    """월별 [[YYYYMM, 값]] -> 전년 같은 달 대비 증감률(%) [[YYYYMM, %]] (1년 전 값이 있는 달만)"""
    seq = [x for x in (seq or []) if isinstance(x, (list, tuple)) and len(x) == 2]
    by = {t: v for t, v in seq}
    return [[t, (v / by[f"{int(t[:4]) - 1}{t[4:]}"] - 1) * 100] for t, v in seq if by.get(f"{int(t[:4]) - 1}{t[4:]}")]


def sign_streak(seq):
    """끝에서부터 같은 부호(+/-)가 이어진 개월 수 (양수 +n, 음수 -n). 중간에 빠진 달이 있으면 거기서 끊는다"""
    n = 0
    for _, v in reversed(contiguous_tail(seq or [])):
        if v == 0 or (n > 0 and v < 0) or (n < 0 and v > 0):
            break
        n += 1 if v > 0 else -1
    return n


# 경제 지표 탭(관리자): 섹터 -> 지표 묶음. ind=KOSIS 광업제조업 업종코드(생산·출하·재고·가동률), svc=서비스업생산, mfg=제조업 평균가동률·재고율,
# bsi=ECOS 업종 BSI, ppi/xpi/mpi=생산자·수출·수입물가 계정코드 (코드 뜻은 kosis_data.py·econ_data.py)
IND_PARTS = (("prod", "생산"), ("ship", "출하"), ("inv", "재고"), ("util", "가동률지수"))


def tab_indicators(spec, econ, kosis):
    """섹터 지표 목록 -> [{'id','group','name','seq','kind'}] (kind: 'index'=지수(전년比로 읽음), 'level'=수준(BSI·%), 자료 없는 것은 뺌)"""
    econ, kosis = econ or {}, kosis or {}
    out = []
    def add(id_, group, name, seq, kind, unit=""):
        seq = [x for x in (seq or []) if isinstance(x, (list, tuple)) and len(x) == 2]
        if len(seq) >= 2:
            out.append({"id": id_, "group": group, "name": name, "seq": seq, "kind": kind, "unit": unit})
    for c in spec.get("ind", []):
        row = (kosis.get("ind") or {}).get(c) or {}
        for part, word in IND_PARTS:
            add(f"ind|{c}|{part}", word, f"{row.get('name', c)} {word}", row.get(part), "index")
    for c in spec.get("svc", []):
        row = (kosis.get("svc") or {}).get(c) or {}
        add(f"svc|{c}", "서비스업생산", f"{row.get('name', c)} 생산", row.get("prod"), "index")
    for c in spec.get("mfg", []):
        add(f"mfg|{c}", "제조업", {"avg_util": "제조업 평균가동률", "inv_ratio": "제조업 재고율"}.get(c, c), (kosis.get("mfg") or {}).get(c), "level", "%")
    for c in spec.get("bsi", []):
        row = (econ.get("bsi") or {}).get(c) or {}
        add(f"bsi|{c}|act", "BSI", f"{row.get('name', c)} 업황 실적", row.get("act"), "level")
        add(f"bsi|{c}|out", "BSI", f"{row.get('name', c)} 업황 전망", row.get("out"), "level")
    for kind in ("ppi", "xpi", "mpi"):
        for c in spec.get(kind, []):
            row = (econ.get(kind) or {}).get(c) or {}
            add(f"{kind}|{c}", PRICE_NAMES[kind], f"{row.get('name', c)} {PRICE_NAMES[kind]}", row.get("s"), "index")
    return out


def indicator_summary(it):
    """지표 한 줄 요약 {'ym','value','chg','chg_text','notes'[기사거리 문구, 무게 순],'scores'}"""
    seq = it["seq"]
    t, v = seq[-1]
    notes = []
    if it["kind"] == "index":
        yy = yoy_series(seq)
        chg = yy[-1][1] if yy and yy[-1][0] == t else None
        chg_text = "" if chg is None else f"전년比 {chg:+.1f}%"
        rec = record_note(yy, min_months=12, words=("최대", "최저"), fmt="{:+.1f}%") if len(yy) >= 3 else None
        if rec:
            if rec["high"] and chg is not None and chg > 0:
                notes.append(("증가율 " + rec["high"]["text"], _rec_score(rec["high"])))
            if rec["low"] and chg is not None and chg < 0:
                notes.append(("증감률 " + rec["low"]["text"], _rec_score(rec["low"])))
        st = sign_streak(yy)
        if abs(st) >= 3:
            notes.append((f"{abs(st)}개월 연속 {'증가' if st > 0 else '감소'}(전년比)", min(abs(st), 24)))
    else:
        prev = seq[-2][1]
        chg = v - prev
        chg_text = f"전월比 {chg:+.1f}" + ("%p" if it.get("unit") == "%" else "")
        rec = record_note(seq, min_months=12, fmt="{:,.1f}")
        if rec:
            if rec["high"] and chg > 0:
                notes.append((rec["high"]["text"], _rec_score(rec["high"])))
            if rec["low"] and chg < 0:
                notes.append((rec["low"]["text"], _rec_score(rec["low"])))
            if abs(rec["streak"]) >= 3:
                notes.append((rec["streak_text"], min(abs(rec["streak"]), 24)))
    notes.sort(key=lambda x: -x[1])
    return {"ym": t, "value": v, "chg": chg, "chg_text": chg_text, "notes": [n for n, _ in notes], "scores": [sc for _, sc in notes]}


def _rec_score(r):
    """기록 문구의 무게(기사거리 순서) = 기록이 걸친 개월 수. '자료 시작 이후'도 자료 길이만큼만
    (예전엔 늘 1위였음: 2017년부터 자료가 있는 지표가 10년치 기록보다 위에 뜸 — 2026.12.03 외부 검토)"""
    return r.get("gap") or 0


def won_value_pct(first_rate, last_rate):
    """원/외화 환율 first -> last 일 때 그 외화 대비 원화 가치 변동률(%). 환율 변동률과 다르다
    (1,300 -> 1,400원: 환율 +7.69%, 원화 가치 -7.14%) — 2026.12.03 외부 검토"""
    if not first_rate or not last_rate:
        return None
    return (first_rate / last_rate - 1) * 100
