"""주가 탭의 계산 (화면 없이 숫자만). prices.json -> 기간 수익률·시총 비교·이벤트 반응.

prices.json 모양 (price_history.py가 매일 만든다):
  {"updated": "2026-10-23T09:40", "dates": ["20251023", ...],
   "s": {"005930": {"n": "삼성전자", "m": "코스피", "c": [종가 원...], "r": [등락률 %...], "v": [거래대금 억원...], "k": [시총 억원(보통주+우선주)...]}},
   "g": {"삼성": {"rank": 1, "codes": ["005930", ...]}}}
  배열은 dates와 같은 길이이고, 그 날 값이 없으면 null.
"""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

PERIODS = ["1개월", "3개월", "6개월", "연초 이후", "1년", "직접"]


def dates_of(data):
    return pd.to_datetime(data["dates"], format="%Y%m%d")


def frame(data, code):
    """종목 하나 -> 날짜별 표 (close 종가 원, rate 등락률 %, val 거래대금 억원, cap 시총 억원)"""
    s = data["s"][code]
    idx = dates_of(data)
    return pd.DataFrame({"close": s["c"], "rate": s["r"], "val": s["v"], "cap": s["k"]}, index=idx, dtype="float64")


def period_start(period, first, last):
    """기간 이름 -> 시작일 (자료 첫날보다 이르면 첫날)"""
    first, last = pd.Timestamp(first), pd.Timestamp(last)
    if period == "1개월":
        start = last - pd.DateOffset(months=1)
    elif period == "3개월":
        start = last - pd.DateOffset(months=3)
    elif period == "6개월":
        start = last - pd.DateOffset(months=6)
    elif period == "1년":
        start = last - pd.DateOffset(years=1)
    elif period == "연초 이후":
        start = pd.Timestamp(year=last.year, month=1, day=1)
    else:
        start = first
    return max(start, first)


def cut(df, start, end=None):
    """시작일~끝일 구간 (끝일이 없으면 마지막 날까지)"""
    end = pd.Timestamp(end) if end is not None else df.index.max()
    return df.loc[(df.index >= pd.Timestamp(start)) & (df.index <= end)]


def chain_index(df):
    """구간 시작일 종가를 100으로 한 지수. KRX 등락률을 이어 붙여서, 액면분할 같은 종가 단절에 흔들리지 않는다 (배당은 미포함).
    구간 앞쪽에 값이 없는 날(상장 전)은 건너뛴다."""
    d = df.dropna(subset=["close"])
    if d.empty:
        return pd.Series(dtype="float64")
    r = (d["rate"].fillna(0) / 100).copy()
    r.iloc[0] = 0.0
    return (1 + r).cumprod() * 100


def period_return(df):
    """구간 수익률 (%) 또는 None"""
    idx = chain_index(df)
    if len(idx) < 2:
        return None
    return float(idx.iloc[-1] / 100 - 1) * 100


def crossings(a, b):
    """두 시계열(시총 등)의 순서가 바뀐 날 -> [(날짜, 'a' 또는 'b': 그날부터 앞선 쪽)]"""
    both = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
    if len(both) < 2:
        return []
    sign = np.sign((both["a"] - both["b"]).to_numpy())
    out, prev = [], 0.0
    for day, sg in zip(both.index, sign):
        if sg == 0:
            continue
        if prev != 0 and sg != prev:
            out.append((day, "a" if sg > 0 else "b"))
        prev = sg
    return out


def event_reaction(df, day, n=3):
    """이벤트일의 주가 반응: (당일 등락률 %, 당일 포함 n거래일 누적 %). 휴장일이면 다음 거래일 기준. 계산할 수 없으면 None."""
    pos = df.index.searchsorted(pd.Timestamp(day).normalize())
    if pos >= len(df):
        return None, None
    day_rate = df["rate"].iloc[pos]
    r0 = None if pd.isna(day_rate) else float(day_rate)
    window = df["rate"].iloc[pos:pos + n]
    r3 = None
    if len(window) == n and window.notna().all():
        r3 = float((1 + window / 100).prod() - 1) * 100
    return r0, r3


# ---- 시세판 · 특징주 ----
SNAP_COLS = ["code", "name", "close", "rate", "val", "cap", "ratio"]
LIMIT_RATE = 29.0  # 상한가·하한가로 볼 등락률(%) 기준 (가격제한폭 ±30%)


