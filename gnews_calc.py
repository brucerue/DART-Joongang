"""외신 검색 계산 (화면 없음): 앱(app.py)의 외신 탭과 수집기(collect_data.py)가 같은 규칙을 쓰도록 모아 둔 것.
- 기업별: 영문 별칭(GNEWS_ALIASES)으로 넓게 찾고, 제목엔 별칭이 낱말 그대로 든 기사만
- 한국 관련: (KOREA_WORDS) AND (섹터 낱말 KOREA_TOPICS 몇 개씩)로 본문까지 찾고, 제목에 북한이 든 기사(KOREA_NK_RE)·기사 아닌 것(GN_JUNK_RE)은 뺀다
- 한글 제목: AI 번역 문구(GN_KO_SYSTEM, ko_prompt)와 결과 읽기(parse_ko), 수집기용 Gemini 번역(gemini_translate)
"""
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

KST = timezone(timedelta(hours=9))
GNEWS_URL = "https://news.google.com/rss/search"
GLOBAL_KEEP_DAYS = 7  # 모아 두는 외신 기간 (화면 기간 선택 최대 7일)

GNEWS_OUTLETS = {  # 화면 이름 -> 도메인
    "WSJ": "wsj.com", "Bloomberg": "bloomberg.com", "NYT": "nytimes.com", "Reuters": "reuters.com",
    "FT": "ft.com", "CNBC": "cnbc.com", "AP": "apnews.com",
    "Nikkei Asia": "asia.nikkei.com", "Economist": "economist.com", "SCMP": "scmp.com", "Politico": "politico.com", "Axios": "axios.com",
}
SITE_CHUNK = 6  # 검색어 하나에 넣는 언론사 수 (구글은 너무 긴 검색어를 잘라서, 언론사가 많으면 나눠 검색해 합친다)


def domain_chunks(domains):
    """언론사 도메인들 -> SITE_CHUNK개씩 묶음"""
    domains = list(domains)
    return [tuple(domains[i:i + SITE_CHUNK]) for i in range(0, len(domains), SITE_CHUNK)]


def merge_items(lists):
    """여러 묶음 검색 결과 -> 주소로 중복을 뺀 최신순 목록"""
    out, seen = [], set()
    for lst in lists:
        for it in lst or []:
            if it["url"] not in seen:
                seen.add(it["url"])
                out.append(it)
    out.sort(key=lambda x: x["dt"], reverse=True)
    return out
