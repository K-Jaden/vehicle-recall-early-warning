# vehicle-recall-early-warning
Early-warning model that predicts vehicle recalls from NHTSA consumer complaints, LLM-scored symptoms, and manufacturer technical service bulletins.

> **Status:** LLM 점수화 기준은 v0.7로 동결했고(2026-11-26) 전체 점수화를 마쳤다. 필터 · 매칭 기준 문서(`docs/filter-criteria.md`, `docs/matching-rules.md`)는 아직 초안이며, 예측 모델은 초기 시험 단계다.

## 개요

소비자 결함신고의 **양**(얼마나 늘었나)과 **내용**(어떤 증상인가), 제조사 **기술공지**를 함께 분석해 "이 차종 · 부품이 몇 달 안에 리콜될까?"를 예측한다. 리콜 가능성이 높은 차종 · 부품의 순위와 근거 신고 요약을 제공해, 결함 차량이 리콜 전까지 도로에 노출되는 기간을 줄이는 것이 목표다.

- 범위: 현대 · 기아, 2015–2025
- 분석 단위: 차종 × 연식 × 부품 × 월
- 예측 대상: N개월(기본 6, 3 · 12 비교) 안에 해당 단위가 리콜되는가 (0 / 1)
- 국내 적용성: 미국 신고 기반 예측을 한국 리콜로 재확인

## 접근: 입력을 하나씩 추가하는 어블레이션

같은 데이터 · 같은 시간 분할에서 입력만 추가해 각 정보의 효과를 분리한다.

| 실험 | 모델 | 입력 |
|---|---|---|
| A (대조군) | 로지스틱 회귀 | 월별 신고 건수 |
| B (대조군) | XGBoost | 정형 정보 (Li et al., 2025 방식) |
| C | XGBoost | B + LLM 신고 글 점수 |
| D | XGBoost | C + 제조사 기술공지 |

단순 기준선(신고 건수 상위 k개)을 못 이기면 모델을 쓸 이유가 없으므로 반드시 함께 비교한다.

**LLM의 역할은 신고 글 점수화 하나뿐이다.** 신고와 리콜의 매칭은 부품 이름 규칙으로 하고, 라벨은 첫 리콜만 사용한다 (`docs/matching-rules.md`). 전체 흐름과 입출력 예시는 [`docs/architecture.md`](docs/architecture.md)를 본다.

## 평가

- 시간 순서 분할: 학습 2015–2020 / 검증 2021 / 평가 2022–2025 (무작위 섞기 없음, `configs/split.yaml`)
- 매월 시점 재현: 그달까지의 신고만 보고 순위를 매기고, 이후 6개월의 리콜로 채점
- 지표: Precision@k, Recall@k, 선행기간, PR-AUC (Accuracy는 리콜 비율이 낮아 사용하지 않음)
- 위험 리콜(화재 · 동력 상실 등)은 선행기간을 별도 보고
- 누수 방지: 리콜 발표 이후 신고 제외, 반복 리콜은 첫 리콜만 사용
- LLM 점수 신뢰도: 신고 약 200건을 사람이 판단해 일치도 확인

## 데이터

데이터 파일은 레포에 포함되지 않는다. 출처 · 규칙은 [`data/README.md`](data/README.md)를 본다.

| 이름 | 출처 | 용도 |
|---|---|---|
| 미국 결함신고 | NHTSA | 예측 입력 (신고 추이 · 증상 글) |
| 미국 리콜 | NHTSA | 정답 |
| 제조사 기술공지 | NHTSA | 추가 신호 |
| 국내 리콜 | 한국교통안전공단 (공공데이터포털) | 국내 적용성 검증 |

## 레포 구조

```
data/          # raw · interim · processed는 gitignore, README.md와 manifest.json만 추적
notebooks/     # 번호_이름.ipynb (예: 01_eda_complaints.ipynb), 출력은 nbstripout으로 제거
src/           # 전처리 · 라벨링 · 피처 · 평가 코드
scripts/       # download_data.py 등 실행 스크립트
configs/       # data_sources.yaml, split.yaml (실험 설정은 코드가 아니라 여기서 바꾼다)
docs/          # filter-criteria.md, llm-codebook.md, matching-rules.md
reports/       # 그림, 발표자료
DECISIONS.md   # 설계 결정과 문제 해결 기록
```

## 시작하기

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
nbstripout --install              # 노트북 출력 자동 제거 (클론 후 최초 1회)
copy .env.example .env            # macOS / Linux: cp .env.example .env  → LLM 키 입력 (커밋 금지)
python scripts/download_data.py --dry-run
```

## 문서

| 문서 | 내용 |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | 전체 구조 그림, LLM 입출력 예시, 모델 후보 선정 근거 |
| [`docs/filter-criteria.md`](docs/filter-criteria.md) | 텍스트 사용 · 제외 기준과 단계별 잔존 건수표 |
| [`docs/llm-codebook.md`](docs/llm-codebook.md) | LLM 점수 항목 · 척도 · 앵커 · 검증 프로토콜 (v0.7 동결) |
| [`docs/matching-rules.md`](docs/matching-rules.md) | 신고 ↔ 리콜 · 기술공지 매칭과 라벨 생성 규칙 |
| [`docs/validation-literature.md`](docs/validation-literature.md) | 다른 연구는 LLM 점수를 어떻게 검증했나 (조사 보고서, 근거 등급 표기) |
| [`notebooks/README.md`](notebooks/README.md) | 팀 기준 모델 노트북 설명, LLM 심각도 변수를 붙이는 방법 |
| [`DECISIONS.md`](DECISIONS.md) | 설계 결정 기록 |

## 진행 상태

- [x] 주제 확정
- [x] 레포 템플릿
- [ ] 데이터 다운로드 · 기술공지 / 국내 리콜 URL 확정
- [ ] EDA (라벨 양성 개수, 신고 희소성, 텍스트 점검)
- [x] 필터 기준 v0.1 · 전처리 · 마스킹 (`scripts/prepare_scoring_input.py`)
- [ ] 필터 기준 v1 동결
- [x] LLM 코드북 초안 · 점수화 스크립트(Gemini 기본) · 파일럿 표본 / 라벨링 시트
- [x] 개발 48건의 사람 라벨과 LLM 점수 비교 (`reports/pilot48-v0.7-eval.md`, 합격선 없음)
- [x] LLM 코드북 · 프롬프트 동결 (v0.7, 2026-11-26. 설정과 하지 않은 검증은 `configs/freeze/scoring_v0.7.yaml`)
- [ ] 라벨 생성 · 실험 A / B (초기 시험은 `notebooks/`)
- [x] LLM 점수화 전체 실행 (프롬프트 v0.7, 63,510건 중 63,508건 성공)
- [ ] 실험 C / D
- [ ] 평가 · 한국 리콜 검증

## 라이선스

MIT (`LICENSE`)
