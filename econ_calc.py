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