# 외신 기업 별칭: 검색은 별칭 모두로 넓게, 제목 판정은 별칭이 낱말 그대로 들어간 것만 (없는 기업은 영문 이름 하나)
GNEWS_ALIASES = {
    "Samsung Electronics": ["Samsung Electronics", "Samsung"], "SK hynix": ["SK hynix", "SK Hynix", "Hynix"],
    "Hyundai Motor": ["Hyundai Motor", "Hyundai Motors"], "Kia": ["Kia"], "LG Energy Solution": ["LG Energy Solution", "LGES"],
    "LG Electronics": ["LG Electronics"], "Samsung SDI": ["Samsung SDI"], "POSCO Holdings": ["POSCO"], "Hanwha Aerospace": ["Hanwha Aerospace"],
    "KEPCO": ["KEPCO", "Korea Electric Power"], "KT Corp": ["KT Corp"], "Samsung C&T": ["Samsung C&T"],
    "TSMC": ["TSMC", "Taiwan Semiconductor"], "Alphabet": ["Alphabet", "Google"], "Meta": ["Meta Platforms", "Meta", "Facebook"],
    "General Motors": ["General Motors", "GM"], "Exxon Mobil": ["Exxon Mobil", "ExxonMobil", "Exxon"], "RTX": ["RTX", "Raytheon"],
    "Lockheed Martin": ["Lockheed Martin", "Lockheed"], "Northrop Grumman": ["Northrop Grumman", "Northrop"],
    "Johnson & Johnson": ["Johnson & Johnson", "J&J"], "Eli Lilly": ["Eli Lilly", "Lilly"], "SAIC Motor": ["SAIC Motor", "SAIC"],
    "Hua Hong Semiconductor": ["Hua Hong"], "ArcelorMittal": ["ArcelorMittal", "Arcelor"], "Great Wall Motor": ["Great Wall Motor"],
    "Mitsubishi Motors": ["Mitsubishi Motors"], "Micron": ["Micron"], "Intel": ["Intel"], "Nvidia": ["Nvidia"],
    "HD Hyundai": ["HD Hyundai", "HD Korea Shipbuilding", "Hyundai Heavy"], "Hanwha Ocean": ["Hanwha Ocean"],
    "Samsung Heavy Industries": ["Samsung Heavy"], "Hanwha Group": ["Hanwha"], "Korean Air": ["Korean Air"],
    "LG Chem": ["LG Chem"], "SK Group": ["SK Group", "SK Inc"], "Naver": ["Naver"], "Kakao": ["Kakao"],
    # 2026.11.22 추가 (한국 기업 10곳 + 해외 외신 전용 기업)
    "Hyundai Mobis": ["Hyundai Mobis"], "SK On": ["SK On"], "Hyundai Rotem": ["Hyundai Rotem"],
    "LIG Nex1": ["LIG Nex1", "LIG Nex One", "LIG D&A", "LIG Defense"], "Korea Aerospace": ["Korea Aerospace", "KAI"],
    "Hyundai Steel": ["Hyundai Steel"], "SK Innovation": ["SK Innovation"], "S-Oil": ["S-Oil"],
    "Doosan Enerbility": ["Doosan Enerbility", "Doosan Heavy"],
    "Volkswagen": ["Volkswagen", "VW"], "Mercedes-Benz": ["Mercedes-Benz", "Mercedes", "Benz"], "BMW": ["BMW"],
    "CSSC": ["CSSC", "China State Shipbuilding"], "U.S. Steel": ["U.S. Steel", "US Steel"], "Cleveland-Cliffs": ["Cleveland-Cliffs", "Cleveland Cliffs"],
}
# 외신 '한국 기업' 섹터 (기업별): 해외 섹터와 같은 방식으로 제목에 이름이 든 기사만. 수집기·앱이 함께 쓴다
KOREA_GROUP = "한국 기업"
KOREAN_COMPANIES = ["Samsung Electronics", "SK hynix", "Hyundai Motor", "Kia", "LG Energy Solution", "Samsung SDI", "LG Electronics", "LG Chem",
                    "HD Hyundai", "Hanwha Ocean", "Samsung Heavy Industries", "Hanwha Aerospace", "POSCO Holdings", "Korean Air",
                    "SK Group", "Hanwha Group", "Naver", "Kakao",
                    "Hyundai Mobis", "SK On", "Hyundai Rotem", "LIG Nex1", "Korea Aerospace", "Hyundai Steel",  # 2026.11.22 추가
                    "SK Innovation", "S-Oil", "KEPCO", "Doosan Enerbility"]
GN_EXTRA_FIRMS = ["Airbus"]  # 해외 섹터엔 없지만 외신 화면 섹터(항공)에 쓰는 기업 — '한국 기업' 파일에 함께 모은다
KOREA_GROUP_FIRMS = KOREAN_COMPANIES + GN_EXTRA_FIRMS
# 재무 '해외 섹터'엔 없고 외신에서만 찾는 해외 기업 (2026.11.22) — 같은 이름의 외신 섹터 파일에 함께 모은다(재무 화면은 그대로)
GN_EXTRA_GROUPS = {
    "자동차": ["Volkswagen", "Mercedes-Benz", "BMW", "Stellantis", "Waymo", "Rivian", "Gotion"],
    "방산·항공우주": ["CSSC", "Huntington Ingalls", "Rheinmetall", "L3Harris"],
    "철강": ["Nippon Steel", "U.S. Steel", "Cleveland-Cliffs"],
    "에너지·정유": ["Westinghouse", "Cheniere"],
}


