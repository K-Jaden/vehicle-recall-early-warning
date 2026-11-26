# notebooks

## 팀 기준 모델 (팀원 작성)

| 파일 | 받은 파일 이름 | 하는 일 |
|---|---|---|
| `01_panel_and_label.ipynb` | `Recall_car_test.ipynb` | 신고 · 리콜 CSV로 차종 × 부품 × 월 패널을 만든다. 이후 6개월 안의 리콜을 정답으로 붙이고, 첫 리콜 전까지만 남기고, 신고 수 · 사고 · 화재 변수를 만든다 |
| `02_xgboost_baseline.ipynb` | `recall_model_test.ipynb` | 시간 순서로 나눠 XGBoost를 학습하고 평가한다 |

코드 셀은 받은 그대로다. 저장소 규칙에 따라 출력만 지웠다. 파일 경로는 Colab 기준(`/content/...`)이다.

## 입력 파일 (저장소에 넣지 않는다)

| 파일 | 쓰는 곳 | 비고 |
|---|---|---|
| `complaints_model_year_part.csv` | 01 | 94,344행. 팀원에게 따로 받는다 |
| `recalls_model_year_part.csv` | 01 | 1,249행. 팀원에게 따로 받는다 |
| `us_complaints_hk_2015_2025.csv` | 01 | 사고 · 화재 · 부상 · 사망 열을 가져온다. 이번 정리에서는 받지 않았다 |
| `panel_6개월.csv` | 02 | 01의 결과 |

**돌리기 전에:** 받은 01에는 패널을 저장하는 셀의 코드가 비어 있었다(출력만 남아 있었다). 02를 돌리려면 01 끝에서 Drive를 연결하고 `panel.to_csv('/content/drive/MyDrive/panel_6개월.csv', index=False)`로 저장한다.

## 받은 출력의 결과

평가 구간은 2022-07 ~ 2025-06이다. 받은 노트북 출력에 적힌 값이며, 정리하면서 모델을 다시 학습하지는 않았다.

| 방법 | PR-AUC |
|---|---|
| 무작위 (평가 구간의 리콜 비율) | 0.018 |
| 최근 3개월 신고 수만으로 순위 | 0.054 |
| XGBoost 깊이 4, 트리 300 | 0.041 |
| XGBoost 깊이 1, 트리 300 (검증 2021년에서 고른 설정, ROC-AUC 0.763) | 0.068 |

## 확인한 것

두 CSV로 01의 패널 · 정답 · 필터 셀을 다시 실행했다(사고 · 화재 셀은 제외). 행 수와 리콜 양성 수가 받은 출력과 같다.

| 단계 | 행 수 | 리콜 양성 |
|---|---|---|
| 패널 | 169,620 | (2025-06까지의 행에서 3,142) |
| 누적 신고 1건 이상 | 93,936 | 2,575 |
| 첫 리콜 전까지 | 76,707 | 1,459 |

## 팀에서 확인할 점

코드는 고치지 않았고 확인한 내용만 적는다.

1. **GENESIS G70 보정 줄이 적용되지 않는다.** 01의 보정 줄이 `브랜드열`, `차종열`이라는 열에 값을 넣는데, 데이터의 열 이름은 `브랜드`, `차종`이다. 그래서 리콜 1행(2020-07, STEERING)이 `GENESIS G70`으로 남아 G70 신고와 연결되지 않는다. 아래처럼 고치면 최종 패널이 76,707행 → 76,647행, 리콜 양성이 1,459 → 1,465가 된다. 모델 결과가 얼마나 달라지는지는 확인하지 않았다.
   ```python
   rec.loc[rec['차종'] == 'GENESIS G70', ['브랜드', '차종']] = ['GENESIS', 'G70']
   ```
2. **평가 구간 결과를 여러 번 봤다.** 02는 학습+검증 합치기, 부품 열 빼기, 실험 A~E를 평가 구간에서 비교한 다음에 검증 구간으로 설정을 골랐다. 최종 설정은 검증 값으로 골랐지만 평가 결과를 이미 본 뒤라, 0.068을 처음 보는 자료의 성능이라고 말하기 어렵다. 앞으로 설정과 변수는 학습 · 검증 구간에서 정하고 평가 구간은 마지막에 한 번 보는 것이 좋다.
3. **분석 단위가 문서와 다르다.** 루트 README는 차종 × 연식 × 부품 × 월인데, 노트북은 연식을 합친 차종 × 부품 × 월이다. 리콜도 연식 구분 없이 붙는다. 어느 쪽으로 할지 팀에서 확정한다.

## LLM 심각도 변수 붙이기

월별 집계표(`llm_features_g25fl_v0.7_monthly.csv`)는 저장소에 없고 팀 공유 압축 파일에 있다. 미동결 임시 결과다.

월별 표는 브랜드 × 차종 × **연식** × 부품군 × 월 단위라서 그대로 붙이면 안 된다(행이 76,707 → 86,010으로 늘어난다). 01의 필터처럼 연식 9999를 빼고, 차종 × 부품군 × 월로 **건수를 더한 다음** 붙인다. 비율이 필요하면 더한 건수로 다시 계산한다.

아래 코드는 01에서 패널을 저장하기 직전에 넣는다.

```python
sev = pd.read_csv('llm_features_g25fl_v0.7_monthly.csv', dtype={'YEARTXT': str, 'month': str})
cols = ['n_complaints', 'n_sev_ge2', 'n_unscored']
sev = sev[sev['YEARTXT'] != '9999'].groupby(['MODELTXT', 'part_group', 'month'], as_index=False)[cols].sum()
sev = sev.rename(columns={'MODELTXT': '차종', 'part_group': '부품'})
sev['기준월'] = pd.to_datetime(sev.pop('month'), format='%Y%m').dt.to_period('M')

panel = panel.merge(sev, on=['차종', '부품', '기준월'], how='left')
panel[cols] = panel[cols].fillna(0).astype(int)
assert (panel['n_complaints'] == panel['신고수']).all()   # 신고 수가 어긋나면 멈춘다

panel = panel.sort_values(['차종', '부품', '기준월']).reset_index(drop=True)
g = panel.groupby(['차종', '부품'])['n_sev_ge2']
panel['sev_ge2_last3'] = g.transform(lambda s: s.rolling(3, min_periods=1).sum())
panel['sev_ge2_prev3'] = g.transform(lambda s: s.shift(3).rolling(3, min_periods=1).sum()).fillna(0)
panel = panel.drop(columns=cols)   # 점검용 열은 모델에 넣지 않는다
```

- 3개월 합은 기준 월을 포함한다. 01의 `신고_3개월`(`rolling(3)`)과 같은 방식이다.
- 빈 달을 0으로 채운 **다음에** 3개월 합을 계산한다. 월별 표의 `sev_ge2_last3`, `sev_ge2_prev3`를 가져와 붙이지 않는다.
- 확인: 01의 패널 셀로 만든 76,707행에 이 코드를 실행했다. 행 수가 그대로였고 모든 행의 신고 수가 일치했다. 3개월 합은 300행을 뽑아 따로 계산한 값과 같았다. 이 변수를 넣은 모델은 아직 학습하지 않았다.
- 심각도 변수의 효과는 같은 설정에서 변수를 넣은 모델과 뺀 모델을 비교해서 본다. 2015~2020년 자료에서 `n_sev_ge2`는 신고 수와 많이 겹친다.
