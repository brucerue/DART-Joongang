"""외신: 기사가 아닌 페이지(회사 소개·재무표·주가·섹션 첫 화면·기자 소개)는 뺀다 (2026.12.27: 'Tesla Kolin AS', 'Ford Motor Co. (F) Financials')"""
import pathlib as _pl
REPO = str(_pl.Path(__file__).resolve().parents[1])
import sys
sys.path.insert(0, REPO)
import gnews_calc as gc
fails = []
def check(c, m):
    print(("  ✅ " if c else "  ❌ ") + m)
    if not c: fails.append(m)
junk = lambda t, u="": gc.is_junk(t) or gc.is_junk_url(u)
for t, u in [("Tesla Kolin AS", "https://www.bloomberg.com/profile/company/TKOL:CP"), ("Rheinmetall Electronics UK Ltd", "https://news.google.com/rss/articles/x"),
             ("Ford Motor Co. (F) Financials - The Wall Street Journal", "https://news.google.com/rss/articles/y"),
             ("Airbus SE ADR (EADSY) Financials - The Wall Street Journal", "https://www.wsj.com/market-data/stock/eadsy/financials"),
             ("532500.IN | Maruti Suzuki India Ltd. Quarterly Cash Flow", "https://www.wsj.com/market-data/quotes/IN/532500"),
             ("BYD.AX", "https://www.reuters.com/markets/companies/BYD.AX"), ("Samsung Bioepis Co Ltd", "https://www.reuters.com/company/samsung-bioepis-co-ltd/"),
             ("Article | Bloomberg Professional Services", "https://www.bloomberg.com/professional/insights/x"), ("Opinion - Page 10", "https://www.nytimes.com/section/opinion"),
             ("Markets", "https://www.bloomberg.com/markets"), ("Airlines", "https://www.cnbc.com/airlines/"), ("Jenny Lee", "https://www.cnbc.com/jenny-lee/"),
             ("SK Hynix: Trending News, Latest Updates, Analysis", "https://bloomberg.com/latest/sk-hynix"), ("Gadi Eisenkot", "https://apnews.com/hub/gadi-eisenkot")]:
    check(junk(t, u), f"기사 아님: {t}")
for t, u in [("Tesla car hit by Rolls-Royce outside Tsim Sha Tsui shopping centre, police say", "https://www.scmp.com/news/hong-kong/society/article/3379405/tesla-car-hit"),
             ("All I want for Christmas is a BYD", "https://www.politico.com/newsletters/politico-surge/2026/12/24/all-i-want-for-christmas-is-a-byd-01227307"),
             ("China Plans Controls for Solar, Battery Output Capacity in 2027", "https://www.bloomberg.com/news/articles/2026-12-26/china-plans-controls"),
             ("Tokyo’s dying nightlife", "https://www.ft.com/content/fd97e9af-dd0b-497a-a5ed-28dc792d672e"),
             ("Samsung to build chip plant in Texas", "https://news.google.com/rss/articles/CBMi"),
             ("Hyundai Motor Group names new CEO", "https://www.reuters.com/business/autos/hyundai-names-new-ceo-2026-12-20/")]:
    check(not junk(t, u), f"기사는 그대로: {t}")
print("실패", fails); sys.exit(1 if fails else 0)