def add_extra_groups(groups):
    """해외 섹터 기업 목록(제자리)에 외신 전용 기업(GN_EXTRA_GROUPS)을 더한다. 앱 GLOBAL_SECTORS와 수집기 global_sectors가 같이 쓴다"""
    for g, firms in GN_EXTRA_GROUPS.items():
        cur = groups.setdefault(g, [])
        cur += [f for f in firms if f not in cur]
    return groups
# 외신 화면의 섹터(산업 뉴스와 같은 묶음) -> 합쳐 보여 줄 모아 둔 외신 [(종류, 파일 섹터, 기업 목록 또는 None=그 파일 전부)]
# korea = 한국 관련(본문까지), global = 기업별(제목에 기업 이름). 2026.11 '기업별'·'한국 관련' 두 화면을 하나로 합침
GN_VIEW_SECTORS = {
    "차·배터리": [("korea", "차·배터리", None), ("global", "자동차", None),
                 ("global", KOREA_GROUP, ["Hyundai Motor", "Kia", "Hyundai Mobis", "LG Energy Solution", "Samsung SDI", "SK On", "LG Chem"])],
    "중후장대": [("korea", "중후장대", None), ("global", "철강", None), ("global", "방산·항공우주", None),
             ("global", KOREA_GROUP, ["HD Hyundai", "Hanwha Ocean", "Samsung Heavy Industries", "Hanwha Aerospace", "Hyundai Rotem",
                                       "LIG Nex1", "Korea Aerospace", "POSCO Holdings", "Hyundai Steel"])],
    "반도체·전자": [("korea", "반도체·전자", None), ("global", "반도체", None), ("global", "빅테크", None),
               ("global", KOREA_GROUP, ["Samsung Electronics", "SK hynix", "LG Electronics"])],
    "IT·통신": [("korea", "IT·통신", None), ("global", "통신", None), ("global", "빅테크", None), ("global", KOREA_GROUP, ["Naver", "Kakao"])],
    "에너지·화학": [("korea", "에너지·화학", None), ("global", "에너지·정유", None),
               ("global", KOREA_GROUP, ["SK Innovation", "S-Oil", "KEPCO", "Doosan Enerbility"])],
    "항공": [("korea", "항공", None), ("global", "방산·항공우주", ["Boeing"]), ("global", KOREA_GROUP, ["Korean Air", "Airbus", "Korea Aerospace"])],
    "재계": [("korea", "재계", None), ("global", KOREA_GROUP, ["SK Group", "Hanwha Group"])],
    "제약·바이오": [("global", "제약·바이오", None)],
}
for _g in GN_VIEW_SECTORS:  # 중국 동향(제목에 중국 + 섹터 낱말, 2026.12.27): 기업 이름·한국 낱말이 없는 중국 정책·업계 기사 (예: 'China Plans Controls for Solar, Battery Output Capacity')
    GN_VIEW_SECTORS[_g].append(("china", _g, None))


def view_companies(sector, groups):
    """외신 화면 섹터 -> 기업별로 찾는 영문 기업 이름들 (groups: global_sectors 결과)"""
    out = []
    for kind, sec, firms in GN_VIEW_SECTORS.get(sector, []):
        if kind == "global":
            out += [n for n in (firms if firms is not None else groups.get(sec, [])) if n not in out]
    return out