def snapshot(data, ymd):
    """기준일(YYYYMMDD) 하루의 종목별 표: code, name, close(원), rate(%), val(거래대금 억원), cap(시총 억원),
    ratio(그날 거래대금 ÷ 직전 20거래일 평균, 직전 자료가 10일 미만이면 None). 그날 종가가 없는 종목은 뺀다."""
    dates = data["dates"]
    if ymd not in dates:
        return pd.DataFrame(columns=SNAP_COLS)
    pos = dates.index(ymd)
    rows = []
    for code, s in data["s"].items():
        close = s["c"][pos]
        if close is None:
            continue
        val = s["v"][pos]
        prev = [x for x in s["v"][max(0, pos - 20):pos] if x is not None]
        ratio = None
        if val is not None and len(prev) >= 10 and sum(prev) > 0:
            ratio = val / (sum(prev) / len(prev))
        rows.append({"code": code, "name": s["n"], "close": close, "rate": s["r"][pos], "val": val, "cap": s["k"][pos], "ratio": ratio})
    return pd.DataFrame(rows, columns=SNAP_COLS)


def sector_summary(snap, sector_codes):
    """{섹터: [종목코드]} -> 섹터별 요약 [{sector, n, avg(단순 평균 등락률), up, down, val(거래대금 합계 억원), best, worst}] (종목이 없는 섹터는 뺌)"""
    out = []
    for sector, codes in sector_codes.items():
        sub = snap[snap["code"].isin(codes)].dropna(subset=["rate"])
        if sub.empty:
            continue
        best, worst = sub.loc[sub["rate"].idxmax()], sub.loc[sub["rate"].idxmin()]
        out.append({"sector": sector, "n": int(len(sub)), "avg": float(sub["rate"].mean()), "up": int((sub["rate"] > 0).sum()),
                    "down": int((sub["rate"] < 0).sum()), "val": float(sub["val"].fillna(0).sum()),
                    "best": (best["name"], float(best["rate"])), "worst": (worst["name"], float(worst["rate"]))})
    return out


def pick_features(snap, rate_thr, ratio_thr):
    """특징주: 등락률 절댓값이 rate_thr(%) 이상이거나 거래대금이 직전 평균의 ratio_thr배 이상. 등락률 절댓값이 큰 순."""
    d = snap.dropna(subset=["rate"]).copy()
    mask = (d["rate"].abs() >= rate_thr) | (d["ratio"].fillna(0) >= ratio_thr)
    out = d[mask].copy()
    out["_abs"] = out["rate"].abs()
    return out.sort_values(["_abs", "ratio"], ascending=False).drop(columns="_abs").reset_index(drop=True)


def feature_flags(row, ratio_thr):
    """특징주 한 줄의 표시: 상한가·하한가·거래대금 급증"""
    flags = []
    if row["rate"] >= LIMIT_RATE:
        flags.append("상한가")
    elif row["rate"] <= -LIMIT_RATE:
        flags.append("하한가")
    if row["ratio"] is not None and not pd.isna(row["ratio"]) and row["ratio"] >= ratio_thr:
        flags.append("거래대금 급증")
    return " · ".join(flags)


# ---- 장중 (intraday.json: 오늘 5분봉) ----
# intraday.json: {"date": "YYYYMMDD", "interval": 5, "fetched": "2026-10-26T10:35", "t": ["0900", "0905", ...(봉 시작 시각)],
#                 "s": {"005930": {"c": [봉 종가...], "v": [봉 거래량(주)...]}}}
# 전일 종가·시총·평균 거래대금은 KRX 자료(data)에서 가져온다.
INTRADAY_MARKS = ["0930", "1000", "1100", "1200", "1300", "1400", "1500", "1530"]


def bar_end_text(t, interval=5):
    """봉 시작 시각 'HHMM' -> 끝 시각 'HH:MM' (0955 -> 10:00)"""
    total = int(t[:2]) * 60 + int(t[2:]) + int(interval)
    return f"{total // 60:02d}:{total % 60:02d}"


def intraday_ready(intra, data):
    """장중 자료가 KRX 시세 자료의 마지막 날보다 새 거래일 것이면 True (KRX에 그날이 들어오면 장중은 쓰지 않는다)"""
    try:
        return bool(intra and intra.get("t") and intra.get("s") and intra["date"] > data["dates"][-1])
    except (KeyError, TypeError, IndexError):
        return False


def intraday_marks(intra):
    """고를 수 있는 시각('HHMM') 목록: 마지막 봉이 끝난 시각 이하의 정시·반 (09:30, 10:00 … 15:30)"""
    last_end = bar_end_text(intra["t"][-1], intra.get("interval", 5))
    return [m for m in INTRADAY_MARKS if f"{m[:2]}:{m[2:]}" <= last_end]


