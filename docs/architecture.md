# 시스템 구조와 입출력 (Architecture)

- 상태: **v0.1 초안** (2026-11-08). LLM 점수화 기준은 2026-11-26에 v0.7로 동결했다 ([`llm-codebook.md`](llm-codebook.md)). 아래의 모델 응답 예시는 동결 전 프롬프트의 응답이다.
- 이 문서는 신고 글이 어떻게 점수가 되고, 그 점수가 예측 모델의 입력으로 들어가는지를 한눈에 보여 준다. LLM 점수화의 세부 기준은 [`llm-codebook.md`](llm-codebook.md), 제외 사유 코드는 [`filter-criteria.md`](filter-criteria.md), 라벨 · 매칭은 [`matching-rules.md`](matching-rules.md)를 본다.

## 1. 전체 흐름

```mermaid
flowchart LR
    A["NHTSA 신고 CSV<br/>95,944행 · 고유 68,796건"] --> B["정제 · 마스킹<br/>src/text_prep.py"]
    B -- "제외 사유 코드 5,286건" --> X[("점수화 제외")]
    B -- "점수화 대상 63,510건" --> C["LLM 점수화 (Gemini)<br/>단일 호출 + 앵커 척도<br/>src/llm_scoring.py"]
    C --> D["신고별 점수 JSON<br/>심각도 · 고장 유형 · 재발 · 특정성"]
    D --> E["단위 x 분기 · 월 집계 (부품군)<br/>scripts/build_llm_features.py"]
    R["NHTSA 리콜 CSV"] --> L["라벨 생성<br/>첫 리콜만 · 부품명 매칭"]
    S["정형 변수<br/>신고 건수 · 사고 · 화재 · 주행거리"] --> F
    T["제조사 기술공지"] --> F
    E --> F["XGBoost<br/>실험 A–D"]
    L --> F
    F --> G["N개월 내 리콜 확률"]
    G --> H["Top-k 경고 + 근거 신고 인용"]
```

- **단위:** 차종 × 연식 × 부품(대분류). 월은 시점 축이다.
- **LLM의 역할:** 신고 글 한 건을 읽고 점수화하는 것 **하나뿐**이다. 신고와 리콜을 연결하는 일(매칭)은 부품 이름 규칙이 하고, LLM은 관여하지 않는다 (팀 회의 결정).
- **누수 방지 위치:** 마스킹(브랜드 · 차종 · 연식 · 날짜 · 캠페인 번호)은 LLM 앞에서, 리콜 이후 신고 제외(T2)는 라벨 생성에서 한다.

## 2. 실험별 입력

| 실험 | 모델 | 입력 |
|---|---|---|
| A | 로지스틱 회귀 | 월별 신고 건수 |
| B | XGBoost | 정형 정보 (건수 · 사고 · 화재 · 부상 · 주행거리 등) |
| C | XGBoost | B + **LLM 점수 집계** |
| D | XGBoost | C + 제조사 기술공지 |

## 3. LLM 단계의 입력과 출력

**입력 (신고 1건):** 정제 · 마스킹한 글 하나. 구조 정보(차종 · 연식 · 부품 · 사고 여부)는 LLM에 주지 않는다 (누수 방지, 정형 변수와의 중복 방지).

```text
예시 입력 (실제 신고, 마스킹 후 · 신고번호 11480900)
The car shut down in the middle of a highway while driving. My partner and I had to wheel
the car aside. It then turn on 20 minutes later. The vehicle shakes and shifts. [MAKE] stated
they cannot fix issue because the car is out of warranty. We took it when the warranty came
out in [YEAR] and we had to pay out of pocket for $2000 and now the issue is back and our
lives are in jeopardy.
```

**출력:** 아래 형식의 JSON 한 개 (API 구조화 출력으로 형식을 강제). 정의는 코드북 2–3절.

```json
{
  "unscorable": false,
  "potential_severity": "0–3 정수",
  "failure_modes": ["fire_smoke · propulsion_loss · engine_damage · ... 중 해당 항목"],
  "recurrence": "0 또는 1",
  "specificity": "0–2 정수",
  "driving_context": "in_motion | stationary | unknown",
  "evidence": {"severity_quote": "원문 인용 (25단어 이하)", "recurrence_quote": "원문 인용 또는 빈 문자열"}
}
```