# 짧아서 다른 뜻으로도 쓰이는 별칭: 이 별칭으로만 걸린 제목은 아래 낱말이 함께 있어야 남긴다 (GM = General Manager 야구 기사 등)
ALIAS_CONTEXT = {
    "Mercedes": r"car|cars|auto|autos|automaker|carmaker|EV|EVs|electric|vehicle|vehicles|sales|deliveries|China|tariff|tariffs|plant|factory|battery|batteries|earnings|profit|outlook|shares|recall|Daimler|CEO|Kallenius|jobs|luxury|BMW|Volkswagen|Porsche|Korea|LG|Samsung|SK",  # 'Mercedes'·'Benz'만 걸린 제목은 자동차 낱말이 함께 있어야 (F1 팀 기사 방지)
    "Benz": r"car|cars|auto|autos|automaker|carmaker|EV|EVs|electric|vehicle|vehicles|sales|deliveries|China|tariff|tariffs|plant|factory|battery|batteries|earnings|profit|outlook|shares|recall|Daimler|CEO|Kallenius|jobs|luxury|BMW|Volkswagen|Porsche|Korea|LG|Samsung|SK",
    "SK On": r"battery|batteries|EV|electric|cell|cells|plant|factory|Ford|Hyundai|IPO|merger|SK Innovation|loss|losses|profit|earnings|investment|Georgia|Kentucky",  # 'SK on track' 같은 문장 방지
    "KAI": r"aircraft|jet|jets|fighter|KF-21|FA-50|T-50|helicopter|defense|aerospace|satellite|Korea Aerospace|Poland|export",
    "Ford": r"car|cars|auto|autos|automaker|carmaker|vehicle|vehicles|EV|EVs|electric|truck|trucks|pickup|SUV|F-150|Mustang|Bronco|Lincoln|Explorer|Farley|Ford Motor|Ford's|plant|factory|recall|recalls|UAW|dealers|sales|earnings|profit|shares|stock|tariff|tariffs|battery|batteries|BlueOval|SK On|Korea|layoffs|workers|investors",  # 'Harrison Ford' 등 동명이인 방지 (2026.12.04)
    "GM": r"car|cars|auto|automaker|vehicle|EV|electric|truck|SUV|Chevrolet|Chevy|Cadillac|Buick|GMC|Cruise|plant|factory|recall|UAW|Barra|sales|earnings|profit|shares|stock|tariff|battery|Korea|sues|lawsuit|CEO|investors|workers|layoffs|dealers|shoppers|buyers",
}
# 기업 이름과 같은 사람·단체 이름 — 제목에서 이 이름만으로 걸린 건 기업 기사가 아님 (2026.12.04 자동차 외신에 '해리슨 포드')
ALIAS_NAMESAKE = {
    "Ford": re.compile(r"\b(?:Harrison|Tom|Gerald|Betty|Doug|Rob|John|Henry\s+Ford\s+(?:Museum|Health|Hospital))\s*Ford\b|\bFord\s+(?:Foundation|Theatre|Theater|Field|Fellowship)\b", re.I),
}
# '한국 관련' 외신: 한국 낱말 + 섹터 낱말이 함께 든 기사를 본문까지 찾는다 (구글은 본문도 색인)
KOREA_WORDS = ["South Korea", "South Korean", "Korean", "Seoul"]
GN_JUNK_RE = re.compile(r"Market Talk|Roundup|News Quiz|Breaking News|Live Updates?|Newsletter|Podcast|Morning Bid|Stocks making the biggest moves|^Video|Crossword|World in Brief|The Morning|Evening Briefing|Daily Briefing"
                        # 기사가 아닌 주가·회사·인물 페이지 (예: 'General Motors Co (GM) Stock Price & News', 'Mary Barra | Executive Profile')
                        r"|Stock Price (?:&|and) (?:Latest )?News|Stock Price Today|stock price \\([A-Z][A-Z.]{0,7}\\)|in real time$|Stock Quotes?\b|Quote (?:&|and) News|\bQuote$|Company Profile|Executive Profile|People (?:&|and) Executives|\bBiography\b|\bProfile$"
                        r"|\([A-Z]{1,5}(?:\.[A-Z]{1,3})?\)\s*(?:Stock|Share|Shares)\s*(?:Price|Quote)", re.I)