def _prev_pos(intra, data):
    return max(i for i, d in enumerate(data["dates"]) if d < intra["date"])


def _weekday_before(day):
    d = datetime.strptime(day, "%Y%m%d") - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime("%Y%m%d")


def prev_close_of(intra, data, code, pos=None):
    """장중 등락률의 기준 '전일 종가'. KRX 자료의 마지막 날이 바로 전 평일이면 KRX 종가,
    아니면(KRX 수집이 밀렸거나 공휴일 다음 날) 장중 자료에 적힌 야후 전일 종가 — 그것도 없으면 KRX 마지막 종가 (2026.12.08)"""
    pos = _prev_pos(intra, data) if pos is None else pos
    base = data["s"].get(code)
    krx = base["c"][pos] if base else None
    if data["dates"][pos] >= _weekday_before(intra["date"]):
        return krx
    y = (intra.get("p") or {}).get(code)
    return y[1] if y and y[0] > data["dates"][pos] and y[1] else krx


def intraday_snapshot(intra, data, upto=None):
    """장중 시세를 시세판 표(snapshot과 같은 열)로: 전일 종가 대비 등락률, 거래대금은 5분봉 종가×거래량의 합(추정, 억원),
    시총은 전일 시총을 가격 변화율로 늘린 근사, ratio는 누적 거래대금 ÷ 직전 20거래일 평균.
    upto: None이면 최신 봉까지, 'HHMM'이면 그 시각 전에 시작한 봉까지. -> (표, 마지막 봉 끝 시각 'HH:MM' 또는 None)"""
    k = len(intra["t"]) if upto is None else sum(1 for t in intra["t"] if t < upto)
    if k == 0:
        return pd.DataFrame(columns=SNAP_COLS), None
    pos = _prev_pos(intra, data)
    rows = []
    for code, s in intra["s"].items():
        base = data["s"].get(code)
        if base is None:
            continue
        prev_close = prev_close_of(intra, data, code, pos)
        closes, vols = s["c"][:k], s["v"][:k]
        price = next((c for c in reversed(closes) if c is not None), None)
        if not prev_close or price is None:
            continue
        val = sum(c * v for c, v in zip(closes, vols) if c is not None and v is not None) / 1e8
        prev_vals = [x for x in base["v"][max(0, pos - 19):pos + 1] if x is not None]
        ratio = val / (sum(prev_vals) / len(prev_vals)) if len(prev_vals) >= 10 and sum(prev_vals) > 0 else None
        prev_cap = base["k"][pos]
        rows.append({"code": code, "name": base["n"], "close": price, "rate": (price / prev_close - 1) * 100, "val": val,
                     "cap": None if prev_cap is None else prev_cap * price / prev_close, "ratio": ratio})
    return pd.DataFrame(rows, columns=SNAP_COLS), bar_end_text(intra["t"][k - 1], intra.get("interval", 5))


def intraday_sector_curve(intra, data, sector_codes):
    """섹터별 평균 등락률(전일 종가 대비 %)의 봉별 추이 -> 표 (행: 봉 끝 시각 Timestamp, 열: 섹터)"""
    pos = _prev_pos(intra, data)
    interval = intra.get("interval", 5)
    index = pd.to_datetime([intra["date"] + bar_end_text(t, interval).replace(":", "") for t in intra["t"]], format="%Y%m%d%H%M")
    rates = {}
    for code, s in intra["s"].items():
        base = data["s"].get(code)
        prev_close = prev_close_of(intra, data, code, pos) if base else None
        if not prev_close:
            continue
        price = pd.Series(s["c"], index=index, dtype="float64").ffill()
        rates[code] = (price / prev_close - 1) * 100
    cols = {}
    for sector, codes in sector_codes.items():
        part = [rates[c] for c in codes if c in rates]
        if part:
            cols[sector] = pd.concat(part, axis=1).mean(axis=1)
    return pd.DataFrame(cols, index=index)


def intraday_hourly(curve, marks):
    """봉별 추이에서 고른 시각(marks, 'HHMM')만 뽑은 표 (행 이름 'HH:MM')"""
    stamp = curve.index.strftime("%H%M")
    pick = curve[[s in set(marks) for s in stamp]].copy()
    pick.index = pick.index.strftime("%H:%M")
    return pick


# ---- 장중 현황 (오늘 종목별 흐름·구간 변동) ----
INTRADAY_WINDOWS = {"15분": 3, "30분": 6, "1시간": 12}  # 구간 이름 -> 5분봉 수


