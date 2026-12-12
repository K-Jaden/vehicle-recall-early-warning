"""01 · 02 · 03 스크립트가 함께 쓰는 경로와 기준. 직접 실행하지 않는다."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
SRC = RAW / "llm_v0.7_frozen_20261126"          # 팀 공유 압축 파일(패널 · 1차 전처리 · LLM 점수)을 푼 폴더
RAW_RECALLS = RAW / "recalls" / "us_recalls_hk_2015_2025.csv"
RAW_COMPLAINTS = RAW / "complaints" / "us_complaints_hk_2015_2025.csv"
RAW_TSBS = RAW / "tsbs" / "us_tsbs_hk_2015_2025.csv"
TEAM_RECALLS = SRC / "2_team_source" / "recalls_model_year_part.csv"
TEAM_COMPLAINTS = SRC / "2_team_source" / "complaints_model_year_part.csv"
PANEL = SRC / "3_merged" / "panel_6month_with_llm.csv"
LLM_SCORES = SRC / "1_llm_scores" / "llm_scores_g25fl_v0.7_share.csv"
DATA_OUT = ROOT / "reports" / "전처리 데이터"
RESULT_OUT = ROOT / "reports" / "final"

# 위험한 리콜: 리콜 공지의 결과 설명(CONEQUENCE_DEFECT)에 아래 표현이 하나라도 있거나, 운행 중지 · 실외 주차 권고가 붙은 캠페인.
# 여섯 범주는 LLM이 신고를 3점으로 매기는 범주와 같다. "increasing the risk of a crash"처럼 거의 모든 리콜에 붙는 문구는 보지 않는다
DANGER = {
    "화재": r"\bfire",
    "시동 꺼짐 · 동력 상실": r"stall|loss of (motive |drive )?power(?! steer)|lose (motive |drive )?power(?! steer)|loss of propulsion|"
                       r"(engine|vehicle) (may |can )?(shut|turn)s? off|unable to (move|accelerate)",
    "제동 상실 · 저하": r"(reduced|loss of|lose|decreased|diminished) (the )?brak|brak\w* (performance|capability|ability|fail)|"
                   r"stopping distance|unable to stop|unintended brak",
    "조향 상실": r"loss of steering|lose steering|steering (control|lock)|loss of (vehicle )?control",
    "의도치 않은 움직임": r"roll ?away|vehicle (may )?roll|unintend\w* (movement|accelerat|motion)|unexpected(ly)? (movement|move|accelerat)",
    "에어백": r"air ?bag",
}


def mon(s) -> int:
    """'2017-01'이나 '20170115'를 달 번호로 (2015-01 = 0)"""
    s = str(s).replace("-", "")
    return (int(s[:4]) - 2015) * 12 + int(s[4:6]) - 1