# 스포츠 기사 (GM=General Manager, 구단·리그 기사가 기업 별칭에 걸리는 것)
GN_SPORTS_RE = re.compile(r"(?<![A-Za-z])(MLB|NBA|NFL|NHL|MLS|NCAA|WNBA|Premier League|Champions League|World Series|Super Bowl|Stanley Cup|playoffs?|postseason|quarterback|pitchers?|pitching|front office|outfielder|shortstop|infielder|roster|free agen(?:t|ts|cy)|draft picks?|general manager|head coach|touchdown|home runs?|Yankees|Dodgers|Mets|Red Sox|Cubs|Lakers|Knicks|Celtics|Patriots|Cowboys|F1|Formula 1|Formula One|Grand Prix)(?![A-Za-z])", re.I)  # F1: 'Mercedes' 팀 기사 (2026.11.22)
KOREA_EXCLUDE = '-"North Korea" -"North Korean" -Pyongyang -"Kim Jong"'  # 예전 검색식용(지금은 안 씀: 검색식이 길면 구글이 언론사 제한을 무시해 다른 매체만 돌아옴)
KOREA_NK_RE = re.compile(r"(?<![A-Za-z])(North Korea|North Korean|N\.\s?Korea|Pyongyang|Kim Jong)", re.I)  # 북한 기사는 받은 뒤 제목으로 뺀다
KOREA_TOPIC_CHUNK = 3  # 검색식 하나에 넣는 섹터 낱말 수 (2026.11 시험: 낱말이 많으면 언론사 제한이 풀려 0~2건만 남음)
KOREA_TOPICS = {
    "차·배터리": ["automaker", "carmaker", "auto", "cars", "EV", "battery", "batteries", "cathode"],
    "중후장대": ["shipbuilder", "shipbuilding", "shipyard", "defense", "arms", "steel"],
    "에너지·화학": ["refiner", "refinery", "petrochemical", "oil", "nuclear", "reactor", "power grid", "energy", "LNG"],
    "IT·통신": ["telecom", "internet", "AI", "data center"], "반도체·전자": ["chip", "chips", "chipmaker", "semiconductor", "memory", "electronics", "smartphone", "display", "appliance"],
    "항공": ["airline", "aviation", "aircraft"], "재계": ["chaebol", "conglomerate", "tariff", "trade deal", "investment", "Section 232", "anti-dumping"],
}
# '중국 동향' 외신: (중국 낱말) AND (섹터 낱말)로 찾고, 제목에 중국이 든 기사만 남긴다 (본문에만 중국이 나온 기사는 너무 많아서)
CHINA_WORDS = ["China", "Chinese", "Beijing"]
CHINA_TOPICS = {
    "차·배터리": ["EV", "EVs", "battery", "batteries", "automaker", "carmaker", "lithium"],
    "중후장대": ["shipbuilding", "shipyard", "steel", "rare earth", "rare earths", "defense"],
    "에너지·화학": ["solar", "refinery", "refiners", "petrochemical", "oil", "LNG", "nuclear", "polysilicon"],
    "반도체·전자": ["chip", "chips", "chipmaker", "semiconductor", "display", "electronics"],
    "IT·통신": ["AI", "telecom", "data center"],
    "항공": ["airline", "airlines", "aviation", "aircraft"],
    "재계": ["overcapacity", "involution", "export controls", "tariff", "tariffs", "subsidies"],
    "제약·바이오": ["biotech", "drugmaker", "pharmaceutical"],
}
CHINA_TITLE_RE = re.compile(r"(?<![A-Za-z])(China|China's|Chinese|Beijing|MIIT|Xi Jinping|Xi's)(?![A-Za-z])", re.I)


def china_cores(sector):
    """'중국 동향' 검색식 앞부분들: (중국 낱말) (섹터 낱말 KOREA_TOPIC_CHUNK개씩)"""
    china = "(" + " OR ".join(CHINA_WORDS) + ")"
    words = CHINA_TOPICS.get(sector) or []
    fmt = lambda w: f'"{w}"' if " " in w else w
    return [china + " (" + " OR ".join(fmt(w) for w in words[i:i + KOREA_TOPIC_CHUNK]) + ")" for i in range(0, len(words), KOREA_TOPIC_CHUNK)]


def china_noise(title, publisher=""):
    """중국 동향에서 뺄 것: 기사 아닌 것·스포츠(is_junk) + 제목에 중국이 없는 것"""
    return is_junk(title, publisher) or not CHINA_TITLE_RE.search(title or "")


