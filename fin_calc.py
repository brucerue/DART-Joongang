"""재무 합산 계산(화면 없음): 모회사·자회사 연결 중복 찾기.

재무 '국내' 섹터 합산은 회사별 연결 실적을 더한다. 모회사의 연결 실적에는 연결 자회사 실적이 이미 들어 있으므로,
모회사와 자회사를 함께 고르면 같은 사업이 두 번(이상) 더해진다(2026.12.03 외부 검토: HD현대·HD한국조선해양·HD현대중공업).
CONSOL_PARENT = 자회사 -> 그 회사를 '연결'하는 모회사 (지분법 관계사는 넣지 않는다: 예) 기아는 현대차의 관계사라 중복 아님).
2025 사업보고서 무렵 기준으로 확실한 것만 손으로 적었다. 지배구조가 바뀌면(매각·합병·분할) 고친다.
"""

CONSOL_PARENT = {
    # HD현대 그룹: HD현대 ⊃ HD한국조선해양 ⊃ HD현대중공업·HD현대마린솔루션 / HD현대 ⊃ HD현대일렉트릭·HD건설기계·HD현대오일뱅크
    "HD한국조선해양": "HD현대", "HD현대중공업": "HD한국조선해양", "HD현대마린솔루션": "HD한국조선해양",
    "HD현대일렉트릭": "HD현대", "HD건설기계": "HD현대", "에이치디현대오일뱅크": "HD현대",
    # 에코프로 ⊃ 에코프로비엠
    "에코프로비엠": "에코프로",
    # 한진칼 ⊃ 대한항공 ⊃ 아시아나항공·진에어 / 아시아나항공 ⊃ 에어부산
    "대한항공": "한진칼", "아시아나항공": "대한항공", "진에어": "대한항공", "에어부산": "아시아나항공",
    # LS ⊃ LS전선·LS일렉트릭
    "LS전선": "LS", "엘에스일렉트릭": "LS",
    # SK이노베이션 ⊃ SK온 / LG화학 ⊃ LG에너지솔루션 / POSCO홀딩스 ⊃ 포스코퓨처엠·포스코인터내셔널
    "에스케이온": "SK이노베이션", "LG에너지솔루션": "LG화학", "포스코퓨처엠": "POSCO홀딩스", "포스코인터내셔널": "POSCO홀딩스",
    # 한국앤컴퍼니 ⊃ 한국타이어앤테크놀로지 / OCI홀딩스 ⊃ OCI / 두산에너빌리티 ⊃ 두산밥캣 / 카카오 ⊃ 카카오게임즈 / CJ제일제당 ⊃ CJ대한통운
    "한국타이어앤테크놀로지": "한국앤컴퍼니", "OCI": "OCI홀딩스", "두산밥캣": "두산에너빌리티", "카카오게임즈": "카카오",
    "CJ대한통운": "CJ제일제당",
}


def ancestors(name, table=None):
    """회사 -> 위로 연결하는 모회사들 [부모, 조부모, ...] (순환이 있으면 멈춤)"""
    table = CONSOL_PARENT if table is None else table
    out, cur = [], name
    while cur in table and table[cur] not in out and table[cur] != name:
        cur = table[cur]
        out.append(cur)
    return out


def consol_overlaps(names, table=None):
    """고른 회사들 -> {자회사: 함께 고른 가장 가까운 모회사} (모회사의 연결 실적에 이미 들어 있는 회사)"""
    picked = set(names)
    out = {}
    for n in names:
        up = next((a for a in ancestors(n, table) if a in picked), None)
        if up:
            out[n] = up
    return out
