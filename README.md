# vehicle-recall-early-warning

미국 NHTSA 소비자 결함신고를 LLM으로 읽어, **위험한 리콜**이 날 차종 · 부품을 미리 찾는 조기경보 모델 (빅데이터분석실무 5조).

> **Status:** 최종본. 발표 자료(최종발표_핵심)의 숫자는 모두 `scripts/final/`의 세 스크립트로 다시 만들 수 있다.

## 한 줄 요약

매달 점검할 곳 20곳을 고를 때, **위험 신고 수 + 안전 부품만 보는 XGBoost**가 신고 수 순위보다 위험한 리콜을 더 많이, 더 일찍 잡는다. 특히 신고가 적은 곳에서 차이가 크다.

## 무엇을 했나

| 단계 | 내용 |
|---|---|
| 데이터 | NHTSA 결함신고 · 리콜 · 제조사 기술공지, 현대 · 기아 · 제네시스, 2015–2025 |
| 분석 단위 | 차종 × 부품 × 월 패널 (2017-01 ~ 2025-06에 순위를 매긴다) |
| 위험 신고 | 신고 글을 Gemini 2.5 Flash-Lite(프롬프트 v0.7)로 0–3점 채점, **2점 이상** |
| 위험한 리콜 | 리콜 공지의 결과 설명(CONEQUENCE_DEFECT)에 화재 · 시동 꺼짐 / 동력 상실 · 제동 상실 · 조향 상실 · 의도치 않은 움직임 · 에어백 표현이 있거나, 운행 중지 · 실외 주차 권고가 붙은 캠페인 (326건 중 **191건**) |
| 비교한 순위 | ① 신고 수(최근 6개월) ② 위험 신고 수(최근 6개월) ③ XGBoost |
| XGBoost | 입력 14개 = 안전 부품 12개(0/1) + 위험 신고 수 2개(최근 3개월, 그 앞 3개월). 3개월마다 그때까지의 자료로만 다시 학습(34번), 정답이 정해지지 않은 최근 6개월은 학습에서 뺀다 |
| 설정 | 2021-12까지 자료로 시간 순서 교차검증 3번, 48가지 중 PR-AUC 1위: 나무 200 · 학습률 0.03 · 깊이 2 · 잎 최소 가중치 5 · 양성 가중 |

## 결과

| 방법 | 채점 A (129곳 중) | 채점 B (경보 1,800건 중) | ROC-AUC | PR-AUC |
|---|---|---|---|---|
| 신고 수 순위 | 22 | 72 | 0.694 | 0.038 |
| 위험 신고 수 순위 | 26 | 71 | 0.692 | 0.047 |
| **XGBoost (입력 14개)** | **35** | **97** | **0.785** | **0.048** |

- **채점 A**: 위험한 리콜이 난 곳을 리콜 전 12개월 안에 한 번이라도 월 상위 20에 올렸나.
- **채점 B**: 매달 새로 낸 경보 20곳 가운데 12개월 안에 위험한 리콜로 이어진 것 (무작위면 약 44건).
- 짝비교(같은 달 · 같은 리콜): B에서 XGBoost − 신고 수 **+25건 [95% +15 ~ +34]**. A에서 위험 신고 수가 신고 수보다 앞선 리콜이 90 : 32 (p < 0.001).
- 리콜 전 신고가 10건 이하인 92곳: 신고 수 0곳, 위험 신고 수 1곳, XGBoost 15곳.
- 설정을 고를 때 보지 않은 2022-07 이후만 봐도 경보 480건 중 XGBoost 38건, 위험 신고 수 26건, 신고 수 28건.

전체 표는 [`reports/final/`](reports/final)에 있다.

## 실행

```bash
pip install -r requirements.txt
python -X utf8 scripts/final/01_data.py          # 전처리 단계 CSV · 전처리 전후 비교 → reports/전처리 데이터/
python -X utf8 scripts/final/02_tune_xgboost.py  # XGBoost 설정 탐색 (1분 안쪽) → reports/final/XGBoost_설정탐색.csv
python -X utf8 scripts/final/03_early_warning.py # 위험한 리콜 · 세 순위 · 채점 A / B · AUC → reports/final/
```