KOREA_TITLE_RE = re.compile(r"(?<![A-Za-z])(South\s+Korea|Korea|Korean|Koreans|Seoul|Samsung|Hyundai|SK\s+hynix|Hynix|LG|Hanwha|POSCO|Kia|KEPCO|Naver|Kakao)(?![A-Za-z])", re.I)
GN_KO_SYSTEM = "너는 중앙일보 산업부 기자를 돕는 번역가다. 영문 외신 기사 제목을 한국 신문 제목처럼 짧고 정확하게 옮긴다. 회사·인명은 한국 언론 표기(엔비디아, 마이크론, TSMC 등)를 쓰고, 없는 내용을 더하지 않는다."
GN_KO_CHUNK = 40


# 기사가 아닌 페이지 주소: 주가·재무표·회사/인물 소개·주제 모음·목록 쪽 (2026.12.27: 'Tesla Kolin AS'(블룸버그 회사 소개), 'Ford Motor Co. (F) Financials'(WSJ 재무표) 등이 외신 '해외 기업'에 섞임)
GN_JUNK_URL_RE = re.compile(r"/market-data/|/profile/(?:company|person)/|bloomberg\.com/quote/|/markets/companies/|reuters\.com/company/|bloomberg\.com/professional/"
                            r"|/(?:international/|ca/)?section/|nytimes\.com/topic/|wsj\.com/topics/|/author/|cnbc\.com/quotes/|markets\.ft\.com/data/"
                            r"|apnews\.com/hub/|nytimes\.com/(?:by|spotlight)/|reuters\.com/(?:info-pages|sitemap|newsletters)/|asia\.nikkei\.com/(?:location|trending)|/recipes/|/news/types/|ft\.com/ft-edit"
                            r"|/videos?/|/audio/|/podcasts?/", re.I)  # 영상·음성(팟캐스트) 기사 (AP·로이터·CNBC·블룸버그 영상, 2026.12.27 사용자 요청)
# 주소를 원문으로 못 바꿨을 때(구글 주소)를 위한 제목 규칙: 재무표·회사 이름만 있는 제목·목록 쪽
GN_JUNK_PAGE_RE = re.compile(r"\)\s*Financials\b|- The Wall Street Journal$"  # WSJ 시세·재무 쪽은 제목 끝이 '- The Wall Street Journal' (기사는 '- WSJ')
                             r"|\([A-Z]{1,6}(?:\.[A-Z]{1,3})?\)\s+(?:Historical Prices|Stock Price|Overview|Company Profile|Analyst|Options|Key Ratios|Earnings Estimates|Dividends|Short Interest|Advanced Charting|Quote)\b"  # '(BYDIF) Historical Prices' (2026.12.27)
                             r"|Financials - The Wall Street Journal|Quarterly (?:Cash Flow|Income Statement|Balance Sheet)|Annual (?:Cash Flow|Income Statement|Balance Sheet)"
                             r"|Bloomberg Professional Services|\bStock Movers\b|^Watch\s|\|\s*(?:Video|AP interview)$|Latest News and Updates$|Trending News, Latest Updates, Analysis|News, Opinions and Insights| - Page \d+$|^(?:Opinion|Business|Travel|Technology|World|U\.S\. News|U\.S\. Politics|Stocks)$"
                             r"|^[A-Z][\w&.,'’\- ]{1,50}\s(?:Ltd|Limited|AS|A/S|AG|Inc|Corp|Corporation|PLC|plc|LLC|SA|SAIC|S\.A\.|GmbH|Co|NV|N\.V\.|SE|SpA|S\.p\.A\.|AB|Oyj|ASA|KK|Pte|Bhd|ETF)\.?$"
                             r"|^[A-Za-z0-9]{1,6}\.[A-Z]{1,3}$")  # 'BYD.AX' 같은 종목 기호만 있는 제목


def is_junk_url(url):
    """기사가 아닌 페이지 주소인지 (주가·재무표·회사 소개·주제/목록 쪽). 원문 주소의 경로가 짧은 낱말 두 칸 이하(숫자·긴 제목 글 없음)면
    섹션 첫 화면(예: bloomberg.com/technology, cnbc.com/airlines/, wsj.com/world/europe)으로 본다. 구글 뉴스 주소는 판단하지 않는다"""
    if not url:
        return False
    u = str(url)
    if GN_JUNK_URL_RE.search(u):
        return True
    m = re.match(r"https?://([^/]+)(/[^?#]*)?", u)
    if not m or "news.google.com" in m.group(1):
        return False
    segs = [x for x in (m.group(2) or "").split("/") if x]
    return len(segs) <= 2 and not any(re.search(r"\d", x) or len(x) > 30 for x in segs)