**위 입력에 대한 실제 모델 응답** (`gemini-2.5-flash-lite`, 프롬프트 `35a96b8430c7`, 2026-11-09, 응답 그대로):

```json
{
  "unscorable": false,
  "potential_severity": 3,
  "failure_modes": ["propulsion_loss", "transmission_drivetrain"],
  "recurrence": 1,
  "specificity": 2,
  "driving_context": "in_motion",
  "evidence": {
    "severity_quote": "The car shut down in the middle of a highway while driving.",
    "recurrence_quote": "now the issue is back"
  }
}
```

> 한 건의 시연 응답이며 정확도의 근거가 아니다. 점수가 맞는지는 사람 판정 200건과의 일치도로 확인한다 (코드북 7절). 10건 시험 호출에서 관찰한 어긋남(걱정 문장을 근거로 삼은 경우 등)은 `DECISIONS.md` 2026-11-09 항목에 있다.

**집계 출력 (예측 모델의 입력):** 브랜드 × 차종 × 연식 × 부품군 × 기간마다 한 행 (신고가 1건 이상 있는 기간만). 기간은 분기(팀원 `n_cmpl`과 같은 틀)와 월 두 표로 낸다. 열은 `n_complaints`, `n_scored`, `n_unscorable`, `n_sev_ge2`, `share_sev_ge2`, `n_mode_*`, `share_recurrence`, `mean_specificity` 등이고 월 표에는 `sev_ge2_growth3`도 있다 (코드북 8절). 파일: `data/processed/llm_features_<tag>_quarterly.csv`, `llm_features_<tag>_monthly.csv`. 부품군 표는 `configs/component_groups.yaml`.

## 4. 파일과 실행 순서

| 단계 | 스크립트 | 산출물 (`data/`는 git 제외) |
|---|---|---|
| 1. 정제 · 마스킹 · 제외 | `scripts/prepare_scoring_input.py` | `interim/complaints_prepared.parquet`, `attrition_table.csv`, `masking_qa.csv` |
| 2. 파일럿 표본 · 라벨링 시트 | `scripts/make_pilot_sample.py` | `interim/pilot_sample.csv`, `pilot_labeling_sheet.csv` |
| 3. LLM 점수화 | `scripts/score_complaints.py` (기본 제공자 Gemini, `src/llm_backends/`) | `interim/llm/*.jsonl` (원본 응답 · 토큰 사용량 · 프롬프트 해시 · 응답 모델 버전) |
| 4. 집계 | `scripts/build_llm_features.py` | `processed/llm_scores_<tag>.csv`, `llm_features_<tag>_quarterly.csv`, `llm_features_<tag>_monthly.csv` |

## 5. 모델 후보 선정 논리 (EDA 근거)

| 선택 | 근거가 된 EDA · 전처리 결과 |
|---|---|
| 신고 글 한 건씩 단일 호출 | 글이 평균 590자(중앙값 489자)로 짧고, 출력은 짧은 JSON. 다중 에이전트는 비용이 약 10배이고 리콜 지식베이스는 누수 위험 (코드북 5절) |
| 작은 모델(Flash-Lite급)부터 비교 | 전체 입력이 약 1,060만 토큰이라 모델 단가가 총비용을 좌우한다. 전체 실행 비용 어림: `gemini-2.5-flash-lite` 약 $10–20, `gemini-3.1-flash-lite` 약 $31–56, `gemini-3.6-flash` 약 $82–158 (캐시 적용 여부에 따라). 파일럿에서 일치도를 보고 정한다 |
| 마스킹 필수 | 58%의 글이 브랜드 · 차종을 언급하고 28%가 recall을 언급 |
| 문체 변수(`style_operator_summary`) | 상담원 요약체가 2021년부터 나타나 평가 구간에 약 21%, 학습 구간에는 없음 |
| 20자 미만만 제외 | 20–49자 글에도 증상이 분명한 글이 있음 |
| 전기차 · 충전 구분을 LLM에서 | 부품 분류만으로 12V와 고전압을 못 가르고, "charging" 키워드는 전기차 신고가 27%뿐 |
| XGBoost | 표 형태 + 비선형, Li et al. (2025)와 비교 가능. 양성 개수 · 희소성은 EDA 후 확정 (**TODO**) |