`03`은 처음 한 번 XGBoost를 34번 재학습해 `data/processed/`에 저장하고(1분 안팎), 그다음부터는 저장본을 읽는다.
세 스크립트는 서로의 결과를 읽지 않으므로 어떤 순서로 돌려도 된다.

### 데이터 놓는 곳 (저장소에는 넣지 않는다)

```
data/raw/
  recalls/us_recalls_hk_2015_2025.csv        NHTSA 리콜 원본
  complaints/us_complaints_hk_2015_2025.csv  NHTSA 신고 원본 (01의 전처리 전후 비교에만 쓴다)
  tsbs/us_tsbs_hk_2015_2025.csv              NHTSA 제조사 기술공지 (03의 채점 A 기준 시점)
  llm_v0.7_frozen_20261126/                  팀 공유 압축 파일을 푼 것
    1_llm_scores/llm_scores_g25fl_v0.7_share.csv
    2_team_source/{complaints,recalls}_model_year_part.csv
    3_merged/panel_6month_with_llm.csv
```

원본 받는 방법은 [`data/README.md`](data/README.md)와 `scripts/download_data.py`를 본다.
신고 원문에는 개인정보가 섞일 수 있어 원문과 LLM 근거 문장은 어떤 결과 파일에도 넣지 않는다.

## 구조

```
scripts/final/
  common.py              경로 · 위험한 리콜 단어 규칙 · 달 번호 (세 스크립트가 함께 쓴다)
  01_data.py             원본 → 1차 전처리 → 위험한 리콜 · 위험 신고, 전처리 전후 비교표
  02_tune_xgboost.py     XGBoost 설정 고르기 (GridSearchCV, 시간 순서 3폴드, PR-AUC)
  03_early_warning.py    발표 흐름 그대로: 위험한 리콜 → 세 순위 → 성능 → 채점 A · B → 2022-07 이후 → 요약
scripts/extra/
  score_recalls_llm.py   참고: 리콜 결과 설명을 신고와 같은 LLM 설정으로 0–3점 채점해 단어 규칙과 비교 (GEMINI_API_KEY 필요)
configs/prompts/         위 리콜 채점 프롬프트
reports/전처리 데이터/    01의 결과 (원본_리콜 · 1차전처리_리콜 · 1차전처리_신고 · 위험리콜 · 위험신고 · 전처리_전후비교)
reports/final/           02 · 03의 결과 (요약 · 짝비교 · 성능_AUC · A_* · B_경보목록 · 2022-07이후 · XGBoost_설정탐색)
```

신고 글의 LLM 채점 코드(`scripts/score_complaints.py`, 프롬프트 v0.7)와 패널을 만든 코드는 팀 브랜치 `llm-and-baseline`에 있고, 여기서는 그 결과를 동결한 `llm_v0.7_frozen_20261126`를 입력으로 쓴다.

## 한계

- 안전 부품 12개는 부품별 결과를 본 뒤 정한 목록이라 정답 정의와 일부 겹친다.
- XGBoost 설정은 위험 여부와 상관없는 '6개월 안 첫 리콜'을 정답으로, 입력 28개(신고 수 5 + 부품 21 + 위험 신고 수 2)로 골라 최종 모델에 그대로 썼다.
- LLM 점수는 사람 판단(44건)과 2점 이상 여부 일치 0.80, kappa 0.56으로 사람보다 평균 0.5점 높게 매기는 경향이 있다.
- 위험 신고가 많이 쌓인 곳(리콜 전 신고 31건 이상)은 위험 신고 수 순위가 XGBoost보다 잘 잡는다 (16곳 vs 11곳). 두 순위를 합쳐 봐도 매달 20칸을 나눠 써서 XGBoost보다 낫지 않았다.

## 라이선스

MIT (`LICENSE`)