GN_JUNK_PUBLISHER_RE = re.compile(r"Cooking|Wirecutter|Games|Crossword", re.I)  # 같은 도메인의 기사 아닌 곳 (NYT Cooking 등)
GN_JUNK_DOMAINS = ("cooking.nytimes.com",)


def is_junk(title, publisher="", domain=""):
    """외신 중 기사가 아닌 것(모음·요약 코너·요리 등)인지 — 기업별·한국 관련 모두 뺀다"""
    return bool(GN_JUNK_RE.search(title or "") or GN_SPORTS_RE.search(title or "") or GN_JUNK_PAGE_RE.search((title or "").strip()) or GN_JUNK_PUBLISHER_RE.search(publisher or "")
                or (domain or "") in GN_JUNK_DOMAINS)


def aliases(term):
    """외신 검색어 -> 별칭 목록 (검색·제목 판정에 쓴다)"""
    return GNEWS_ALIASES.get(term) or [term]


def title_has(title, names):
    """제목에 별칭 중 하나가 낱말 그대로 들어 있는지 (대소문자 무시, 'Meta'는 'metaverse'에 안 걸림).
    짧은 별칭(ALIAS_CONTEXT, 예: GM)으로만 걸렸으면 관련 낱말이 함께 있어야 한다."""
    for a in names:
        t = ALIAS_NAMESAKE[a].sub(" ", title) if a in ALIAS_NAMESAKE else title  # 동명이인 이름은 지우고 본다
        if not re.search(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])", t, re.I):
            continue
        ctx = ALIAS_CONTEXT.get(a)
        if ctx is None or re.search(r"(?<![A-Za-z])(?:" + ctx + r")(?![A-Za-z])", t, re.I):
            return True
    return False


def company_core(term):
    """기업 검색식 앞부분: ("별칭1" OR "별칭2")"""
    return "(" + " OR ".join(f'"{a}"' for a in aliases(term)) + ")"


def korea_cores(sector):
    """'한국 관련' 검색식 앞부분들: (한국 낱말) (섹터 낱말 KOREA_TOPIC_CHUNK개) — 섹터 낱말을 나눠 여러 번 검색해 합친다.
    북한 제외(-"North Korea" …)는 검색식에 넣지 않고 받은 뒤 제목으로 뺀다(korea_noise): 검색식이 길면 구글이 site: 제한을 무시한다."""
    korea = "(" + " OR ".join(f'"{w}"' for w in KOREA_WORDS) + ")"
    words = KOREA_TOPICS.get(sector) or []
    if not words:
        return [korea]
    fmt = lambda w: f'"{w}"' if " " in w else w
    return [korea + " (" + " OR ".join(fmt(w) for w in words[i:i + KOREA_TOPIC_CHUNK]) + ")" for i in range(0, len(words), KOREA_TOPIC_CHUNK)]


def korea_core(sector):
    """예전 이름 호환: 첫 검색식"""
    return korea_cores(sector)[0]


def korea_noise(title, publisher=""):
    """한국 관련 외신에서 뺄 것: 기사 아닌 것·스포츠(is_junk) + 제목에 북한"""
    return is_junk(title, publisher) or bool(KOREA_NK_RE.search(title or ""))


def query(core, days, domains):
    """구글 뉴스 검색식 (언론사 도메인만, 최근 days일)"""
    return f"{core} (" + " OR ".join(f"site:{d}" for d in domains) + f") when:{days}d"