def intraday_stock_rows(intra, data, window_bars=6, codes=None):
    """오늘 장중 종목별 현황 -> [{code, name, close, rate, high, low, move, val, spark}]
    rate: 전일 종가 대비 %, high/low: 오늘 5분봉 종가의 최고·최저 %, move: 최근 window_bars개 봉 동안의 변동 %(그 전 봉 종가 대비),
    val: 누적 거래대금(억원, 추정), spark: 봉별 등락률 목록(그래프용). 전일 종가가 없는 종목은 뺀다"""
    pos = _prev_pos(intra, data)
    interval = intra.get("interval", 5)
    rows = []
    for code, s in intra["s"].items():
        if codes is not None and code not in codes:
            continue
        base = data["s"].get(code)
        prev = prev_close_of(intra, data, code, pos) if base else None
        if not prev:
            continue
        closes = list(s["c"])
        filled, last = [], None
        for c in closes:  # 빈 봉은 직전 값으로
            last = c if c is not None else last
            filled.append(last)
        if last is None:
            continue
        spark = [None if c is None else round((c / prev - 1) * 100, 2) for c in filled]
        have = [c for c in filled if c is not None]
        k = len(filled)
        ref = filled[k - window_bars - 1] if k > window_bars and filled[k - window_bars - 1] else (have[0] if k <= window_bars else None)
        move = (last / ref - 1) * 100 if ref else None
        val = sum(c * v for c, v in zip(closes, s["v"]) if c is not None and v is not None) / 1e8
        rows.append({"code": code, "name": base["n"], "close": last, "rate": (last / prev - 1) * 100,
                     "high": (max(have) / prev - 1) * 100, "low": (min(have) / prev - 1) * 100, "move": move, "val": val,
                     "spark": [v for v in spark if v is not None]})
    return rows


def intraday_window_label(intra, window_bars):
    """구간 설명: '10:00 → 10:30' (최근 window_bars개 봉)"""
    t = intra["t"]
    interval = intra.get("interval", 5)
    if not t:
        return ""
    start = t[max(0, len(t) - window_bars)]
    return f"{start[:2]}:{start[2:]} → {bar_end_text(t[-1], interval)}"


TREND_PERIODS = ["오늘", "1개월", "3개월", "6개월", "연초 이후", "1년"]  # 특징주 칩 팝업 (오늘 = 장중 5분봉)


def daily_trend(data, code, period, intra=None):
    """종목 일별 종가 추이 -> 표(index 날짜, close). 장중 자료가 새 거래일이면 오늘 마지막 값을 끝에 붙인다"""
    if code not in data.get("s", {}):
        return pd.DataFrame(columns=["close"])
    df = frame(data, code)[["close"]].dropna()
    if intraday_ready(intra, data):
        cs = [c for c in ((intra.get("s") or {}).get(code) or {}).get("c", []) if c is not None]
        if cs:
            df.loc[pd.Timestamp(intra["date"])] = float(cs[-1])
    if df.empty:
        return df
    first, last = df.index.min(), df.index.max()
    return cut(df, period_start(period, first, last))


def intraday_trend(intra, data, code):
    """오늘 5분봉 종가 -> (표 index 시각 Timestamp, close), 전일 종가) — 장중 자료가 없으면 (빈 표, None)"""
    if not intraday_ready(intra, data) or code not in (intra.get("s") or {}) or code not in data.get("s", {}):
        return pd.DataFrame(columns=["close"]), None
    day = intra["date"]
    rows = [(pd.Timestamp(f"{day[:4]}-{day[4:6]}-{day[6:]} {t[:2]}:{t[2:]}") + pd.Timedelta(minutes=int(intra.get("interval", 5))), c)
            for t, c in zip(intra["t"], intra["s"][code]["c"]) if c is not None]
    prev = prev_close_of(intra, data, code)
    return pd.DataFrame({"close": [c for _, c in rows]}, index=[t for t, _ in rows], dtype="float64"), prev


def trend_summary(df, base=None):
    """추이 요약 {'first','last','chg'(%),'hi','hi_t','lo','lo_t'} — base(전일 종가)가 있으면 그 대비 (없으면 None)"""
    if df is None or df.empty:
        return None
    c = df["close"]
    first = float(base) if base else float(c.iloc[0])
    last = float(c.iloc[-1])
    return {"first": first, "last": last, "chg": (last / first - 1) * 100 if first else None,
            "hi": float(c.max()), "hi_t": c.idxmax(), "lo": float(c.min()), "lo_t": c.idxmin()}