def parse_rss(content, domains, days, now=None, title_names=None):
    """구글 뉴스 RSS -> [{title, url, publisher, domain, dt}] 최신순. 고른 언론사·기간만, title_names가 있으면 제목에 별칭이 든 것만."""
    now = now or datetime.now(KST)
    root = ET.fromstring(content)
    cutoff = now - timedelta(days=days)
    out = []
    for it in root.iter("item"):
        src = it.find("source")
        domain = urlparse((src.get("url") if src is not None else "") or "").netloc.lower().removeprefix("www.")
        if not any(domain == d or domain.endswith("." + d) for d in domains):
            continue
        try:
            when = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(KST)
        except Exception:
            continue
        if when < cutoff:
            continue
        publisher = (src.text or "").strip() if src is not None else domain
        title = (it.findtext("title") or "").strip()
        if publisher and title.endswith(" - " + publisher):
            title = title[: -len(publisher) - 3].strip()
        if title_names is not None and not title_has(title, title_names):
            continue
        if is_junk(title, publisher, domain):
            continue
        out.append({"title": title, "url": (it.findtext("link") or "").strip(), "publisher": publisher, "domain": domain, "dt": when})
    out.sort(key=lambda x: x["dt"], reverse=True)
    return out


def file_name(kind, sector):
    """모아 둔 외신 파일 이름: kind = 'global'(기업별 해외 섹터) / 'korea'(한국 관련 섹터) / 'china'(중국 동향 섹터)"""
    return f"{kind}/" + hashlib.md5(sector.encode("utf-8")).hexdigest()[:10] + ".json"


def global_sectors(groups, english, names):
    """해외 섹터 -> 영문 기업명 목록 (app.py의 GLOBAL_SECTORS와 같은 규칙: 재무 분석 '해외 섹터' 구성, 반도체엔 Samsung)"""
    out = {g: list(dict.fromkeys(english.get(t) or names.get(t) or t for t in tickers)) for g, tickers in groups.items()}
    if "반도체" in out and "Samsung" not in out["반도체"]:
        out["반도체"].append("Samsung")
    out[KOREA_GROUP] = list(KOREA_GROUP_FIRMS)
    return add_extra_groups(out)


def ko_prompt(chunk):
    return ("다음 영문 기사 제목들을 순서대로 한국어 제목으로 옮겨 JSON 배열(문자열 목록)로만 답해라. 개수는 정확히 " + str(len(chunk)) + "개.\n"
            + "\n".join(f"{i + 1}. {t}" for i, t in enumerate(chunk)))


def parse_ko(text, n):
    """AI 답(JSON 배열, 또는 {"titles": [...]}) -> 한글 제목 n개 목록. 개수가 다르면 None"""
    try:
        got = json.loads(re.sub(r"^```(?:json)?|```$", "", str(text).strip(), flags=re.M).strip())
    except (ValueError, TypeError):
        return None
    if isinstance(got, dict):
        got = next((v for v in got.values() if isinstance(v, list)), None)
    if not isinstance(got, list) or len(got) != n:
        return None
    return [str(x).strip() for x in got]


def gemini_translate(titles, key, model, post, chunk_size=None):
    """수집기용: 영문 제목들 -> {영문: 한글} (Gemini). post(url, json, headers, timeout) -> 응답. 실패한 묶음은 건너뛴다(앱이 볼 때 다시 옮김)."""
    chunk_size = chunk_size or GN_KO_CHUNK
    out = {}
    if not key:
        return out
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    for i in range(0, len(titles), chunk_size):
        chunk = titles[i:i + chunk_size]
        body = {"systemInstruction": {"parts": [{"text": GN_KO_SYSTEM}]}, "contents": [{"role": "user", "parts": [{"text": ko_prompt(chunk)}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 8192, "responseMimeType": "application/json"}}
        for attempt in range(3):
            try:
                res = post(url, json=body, headers={"x-goog-api-key": key}, timeout=90)
            except Exception:
                res = None
            if res is not None and res.status_code == 200:
                parts = ((res.json().get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
                got = parse_ko("".join(p.get("text", "") for p in parts if not p.get("thought")), len(chunk))
                if got:
                    out.update({en: ko for en, ko in zip(chunk, got) if ko})
                break
            if res is not None and res.status_code in (400, 401, 403, 404, 429):
                return out  # 키·모델 문제나 한도 초과면 그만 (앱이 볼 때 옮김)
            time.sleep(2 * (attempt + 1))
    return out
