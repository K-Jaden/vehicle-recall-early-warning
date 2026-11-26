# LLM 점수화 검증, 대부분 한두 단계에서 멈춘다

> **출처와 한계 (2026-11-09)** 이 문서는 AI 보조 문헌 조사(분야별 4개 조사를 병렬로 한 뒤 종합)의 결과물이다. 각 주장 옆의 [전문] · [부분] · [초록] · [2차]는 원문 본문을 어디까지 확인했는지를 뜻하며, 뒤로 갈수록 확인이 약하다. 발표나 보고서에 숫자를 인용하기 전에 해당 논문 원문에서 다시 확인한다. 본문의 "노트 계산" 수치는 조사 노트가 돌린 시뮬레이션이고, 2026-11-09에 같은 가정으로 다시 돌려 ±0.01 안에서 일치함을 확인했다 (가정이 실제 라벨 분포에 맞는지는 별개다). 이 조사에서 우리 계획에 반영한 내용은 [`llm-codebook.md`](llm-codebook.md) 7절과 `DECISIONS.md`의 2026-11-09 항목에 있다.

LLM이 만든 점수를 변수로 쓴 논문과 사례를 훑어보면, 검증은 분야마다 서로 다른 한두 단계에서 멈춘다. 금융 논문은 주로 점수가 수익률이나 설문 지표를 맞히는지(하류 예측력)와 사전·FinBERT 같은 기존 도구와의 비교로 검증하고, 사람이 만든 정답 세트를 쓰는 쪽은 연준·중앙은행 문서 연구와 방법론 논문이다. 안전·결함 서술 연구는 사람 라벨이 대개 50~314건이고 정확도나 F1을 보고하며, 반복 실행·증거 문장 검증·튜닝에 쓰지 않은 테스트셋은 드물다. 방법론 문헌(Pangakis, Egami, Ludwig, Baumann 등)은 과제마다 사람 라벨로 검증하고 점수를 회귀에 쓰면 측정오차까지 보정하라고 요구하지만, 조사한 응용 논문에서는 그 보정을 적용한 사례를 보지 못했다. 그래서 헤드라인 숫자는 약하다. 금융 논문의 "정확도 93%"는 포트폴리오가 이익을 낸 날의 비율이고, CRASH의 86%는 리뷰어 한 명이라도 맞다고 하면 정답으로 치는 기준이며, 심각도는 사람 전문가끼리도 "보통 수준"으로만 일치한다. LLM 심각도 점수에서 리콜 예측까지 시간 분할로 검증한 공개 논문은 접근 가능한 범위에서 찾지 못했다. 우리 계획은 방법론 문헌의 표준 절차(dev/held-out 분리, 별도 사람 라벨, 반복 실행)와 구조가 같지만 숫자가 하한이다. 노트의 시뮬레이션으로 150건은 순서형 일치도(QWK)의 95% 신뢰구간이 ±0.10~0.13이고, 30건 이중 라벨은 ±0.2~0.4다. 가장 큰 구멍은 LLM 점수와 맞붙일 텍스트 전용 기준선, 모델 지식 경계 전후의 분리, 2021년 이후 스타일 변화이며, 셋 다 거의 공짜로 메울 수 있다.

## 일곱 가지 검증 도구: 사람 라벨은 그중 하나일 뿐이다

근거 등급은 조사 노트의 표기를 따른다. [전문]은 원문 본문을 읽은 것, [부분]은 요약 도구를 거쳐 일부만 읽은 것, [초록]은 초록·검색 스니펫만 본 것(미검증), [2차]는 다른 글이 인용한 것이다. 등급이 없는 문장은 [전문]이나 [부분]에 해당하며, [초록]과 [2차]는 항상 표시한다.

### (a) 사람 정답 세트: 크기는 50건에서 수백 건, 통계는 제각각

정답 세트 크기는 사례마다 다르다. 안전·결함 분야는 CRASH가 50건(리뷰어 5명, 겹치는 건 10건), SpaceOAR가 97건(3명과 전문의 조정, [초록]), RECALL-MM이 과제당 100건(3명), Penn Medicine 연구가 314건(3명)이다 ([CRASH](https://arxiv.org/pdf/2603.15364), [SpaceOAR](https://suo-abstracts.secure-platform.com/a/gallery/rounds/21/details/3621), [RECALL-MM](https://arxiv.org/html/2503.23213v1), [Penn](https://medrxiv.org/content/10.1101/2024.09.18.24313893.full.pdf)). 방법론 문헌은 Pangakis 등이 무작위 250~1,250건, Törnberg가 범주당 최소 20~30건, McLaren 등이 범주별로 층화한 수백 건을 권한다 ([Pangakis](https://arxiv.org/abs/2306.00176), [Törnberg](https://arxiv.org/abs/2402.05129), [McLaren](https://arxiv.org/abs/2603.26898)). 금융 쪽에서는 FOMC 문장 연구가 가장 체계적이다. Shah 등은 2,480문장을 2명이 라벨링해 일치율 90.68%를 보고했고, 25개 중앙은행 데이터(WCB)는 25,000문장을 104명이 4명씩 25개 조로 독립 라벨링한 뒤 불일치 조정과 전문가 검토를 거쳤다 ([Shah](https://arxiv.org/abs/2305.07972), [WCB](https://arxiv.org/abs/2505.17048)). 반면 Peskoff 등은 학부생 1명이 라벨을 붙이고 전문가가 애매한 건만 조정했으며 라벨 수와 사람 간 일치도를 보고하지 않았다 ([Peskoff](https://arxiv.org/abs/2407.19110)).

통계는 이렇게 읽는다. 일치율(percent agreement)은 같은 값을 준 비율인데, 한쪽이 거의 모든 글에 "1"을 주는 데이터에서는 우연만으로도 높게 나온다. Cohen's kappa(코헨 카파)는 우연 일치를 뺀다. 카파 = (실제 일치율 − 우연 일치율) ÷ (1 − 우연 일치율)이고, 실제로 80% 일치해도 우연 일치율이 70%이면 (0.8−0.7)÷0.3 ≈ 0.33이다(설명용 산수). 순서가 있는 심각도 0~3에는 weighted kappa(가중 카파)를 쓴다. 3점 대 2점 같은 한 단계 차이는 벌점을 작게, 3점 대 0점은 크게 주며, quadratic weighted kappa(QWK)는 단계 차이를 제곱해 1단계는 1, 3단계는 9로 센다. 문헌에서 순서형 점수는 QWK와 Spearman 상관([McLaren](https://arxiv.org/abs/2603.26898)), 순서 거리를 쓴 Krippendorff's alpha(평가자 수와 결측에 유연한 우연 보정 일치도, [Haldar & Hockenmaier](https://arxiv.org/abs/2510.27106)), Kendall's tau([Chiang & Lee](https://arxiv.org/abs/2305.01937))가 쓰였다. 이진·범주 플래그는 Cohen's kappa와 클래스별 precision(양성이라 한 것 중 맞은 비율), recall(실제 양성 중 찾아낸 비율), F1(둘의 조화평균)이 쓰였다. 함정은 kappa paradox다. 한 범주가 60%를 넘으면 일치율이 0.842인데 카파가 0.042인 사례가 보고되었다 ([임상시험 평정 연구](https://pmc.ncbi.nlm.nih.gov/articles/PMC5712640/)). 그래서 유병률이 극단일 때는 Gwet's AC1을 함께 본다.

사람끼리의 일치도는 LLM이 닿을 천장으로 쓰인다. Ziems 등은 LLM kappa 0.55가 원 연구의 사람 간 0.51보다 높다고 했고([Ziems](https://arxiv.org/abs/2305.03514)), MT-Bench는 GPT-4와 사람의 일치가 85%, 사람끼리가 81%였다([Zheng](https://arxiv.org/abs/2306.05685)). 이를 합격/불합격 규칙으로 만든 것은 alt-test(LLM이 사람 평가자를 대체해도 되는지 검정하며 3명 이상이 50~100건에 라벨을 붙여야 함, [Calderon](https://arxiv.org/abs/2501.10970))와 자동 에세이 채점의 "기계-사람 QWK가 사람-사람 QWK보다 낮아도 0.10 이내" 관례([ACT 보고서 경유, 2차](https://www.act.org/content/dam/act/unsecured/documents/R2304-CRASE-Essay-Scoring-Model-Performance-02-2023.pdf))뿐이다. 반면 Gilardi 등의 "ChatGPT 일치도 97%"는 같은 모델을 두 번 돌린 결과끼리의 일치이지 독립 평가자 사이의 일치가 아니다 ([Gilardi](https://arxiv.org/abs/2303.15056)).

### (b) 반복 실행·프롬프트·모델 민감도: 드물지만 결과는 일관적이다

Wang & Wang은 50회 반복에서 이진 분류의 Fleiss' kappa(여러 평가자용 카파) 0.93 이상, FOMC 다범주 0.86~0.91을 얻었고, 3~5회 다수결이 GPT-3.5에서 합의율을 약 86%에서 94%로 올렸다. 그러나 같은 논문에서 다수결은 GPT-4o-mini의 F1을 0.75에서 0.84로 올린 반면 GPT-3.5는 오히려 낮췄다 ([Wang & Wang](https://arxiv.org/abs/2503.16974)). 안정성은 타당성이 아니라는 뜻이다. Pangakis는 온도 0.6에서 최소 3회(본인들은 7회 이상) 돌려 "다수 라벨과 일치한 실행 비율"을 일관성 점수로 삼았고, 일관성 1.0인 항목의 정확도가 나머지보다 19.4%p 높았다. Haldar & Hockenmaier의 3회 실행 자기신뢰도 alpha는 모델에 따라 0.27~0.79로 갈렸고 Qwen-3가 세 번 모두 같은 판단을 낸 항목은 61.3%뿐이었다 ([부분](https://arxiv.org/abs/2510.27106)). 프롬프트 민감도도 크다. 모든 모델이 범주 순서에 민감했고 ([Halterman & Keith](https://arxiv.org/abs/2407.10747)), 프롬프트·모델 교체만으로 회귀계수의 부호까지 바뀌었으며 ([Ludwig 등](https://arxiv.org/abs/2412.07031)), 설계 선택이 주석 결과를 12~85%p 흔든다는 예비 초안도 있다 ([Camuffo 등](https://arxiv.org/abs/2601.02370)).

### (c) 수렴·기준 타당도: 독립된 사람 측정과 맞대는 설계가 가장 이식하기 좋다

Bybee는 WSJ 기사를 GPT로 점수화해 월별 지표로 모은 뒤 투자자·CFO 설문과 평균 상관 0.47을 얻었다(설문끼리의 평균은 0.43). 학습 기간 밖 표본에서도 0.46과 0.61이 유지되었다 ([Bybee](https://arxiv.org/abs/2305.02823), v2만 읽음). Jha 등은 어닝콜 투자 점수를 Duke CFO 설문 1,338개 기업-분기에 붙여 점수 1표준편차 상승이 기대 설비투자 4.0% 상승과 연결됨을 보였지만, 단순회귀 R²는 1.4%였다 ([Jha 등](https://www.nber.org/papers/w32161)). 변별 타당도(서로 다른 범주가 다른 내용을 잡는가)는 Kim 등이 정치·기후 위험 점수의 상관과 코사인 유사도로 확인했다 ([Kim 등](https://arxiv.org/abs/2310.17721)). 사람이 대규모로 감사한 고전적 선례는 Baker-Bloom-Davis다(약 12,000건 기사, 65쪽 매뉴얼, 상관 0.86과 0.93, [초록·스니펫](https://users.ssc.wisc.edu/~mchinn/bakerbloomdavis_QJE2016.pdf)). 안전 분야에서는 MOSAIC이 심각도 등급과 사망률의 관계(위험비 1.6~2.4, 상위 등급에서 비단조)를 보인 정도이고, 합성 EHR 대상 [초록 수준]이다 ([MOSAIC](https://arxiv.org/abs/2607.05032)).

### (d) 하류 예측력과 ablation: 금융의 사실상 유일한 검증이며, 단순 기준선이 자주 따라붙는다

Lopez-Lira & Tang은 GPT-4 점수의 롱숏 샤프 비율(Sharpe ratio, 위험 대비 수익)이 2.97, GPT-3.5가 1.66, FinBERT가 −0.33이라고 보였다 ([LLT](https://arxiv.org/abs/2304.07619)). Jha 등은 점수가 Tobin's q와 사전 기반 톤 지표를 통제하고도 미래 설비투자를 설명하며, RoBERTa와의 경쟁 회귀(horse race)에서 ChatGPT 계수는 약 6%만 줄고 RoBERTa 계수는 1.525에서 1.060으로 줄었다고 보고했다(노트는 이를 약 50% 감소로 적었으나 두 값의 산수는 약 30%다). 안전 분야에서는 단순 기준선이 LLM에 근접하는 장면이 반복된다. Bharati 등에서 키워드 규칙의 kappa 0.264가 최고 LLM의 0.275에 거의 닿았고 ([Bharati](https://arxiv.org/pdf/2607.29064)), SAFARI의 심각도 macro-F1은 규칙 기준선 0.444 대 최고 LLM 0.514였으며 ([SAFARI](https://arxiv.org/pdf/2609.20584)), TransportAgents의 NEISS에서는 ordered logit 80.4%가 LLM 시스템 76.41%를 앞섰다 ([TransportAgents](https://arxiv.org/pdf/2601.15519), 표는 추출 요약). 차량 리콜 쪽에서는 Li 등(2025)이 LLM 없이 구조화 변수 XGBoost로 최대 18개월 예측 창에서 안정적이라고 보고했으나 지표는 확인하지 못했고 [초록 수준]이다 ([Li 등](https://api.semanticscholar.org/graph/v1/paper/DOI:10.1111/risa.70052?fields=title,abstract,year,venue,authors)). Jones 등은 무작위 train-test 분할이 시간 의존성을 무시한다며 기존 리콜 예측 연구를 비판했다 ([Jones 등](https://static.nhtsa.gov/esv/pdf/ESV/Proceedings/28/ESV26-289.pdf)).

### (e) 미래 정보 누수·암기·마스킹: 모델은 새고, 프롬프트 지시는 소용없고, 마스킹은 부분 완화다

Sarkar & Vafa는 Llama-2에 2019년 어닝콜 앞부분만 주고 2020년 위험을 예측시켰을 때 6.8%가 "COVID-19"를 말했고, 하원 접전 선거 732곳에서 승자를 70~80% 맞혔으며, 연도·월을 지운 어닝콜의 연도를 상관 0.79로 추정했다 ([Sarkar & Vafa](https://conference.nber.org/conf_papers/f205530/f205530.pdf)). "이 날짜 이후 정보를 쓰지 말라"는 지시는 Sarkar-Vafa, Lopez-Lira-Tang-Zhu(헤드라인 날짜의 연도 정확도가 컷오프 전 98.45%, 후 28.81%), Ludwig 등 세 곳에서 모두 실패했다 ([Lopez-Lira 등](https://arxiv.org/html/2504.14765v2)). 마스킹 후에도 GPT-4는 기업을 70%(제품명까지 가려도 61%) 맞혔고, Ludwig 등의 헤드라인 마스킹은 정확한 이어쓰기를 60건에서 73건으로 오히려 늘렸다. Wu 등은 spaCy TRF 익명화에서 수익률 설명 계수가 2.331에서 0.775로 줄어(저자들은 67% 정보 손실이라 부름) 익명화의 정보 손실이 미래 누수 효과보다 크다고 결론지었다 ([Wu 등](https://arxiv.org/html/2511.15364v1)). Glasserman & Lin은 이름 익명화가 표본 내 성과를 올리는 "주의 분산 효과"를 보였다(25.08bp에서 30.97bp, p=0.066, [G&L](https://arxiv.org/abs/2309.17322)). API 전용 모델에서 쓸 수 있는 프로브는 모델 컷오프 전후 분리, 재식별 질문, 원문 이어쓰기 테스트(Ludwig), 데이터셋 이름을 알려 주고 이어쓰게 한 결과와 알려 주지 않은 결과를 비교하는 방법([Golchin & Surdeanu](https://arxiv.org/html/2308.08493v3))이다. 프롬프트 토큰의 로그확률이 필요한 Min-K%/LAP 계열은 쓸 수 없다 ([Gao 등](https://arxiv.org/pdf/2512.23847v1), 단일 초안).

### (f) 측정오차 보정: 방법론 논문에만 있다

Egami 등의 DSL(Design-based Supervised Learning, 설계 기반 지도학습)은 사람이 라벨링한 소표본의 추출 확률을 알면 LLM 라벨이 얼마나 틀려도 유효한 신뢰구간을 준다. 대리 라벨 정확도가 90%여도 보정 없이 회귀하면 95% 신뢰구간이 참값을 덮는 비율은 약 40%에 그쳤다 ([Egami 등](https://arxiv.org/abs/2306.04746)). PPI(Prediction-Powered Inference)도 같은 취지다 ([Angelopoulos 등](https://arxiv.org/abs/2301.09633), 부분 읽음). Ludwig 등은 125~250건의 검증 표본으로 편향을 추정해 빼면, 보정 전 최악 0.38까지 떨어지던 포함률이 약 0.93으로 회복된다고 시뮬레이션했다. Baumann 등의 "LLM hacking" 연구는 37개 과제·18개 모델·2,361개 가설에서 최신 모델도 약 31%의 가설에서 틀린 결론에 이르렀고, 사람 간 일치도가 높아도 이 위험이 낮아지지 않음을 보였다 ([Baumann 등](https://arxiv.org/abs/2509.08825)).

### (g) 스타일·기간 드리프트: 직접 검증한 논문이 없다

원문 스타일이 바뀔 때 LLM 점수가 안정적인지를 직접 검증한 논문은 찾지 못했다. 일반 증거로 Luu 등은 시간 격차가 클수록 성능이 예상보다 크게 떨어진다고 보고했고 ([Luu 등](https://arxiv.org/abs/2111.07408), [초록]), Chen 등은 같은 API 모델의 행동이 수개월 만에 달라진 사례를 보였다 ([Chen 등](https://arxiv.org/abs/2307.09009), [초록], 수치는 버전마다 다름). Sarkar-Vafa는 기간 간 성능 차이가 누수가 아니라 예측하기 쉬운 정도의 차이일 수 있어 기간 분할만으로는 둘을 가를 수 없다고 경고한다. 따라서 이 영역의 검증은 선례 없는 자체 설계가 된다.

## 헤드라인 숫자는 생각보다 약하다

금융 논문의 "정확도"는 대개 우리가 생각하는 정확도가 아니다. Lopez-Lira & Tang가 내세운 93.3%는 롱숏 포트폴리오가 수익을 낸 날의 비율(hit rate)이고, 저자도 헤드라인 단위 정확도 대신 이를 골랐다고 밝힌다. 초기 반응 hit rate는 GPT-4와 GPT-3.5가 0.93, FinBERT가 0.90으로 거의 같아 모델 간 변별력은 드리프트와 샤프 비율에서만 드러난다 ([LLT](https://arxiv.org/abs/2304.07619)). Kirtac & Germano의 "정확도 0.744"는 사람 감성이 아니라 게시 후 3일 초과수익률의 부호와의 일치이고, 학습셋 크기(193,070)도 명시된 분할로 계산한 약 64%와 맞지 않는다 ([Kirtac & Germano](https://arxiv.org/abs/2412.19245)). 이런 설계로는 점수의 품질과 신호의 존재를 분리할 수 없다. 사람 감사도 대개 작고 불투명하다. Jha 등의 "불일치 1% 미만"은 표본 수가 보고되지 않았고 모델의 선택과 자기 설명의 일관성을 본 것이지 사람과의 일치가 아니다. Peskoff 등은 전문가가 25건만 검토했고(19건 일치) F1 0.57에 사람 간 일치도를 보고하지 않았다. Kim 등은 기존 bigram 위험 지표와의 상관이 0.116~0.147에 그치자 "새 정보를 더한다"고 해석했으나, 개념 불일치나 잡음이라는 대안 해석을 사람 라벨로 배제하지 않았다. 같은 저자들의 working paper 두 편은 철회되었다. Financial Statement Analysis는 v3(2025-02-20)에서, Bloated Disclosures는 v5(2025-10-09)에서 공저자가 재현에 실패하거나 데이터·분석 불일치를 발견해 철회되었다 ([FSA](https://arxiv.org/abs/2407.17866v3), [Bloated](https://arxiv.org/abs/2306.10224)). LLM 점수화 아이디어의 실패라기보다 파이프라인 재현성 문제의 신호지만, 해당 숫자(예: GPT 60.35% 대 애널리스트 52.71%)는 확정된 결과로 인용할 수 없다. 같은 저자의 Transcripts 논문은 검색 결과상 철회 표시가 없다.

안전·결함 분야의 헤드라인도 조건을 따져 읽어야 한다. CRASH의 86%는 리뷰어 5명이 50건을 평가하되 한 명이라도 "맞음"이라 하면 정답으로 인정하는 기준에서의 AV 책임 항목 수치다. 리뷰어끼리의 일치는 53~67%였고, 같은 50건에서 다수 클래스 기준선은 54%, 키워드 규칙은 48%였다. 가장 어려운 failed subsystem은 46%였다(다수 클래스 기준선 22%). SAFARI는 ISO 26262 심각도 S0~S3를 3,000건에서 2명 검토(약 90% 일치)로 라벨링했는데 라벨의 71.1%가 S3로 쏠려 있고, 심각도 macro-F1의 LLM 대 규칙 격차는 0.07 정도였다. SpaceOAR의 "사람 kappa 0.609 대 LLM 0.82~0.92"는 사람끼리의 일치와 LLM 반복 실행 일관성을 비교한 것이다(초록 자체가 intra-model이라 표기). RECALL-MM은 LLM kappa(0.82, 0.91, 0.90)를 3명 다수결에 대해 계산해 사람 Fleiss kappa(0.71, 0.80, 0.85)와 견주었는데, 다수결은 개별 평가자보다 잡음이 적은 기준이라 LLM에 유리하다(동률 항목은 제외). 앱 리뷰 연구는 LLM-사람 kappa(0.34, 0.55, 0.63, 검색 요약)가 사람 간(0.76, 0.70, 0.61)보다 3개 앱 중 2곳에서 낮았고, 프롬프트를 평가 표본 일부(30건)에서 개발했다 ([앱 리뷰](https://arxiv.org/pdf/2605.12657)). ISARC 연구도 프롬프트를 평가에 쓴 같은 자료에서 다듬었다 ([ISARC](https://www.iaarc.org/publications/fulltext/058_ISARC_2024_Paper_172.pdf)). 근본적으로 "심각도"는 사람에게도 어렵다. MAUDE 리뷰어 일치는 "보통" 수준이고, AHRQ 위해 척도의 신뢰도가 낮다는 2차 요약도 있다 ([PSNet](https://psnet.ahrq.gov/issue/reliability-ahrq-common-format-harm-scales-rating-patient-safety-events), [2차]).

Yang et al. 2026(Advanced Engineering Informatics 69, 104135)은 가장 가까운 차량 선행연구지만 조사에서는 본문에 접근하지 못했다(유료). 확인한 것은 서지 정보와 초록 스니펫(정확도 0.93 초과, 리콜 약 29만 건으로 지식베이스 구축)뿐이다 ([Crossref](https://api.crossref.org/works/10.1016/j.aei.2025.104135), [ScienceDirect 초록](https://www.sciencedirect.com/science/article/abs/pii/S1474034625010286), [초록]). 아래는 독자가 앞서 본문을 읽고 DECISIONS.md에 적어 둔 내용이며 이번 조사에서 독립적으로 확인하지 않았다. 10개 LLM의 심각도 분포를 집계하고, 0.93은 사람 라벨 300건 대비 정확도(단일 에이전트는 0.82)이며, 라벨러 수와 사람 간 일치도는 보고하지 않았고, 리콜 문서 약 29만 건으로 지식베이스를 만들어 사례당 약 2만 토큰을 쓰며, 코드·데이터는 요청 시에만 제공된다. 노트가 계산한 바로는, 300건 전제가 맞다면 0.93의 Wilson 95% 신뢰구간은 약 0.895~0.954이다. 순서형 척도에서 정확도만으로는 한 단계 오차와 세 단계 오차를 구분할 수 없다. 리콜 지식베이스를 모델에 주는 이 설계는 우리 계획(모델에 리콜 지식 미제공)과도 다르다.

원문과 노트에 표시된 수치 불일치도 알려 둔다. Gao 등은 설비투자 결과를 "약 19%"라 쓰지만 표의 0.149/0.324는 약 46%다. Lopez-Lira-Tang-Zhu의 프롬프트 전용 결과는 본문에서 96%와 98%로 달리 쓰였고, SAFARI Table 5의 노출(E) 행은 "0/18"이라면서 규칙 기준선보다 높은 LLM 점수를 병기했다. Baumann 등은 대형 모델의 위험을 27%(표)와 31%(본문)로, 문헌 검토 규모를 93편과 103편으로 다르게 적었다. 두 노트는 Glasserman & Lin의 Thomson Reuters 표본 수치도 서로 다르게 인용해(81.64 대 77.27, 13.84 대 10.74) 이 보고서는 두 노트에서 일치하는 scraped 표본 수치만 썼다. TransportAgents는 본문과 표 사이 불일치가 지적되었고, Jha 등의 RoBERTa 계수 감소폭은 노트의 "약 50%"와 원 수치의 산수(약 30%)가 어긋난다.

### 사례 비교표

| 사례 (근거 등급) | 점수화 대상 | 실제로 한 검증 | 핵심 숫자 | 주된 약점 |
|---|---|---|---|---|
| [Lopez-Lira & Tang](https://arxiv.org/abs/2304.07619) [전문] | 헤드라인에 대한 YES/NO/UNKNOWN | RavenPack 경쟁 회귀, 12개 모델 비교, 프롬프트 순서 1,000건 | GPT-4 샤프 2.97, GPT-3.5 1.66, FinBERT −0.33. "정확도" 93.3%는 일별 hit rate | 사람 라벨·반복 실행 없음. 초기 반응 hit rate는 0.93/0.93/0.90으로 변별력 작음 |
| [Glasserman & Lin](https://arxiv.org/abs/2309.17322) [전문] | 같은 방식의 헤드라인 점수 | 기업명 익명화 반사실 | 익명 30.97bp 대 원문 25.08bp (scraped, p=0.066) | 사람 라벨 없음. 익명화기 정확도 미측정. 표본 외에서는 유의성 약화 |
| [Bybee](https://arxiv.org/abs/2305.02823) [전문, v2] | 기사별 방향·확신·크기 후 월 지표 | 설문(AAII, Duke CFO, SPF)과 수렴 타당도 | 상관 0.47 (설문끼리 0.43), 기간 밖 0.46/0.61 | 기사 단위 사람 확인 없음. 확신·크기 필드 검증을 못 봄 |
| [Jha 등](https://www.nber.org/papers/w32161) [전문] | 어닝콜의 투자 증감 5지선다 | 수동 점검, CFO 설문, RoBERTa 경쟁 회귀, 컷오프 후·마스킹 재실행 | 1표준편차 = 기대 설비투자 +4.0%, R² 1.4%. 불일치 1% 미만 | 수동 점검 n 미보고, 자기 일관성만 봄. 낮은 R² |
| [Kim-Muhn-Nikolaev 3편](https://arxiv.org/abs/2310.17721) [Transcripts 전문, FSA 부분, Bloated는 상태만] | 위험 점수, EPS 방향 | 사전 지표와의 상관, 이후 예측력 | 상관 0.116~0.147 | 낮은 상관을 장점으로 해석. 2편 철회 |
| [Kirtac & Germano](https://arxiv.org/abs/2412.19245) [전문] | 뉴스 감성 | 수익률 부호 라벨과의 일치 | 정확도 OPT 0.744, FinBERT 0.722, 사전 0.501 | 사람 감성이 아님. 분할 크기 불일치 |
| [Peskoff 등](https://arxiv.org/abs/2407.19110) [부분] | FOMC 문장 5점 | 학부생 정답과 전문가 조정, 전문가 25건 검토 | F1 0.57, 19/25 일치 | 라벨 수·사람 간 일치도 미보고. 반복 실행 없음 |
| [Shah 등](https://arxiv.org/abs/2305.07972) [부분] | FOMC 2,480문장 | 2인 라벨, CPI/PPI 상관 | 일치율 90.68%, zero-shot F1 0.587 대 RoBERTa 0.717, CPI 0.54 | 카파가 아닌 일치율. zero-shot이 미세조정보다 낮음 |
| [Wang & Wang](https://arxiv.org/abs/2503.16974) [전문] | 금융·회계 7개 과제 | 50회 반복, PhraseBank 사람 일치와 비교 | Fleiss kappa 0.86~0.97, 다수결 합의 86%에서 94% | LLM 자기일치와 사람 상호일치는 다른 양. 집계가 어떤 모델에선 F1을 낮춤 |
| [Pangakis 등](https://arxiv.org/abs/2306.00176) [전문, v1] | 사회과학 27개 과제 | 비공개 데이터 11개, 사람 라벨 held-out | 정확도 중앙값 0.85, F1 중앙값 0.707, 9/27 과제는 precision 또는 recall 0.5 미만 | 이진 과제로 분해. 후속 버전 미확인 |
| [Baumann 등](https://arxiv.org/abs/2509.08825) [전문] | 37개 과제, 18개 모델 | 하류 가설 2,361개를 사람 정답과 비교 | 틀린 결론 약 31% | 사회과학 과제 중심. 일부 집계 수치가 본문·표에서 다름 |
| [Sarkar & Vafa](https://conference.nber.org/conf_papers/f205530/f205530.pdf), [Lopez-Lira 등](https://arxiv.org/html/2504.14765v2) [전문] | 누수·기억 직접 검사 | "COVID-19" 유도, 선거 승자, 날짜 회상 | 6.8%, 70~80%, 연도 상관 0.79 / 날짜 연도 정확도 98.45% 대 28.81% | 한쪽 방향 검정(누수는 증명하나 부재는 증명 못 함) |
| [CRASH](https://arxiv.org/pdf/2603.15364) [전문] | AV 충돌 보고서의 원인·책임 | 5명이 50건 검토(10건 겹침) | 86%(AV 책임), 리뷰어 일치 53~67%, 다수 클래스 54% | 한 명이라도 맞다 하면 정답 |
| [SAFARI](https://arxiv.org/pdf/2609.20584) [전문] | ISO 26262 심각도 S0~S3 | 3,000건, 2인 검토 약 90% | 심각도 macro-F1 규칙 0.444 대 LLM 0.514, S3가 71.1% | 격차 작음, 표 불일치 |
| [SpaceOAR](https://suo-abstracts.secure-platform.com/a/gallery/rounds/21/details/3621) [초록] | MAUDE 보고서 6개 분류 과제 | 97건, 3명과 전문의, 조합마다 3회 실행 | 사람 kappa 0.609 대 LLM 0.82~0.92 | 사람 간 일치와 LLM 반복 일관성을 비교. 정답에 평가 대상 리뷰어 포함 |
| [RECALL-MM](https://arxiv.org/html/2503.23213v1) [부분] | CPSC 리콜의 제품·위험·조치 분류 | 3명, 과제당 100건 | 사람 Fleiss 0.71/0.80/0.85, LLM 0.82/0.91/0.90 | 다수결 기준이 유리. 동률 제외, 표본 선택 불명 |
| [앱 리뷰 연구](https://arxiv.org/pdf/2605.12657) [전문] | 사용성 관련 여부 | 2명, 300건 | 사람 kappa 0.76/0.70/0.61, LLM 0.34/0.55/0.63 (검색 요약) | 프롬프트를 평가 표본에서 개발 |
| Yang 등 2026 [초록. 독자 열람 내용은 미검증] | 민원 사건 심각도 | 사람 라벨 300건 대비(독자 열람) | 정확도 0.93 초과(단일 에이전트 0.82) | 라벨러 수·일치도·기준선 불명 |

### 검증 관행의 빈도 매트릭스

| 검증 관행 | 흔한 정도 | 대표 근거 |
|---|---|---|
| 온도 0 등 디코딩 고정 | 금융에서 거의 보편 | LLT, G&L, Kim 등, Wang & Wang |
| 사전·FinBERT·소형 모델과 비교 | 금융에서 흔함 | LLT, Jha, Kirtac & Germano, Shah |
| 하류 예측력 | 금융에서 흔함, 사실상 유일한 검증인 경우가 많음 | LLT, G&L, Kirtac & Germano |
| 모델 컷오프 이후 표본 | 2023년 이후 논문에서 흔함 | LLT, Jha, Kim 등, Bybee |
| 사람 정답 세트와 우연 보정 일치도 | 드묾. FOMC·방법론·일부 안전 연구에 집중 | WCB, RECALL-MM, 앱 리뷰, SpaceOAR |
| 사람 감사의 표본 수 보고 | 금융에서 드묾 | Jha, Kim 등(미보고) |
| 사람-사람 기준선 | 드묾 | Ziems, Zheng, RECALL-MM, alt-test |
| 반복 실행 안정성 | 드묾 | Wang & Wang(50회), Pangakis(7회 이상), SpaceOAR(3회) |
| 프롬프트 변형의 수치화 | 드묾 | LLT(순서, 1,000건), Ludwig, Camuffo |
| LLM 자기 확신의 보정 점검 | 매우 드묾 | 철회된 FSA뿐 |
| 증거 인용의 존재·근거 검증 | 거의 없음 | ISARC(서술에 없는 요인 13.33%)가 가장 가까움 |
| 프롬프트 개발 표본과 평가 표본 분리 | 방법론 문헌은 요구, 응용에서는 자주 어김 | ISARC, 앱 리뷰, 원전 연구는 어긴 사례 |
| 마스킹의 재식별 검증 | 드묾 | Sarkar-Vafa, Lopez-Lira 등, Wu 등 |
| 측정오차 보정(DSL, PPI, Ludwig) | 조사한 응용 논문에서는 보지 못함 | 방법론 논문에서만 시연 |
| LLM 심각도에서 리콜 예측까지 시간 분할 | 접근 가능한 범위에서 못 찾음 | Jones 등은 LLM을 요약에만 사용 |
| 원문 스타일 변화에 대한 점수 안정성 | 못 찾음 | |

## 우리 검증 계획에 주는 시사점

근거 유형을 세 가지로 표시한다. [문헌]은 위에서 인용한 논문이 직접 말하는 내용, [노트 계산·종합]은 조사 노트가 직접 돌린 시뮬레이션이나 여러 논문을 엮은 종합, [작성자 추론]은 이 보고서 작성자의 판단이다. 뒤의 두 가지는 문헌의 확정된 결론이 아니다.

**1. 150건 held-out의 크기.** [문헌] 권고 크기는 Pangakis 250~1,250건, Ludwig 125~250건, McLaren 층화 수백 건, Törnberg 범주당 20~30건이라 150건은 하한 쪽이지만 범위 안이다. [노트 계산] 노트의 시뮬레이션(두 평가자가 공통 잠재값에 독립 잡음을 더한 뒤 4단계로 자른 가정, 클래스 비율 약 25/30/30/15, 시뮬레이션 데이터 200개)에서 진짜 QWK가 약 0.65일 때 95% 신뢰구간 반폭은 n=30에서 ±0.21, 50에서 ±0.16, 100에서 ±0.11, 150에서 ±0.095, 200에서 ±0.08이고, 진짜 값이 약 0.43이면 n=150에서 ±0.13이다. "0.65 근처인가 0.45 근처인가"는 가르지만 "0.58 대 0.65"는 못 가른다. 이진 플래그는 더 나쁘다. 평가자 둘이 민감도·특이도 90%일 때 n=150의 Cohen's kappa 반폭은 유병률 50%에서 ±0.12, 20%에서 ±0.15, 10%에서 ±0.18, 5%에서 ±0.20이며 kappa 값 자체가 0.64에서 0.25로 떨어진다. [작성자 추론] 결론은 이렇다. 150건은 일치 수준을 약 ±0.1로 추정하는 데는 충분하고, "사람만큼 좋다"를 입증하거나 희귀 플래그를 평가하기에는 부족하다. dev 50건은 ±0.16이라 모델 간 순위를 가르지 못하므로 모델 비교는 비용·출력 형식 준수율 같은 거친 기준으로만 하는 편이 정직하다. 그리고 모델 후보와 선택 기준은 채점 전에 정해 두어야 한다. Baumann 등은 사람 라벨로 모델을 고르는 것이 위험을 약 4%p만 낮춘다고 보고했다.

**2. 어떤 일치 통계를 쓸 것인가.** [노트 종합] 0~3 심각도와 0~2 specificity에는 QWK를 기본으로 하고 Spearman 상관, MAE, 혼동행렬을 곁들이며, LLM이 체계적으로 한 단계 높게(또는 낮게) 주는지 보려고 평균 부호 차이도 보고한다. QWK는 이런 일률적 편향을 가릴 수 있기 때문이다. 반복 실행 안정성에는 순서 거리를 쓴 Krippendorff's alpha를 쓴다. 이진·다중 라벨 플래그에는 라벨별로 유병률, 관측 일치율, Cohen's kappa, 양성 클래스 precision/recall/F1을 보고하고, 유병률이 약 20% 미만이거나 80% 초과이면 AC1이나 PABAK를 더한다. 모든 수치에 부트스트랩 95% 신뢰구간을 붙인다. [문헌] 일치율 단독은 어느 점수 유형에도 충분하지 않다는 것이 최근 방법론 논문들의 공통 입장이고, QWK의 이론적 한계를 지적한 Warrens의 논문은 [초록]만 확인했다. [작성자 추론] 파일럿에서 나온 불일치(걱정 문장을 증거로 인용, 경계 사례)는 한 단계 오차일 가능성이 크다. Peskoff 등은 FOMC 오차의 대부분이 인접 범주 사이였고 GPT-4가 Neutral을 과다 예측했다고 보고했다. 우리도 0과 1 쪽으로 쏠리는지 인접 범주 오차 분석으로 확인할 만하다.

**3. 30건 이중 라벨 기준선.** [노트 계산] 30건이면 사람-사람 QWK의 반폭이 ±0.2~0.4라 "천장"이 매우 부정확하다. LLM이 사람만큼 좋다는 주장은 이 표본으로 할 수 없고 큰 미달만 검출된다. [문헌] alt-test는 3명 이상이 50~100건에 라벨을 붙여야 하며, 2명이면 LLM이 한쪽에 더 가까운지만 확인할 뿐 합의 신호가 없다고 Calderon 등이 설명한다. 에세이 채점의 "0.10 이내" 관례는 [2차]다. [노트 종합] 현실적 대안은 같은 30건에서 LLM-사람 kappa와 사람-사람 kappa를 같은 통계·같은 신뢰구간으로 나란히 보고하고, 사람이 일치한 항목과 불일치한 항목에서 LLM 정확도를 따로 내는 것이다(Penn 연구의 방식). 여력이 있으면 50~100건과 제3의 라벨러로 늘린다. [문헌] Baumann 등은 사람 간 일치가 높아도 하류 결론이 안전하다는 보장이 아니라고 보였다. [작성자 추론] 심각도는 CRASH의 53~67%나 MAUDE의 "보통"처럼 사람끼리도 낮게 일치하는 개념이다. 사람-사람 kappa가 낮게 나와도 이상하지 않으며, 그 경우 앵커 문구를 손보되 천장이 낮다고 그대로 서술하면 된다.

**4. 블라인드 라벨링.** [문헌] Pangakis는 사람과 LLM에 같은 코드북을 주라고 하고(없으면 개념 간극이 생김), MT-Bench에서는 사람의 선택이 GPT-4와 달랐을 때 GPT-4의 판단을 보여 주자 34%가 선택을 바꿀 의향을 보였다(간접 증거). 라벨러 앵커링의 크기를 직접 잰 논문은 찾지 못했다. [작성자 추론] LLM 출력을 보지 않은 사람이 라벨링한다는 계획은 문헌의 절차와 맞고 비용도 없다. 코드북 버전을 기록하고 held-out 라벨은 채점 전까지 LLM 출력과 분리해 둔다.

**5. dev/held-out 분리.** [문헌] Pangakis, Törnberg, McLaren, Halterman & Keith 모두 프롬프트·코드북 수정은 dev에서만 하고 최종 성능은 한 번도 보지 않은 라벨로 낸다. 튜닝에 쓴 표본을 다시 채점하는 것은 과적합이라고 Pangakis는 못 박는다. 위반 사례는 ISARC, 앱 리뷰 연구, 원전 연구(튜닝과 평가가 같은 라벨 풀에서 이뤄진 것으로 보임)다. Baumann 등은 모델·프롬프트·파라미터·지표·합격 기준의 사전 등록과 시도한 모든 구성의 보고를 권한다. [작성자 추론] 날짜가 찍힌 파일 하나면 사전 등록으로 충분하며, held-out은 사전 선언한 구성당 1회만 채점한다. dev 일치도는 낙관적이라 진단 용도로만 쓴다. 표본 틀도 중요하다. [문헌] Egami 등의 DSL은 포함 확률을 알고 있는 표본을 요구하고 목표 기간 문서가 라벨 표본에 없으면 가정이 깨진다. [노트 종합] 따라서 150건은 연도와 스타일(소비자 작성체 대 에이전트 요약체)로 층화하고 포함 확률을 기록하며 2022~2025년 텍스트도 넣는 편이 좋다.

**6. 반복 실행 3회.** [문헌] 최소 3회는 Pangakis의 기준이고(본인들은 7회 이상), Haldar & Hockenmaier와 SpaceOAR도 3회, Reiss는 10회, Wang & Wang은 50회라 3회는 하한이다. [노트 종합] 온도 0이어도 완전 결정적이지 않을 수 있으므로 3회는 그 점검도 겸한다. 불일치가 있으면 중앙값이나 최빈값으로 집계하되 같은 집계를 held-out에도 적용하고, 일관성 점수(최빈 라벨과 일치한 실행 비율)와 순서형 alpha를 보고한다. 반복은 dev뿐 아니라 held-out 일부에서도 해 보라는 것이 Haldar와 Reiss의 시사다. 프롬프트 의역 몇 개와 라벨 순서 점검(Halterman)은 값싼 추가다. [작성자 추론] 현재 파이프라인이 단일 호출 점수를 쓰므로 단일 호출의 잡음을 재는 3회는 목적에 맞다. 다만 Flash-Lite급 소형 모델은 덜 안정적일 수 있다. Baumann 등은 작은 모델의 위험이 더 높다고 보였지만 Flash-Lite는 연구 대상이 아니었으니 경고로만 읽는다.

**7. 증거 인용 검증.** [문헌] 인용문이 원문의 정확한 부분 문자열인지 보는 검사(따옴표·공백·줄바꿈 정도의 정규화만 허용)는 실무자 자료에만 있고 [초록 수준]이다 ([실무자 자료](https://benwhalley.github.io/soak/explanation/quote-verification-approach.html)). 인용이 존재한다는 것이 인용이 점수를 뒷받침한다는 뜻은 아니다. 가장 가까운 선례는 ISARC의 "서술에 없는 요인 13.33%" 감사이며, 인용 충실도를 잰 동료심사 논문은 찾지 못했다. [작성자 계산] 현재의 13/13(대소문자 무시)은 좋은 신호지만, 13건에서 전부 통과해도 불일치율의 정확 이항 95% 상한은 약 25%이므로 파일럿으로만 읽는다. [작성자 추론] 정규화 범위를 미리 고정해 전수 자동 검사를 하고, 30건 이중 라벨 세트에서 "이 인용이 점수를 뒷받침하는가"를 사람이 지지/부분/무관으로 판정하면 문헌에 없는 충실도 추정치가 나온다. 파일럿에서 보인 "걱정 문장을 증거로 인용"하는 오류는 부분 문자열 검사로는 잡히지 않는 종류이므로, 코드북에 그 유형을 명시했는지 확인한다.

**8. 마스킹과 API 전용 누수 프로브.** [문헌] 마스킹은 부분 완화일 뿐이고(e절의 70%, 61%, 연도 상관 0.79, Ludwig의 60건에서 73건, Wu의 정보 손실), 날짜 제한 프롬프트는 효과가 없으며, 가장 깨끗한 증거는 모델 데이터 경계 이후 성능이다. [노트 종합] API만으로 가능한 것은 다음과 같다. 첫째, 호출한 모델 버전의 출시일을 보수적 경계로 삼고 ±6~12개월 민감도를 보며(유효 컷오프가 공시와 다르다는 보고는 [초록], [Cheng 등](https://arxiv.org/abs/2403.12958)), 테스트 창 2022~2025 자체를 경계 전후로 쪼개 증분 성능을 따로 낸다. 둘째, 마스킹된 텍스트에서 제조사·모델·연식·부품을 재식별시키는 질문을 500~1,000건 하고 최빈값 추측 기준선과 비교한다. 셋째, 원문 앞부분 이어쓰기와 guided-vs-general 지시 비교를 연도별로 한다. 넷째, 모델에게 리콜 사실을 직접 물어 경계 전후 정확도를 비교한다. 프롬프트 로그확률이 필요한 Min-K%/LAP는 불가능하다. Gemini 공식 자료는 출력 토큰의 로그확률만 언급하며, 프롬프트 토큰 로그확률 지원 여부는 API 레퍼런스로 확인하지 못했다 ([Google 블로그](https://developers.googleblog.com/unlock-gemini-reasoning-with-logprobs-on-vertex-ai/), [2차]). [작성자 추론] 모든 프로브는 한쪽 방향 검정이라 통과해도 부재의 증명이 아니므로 "진단"으로 보고한다. 브랜드·모델·연식·날짜·캠페인 번호를 가렸더라도 고유 기술명과 증상 서술로 연식을 추정할 수 있다는 것이 Sarkar-Vafa의 연도 추정(상관 0.79)에서 유추되는 위험이다.

**9. 시간 분할 ablation A/B/C/D.** [문헌] Jones 등이 무작위 분할을 비판했고, NHTSA 리콜 필드 분류 연구(arXiv 2609.16267)는 out-of-time 분할을 썼으며, 경쟁 회귀와 중첩 비교는 He 등([ChronoBERT](https://arxiv.org/html/2502.21206v3)), Gao 등, Wu 등이 쓴 설계이고, Grimmer & Stewart([Text as Data](https://web.stanford.edu/~jgrimmer/tad2.pdf))는 자동 텍스트 분석을 사람 코딩·다른 측정·외부 사건과 대조해 검증하라는 원칙을 제시했다. 단순 기준선만으로 ML 우위가 사라진 사례도 보고된다 ([Kapoor & Narayanan](https://pmc.ncbi.nlm.nih.gov/articles/PMC10499856), [2차]). [노트 종합] 증분 AUC와 PR-AUC를 테스트 연도별 블록 부트스트랩 신뢰구간으로 내는 것, 연도 안에서 LLM 점수를 무작위로 섞은 플라시보에서 증분이 0으로 붕괴하는지 확인하는 것(무작위 잡음 대조군을 쓴 [Look-Ahead-Bench](https://arxiv.org/pdf/2601.13770)와 셔플 임베딩 플라시보를 쓴 Lopez-Lira 등에서 유추), 경계 전후의 증분 차이를 비교하는 것은 노트의 제안이며, 마지막은 검증된 적 없는 방법론이다. [작성자 추론] A→B→C→D 구조 자체는 맞지만 C−B의 증분은 "LLM 점수의 효과"와 "텍스트를 썼다는 것 자체의 효과"를 구분하지 못한다. B에 TF-IDF나 임베딩, 키워드 심각도 사전(fire, stall, airbag 등)을 더한 변형을 추가해야 "LLM 점수화가 단순 텍스트 특징보다 낫다"고 말할 수 있다. 테스트 기간의 리콜 이벤트 수와 그에 따른 신뢰구간도 함께 보고하고, 프롬프트를 리콜 라벨에 맞춰 조정하지 않는다(노트가 지적하는 순환/누수 위험). 2021 검증 연도는 모델 선택에만 쓴다. Ludwig 등의 분류로는 리콜 예측용 특성은 예측 문제라 누수가 핵심이고, "LLM 심각도가 높을수록 리콜 승산이 X배"처럼 계수를 해석하는 주장을 하면 DSL/PPI류 보정이나 최소한 라벨 표본의 불확실성 반영이 필요하다. 150건은 Ludwig의 125~250건 범위에 든다.

**10. 스타일 드리프트.** [문헌] 직접 선례는 없고, Sarkar-Vafa는 기간 효과와 누수를 분할만으로 분리할 수 없다고 경고한다. [노트 종합, 선례 없는 설계] 월·연·스타일별 점수 분포 이동(성분·텍스트 길이 통제), 한 스타일을 내용 보존 재작성 후 재채점하는 스타일 교환(300~500건, 재작성의 의미 보존은 소표본 수작업 확인), 기간·스타일별 사람 라벨 일치와 보정, 2021년 이후 에이전트 요약체와 이전 소비자 작성체의 증분 AUC 분리, 프로젝트 시작과 끝에 고정 앵커 세트를 재채점해 API 드리프트 점검. [작성자 추론] 에이전트 요약체는 학습 기간에 없고 테스트 기간의 약 21%인데, 모델 경계·스타일 변화·테스트 기간이 시간상 겹친다. 그래서 "경계 이후 성능 하락"이 누수 부재의 증거인지 스타일 효과인지 단독 분할로는 가를 수 없다. 스타일 교환 재채점이 둘을 가르는 가장 값싼 도구다.

**11. 희귀 failure mode.** [문헌] Törnberg는 범주당 20~30건을 최소선으로 보고, Pangakis는 유병률 1% 미만이면 훨씬 많이 필요하다고 하며, Egami 등은 포함 확률이 알려진 층화·과표집을 허용한다. [노트 계산] 150건 무작위 표본은 유병률 약 15~20% 이상의 라벨에서만 클래스별 지표를 지탱하고, 이진 kappa 반폭은 ±0.15~0.20이다. [작성자 추론] 희귀 라벨은 세 방법 중 하나로 다룬다. 사전에 과표집하고 가중치를 기록하거나, 인접 라벨을 합치거나, 양성 수가 부족하다고 밝히고 기술 통계만 낸다. kappa 대신 유병률·관측 일치율·AC1을 병기한다. 라벨 간 변별 타당도(Kim 등의 상관·코사인 유사도 방식)로 모드들이 같은 내용을 중복해 잡지 않는지도 점검한다.

**12. 무엇을 보고할 것인가.** [문헌] Törnberg는 하위 집단별 보고와 실패 사례 기술, 프롬프트·설정 공개를 요구하고, Baumann 등은 모든 모델·버전·프롬프트·파라미터·선택 경위와 라벨 공개를 권한다. [작성자 추론] 필수 항목은 모델 버전 문자열·실행 날짜·온도·프롬프트·집계 규칙, dev와 held-out을 구분한 표, 모든 지표의 95% 신뢰구간, 사람-사람 대 LLM-사람 병렬 보고, 연도·스타일별 층화 성능, 반복 실행 일관성, 증거 인용 존재율과 지지율, 기준선 대비 증분 효과, 경계 전후 분리 결과, 마스킹 프로브 결과(진단임을 명시), 그리고 한계 문단(폐쇄 모델과 학습 데이터 불명, 경계와 테스트 기간의 겹침, 부분적 마스킹, 스타일 변화, 사람 심각도 신뢰도의 한계)이다. 첫 파일럿의 7/9는 "10건 파일럿, 작성자 자신의 임시 라벨 대비"로 표기해야 하며, 9건에서 7건의 Wilson 95% 신뢰구간은 약 0.45~0.94다(작성자 계산).

## 마감 안에 할 최소 방어 패키지와 풀리지 않은 질문

아래 우선순위는 [작성자 추론]이며, 각 항목의 근거는 위의 번호별 절에 있다.

| 단계 | 할 일 | 비용 |
|---|---|---|
| 1단계 (반드시) | 모델 버전·프롬프트·온도·집계 규칙·지표·합격선을 날짜 찍은 파일로 고정하고, held-out은 선언한 구성당 1회만 채점한다 | 공짜 |
| 1단계 | 150건을 blind로 라벨링한다. 연도·스타일로 층화하고 포함 확률을 기록하며 2022~2025와 에이전트 요약체를 포함한다 | 사람 시간 |
| 1단계 | QWK, Spearman, MAE, 혼동행렬, 평균 부호 차이, 플래그별 kappa/precision/recall/유병률을 모두 부트스트랩 신뢰구간과 함께 보고한다 | 공짜 |
| 1단계 | 30건 이중 라벨로 사람-사람과 LLM-사람을 같은 통계로 병렬 보고하고 ±0.2~0.4의 한계를 명시한다 | 사람 시간 |
| 1단계 | 시간 분할 ablation에 텍스트 전용 기준선과 점수 순열 플라시보를 더하고, 테스트 창을 모델 경계 전후로 쪼개 보고한다 | 공짜~저렴 |
| 1단계 | dev에서 3회 반복(일관성 점수, alpha), 증거 인용 자동 부분 문자열 검사 전수, 30건에 대한 사람의 지지 판정을 한다 | 저렴 |
| 1단계 | 한계 문단에 폐쇄 모델, 경계 겹침, 부분 마스킹, 스타일 변화, 사람 심각도 신뢰도를 쓴다 | 공짜 |
| 2단계 (여력 있으면) | 마스킹 재식별 프로브 500~1,000건, 원문 이어쓰기 프로브, 스타일 교환 재채점이나 점수 분포 이동, 앵커 세트 재채점 | 수천 호출 |
| 3단계 (미루고 한계로 명시) | alt-test(3인 라벨), DSL/PPI 보정(계수 해석 주장을 할 때만), 프롬프트·모델 다중 우주, 시간 제한 모델 비교, 1,000건 규모 라벨 | 사람 시간·엔지니어링 |

풀리지 않은 질문은 다음과 같다. 첫째, Yang et al. 2026의 본문을 확인하지 못해 라벨러 수·일치도·기준선·리콜 예측 사용 여부를 독립적으로 검증하지 못했다. 둘째, LLM 심각도 점수로 리콜을 시간 분할 예측한 선례가 접근 가능한 범위에 없어서 우리 결과를 견줄 기준이 없다. 셋째, 소비자가 쓴 비정형 불만 텍스트에서 기대할 일치도 수준은 FOMC·어닝콜 같은 격식 텍스트의 수치와 다를 수 있고, 4단계 순서형 정답 세트의 크기 공식도 없다. 우리 dev 라벨 분포로 직접 검정력을 계산해야 한다. 넷째, 라벨러 앵커링의 크기, 증거 인용 충실도, 마스킹이 충분한지 판단하는 기준, 스타일 변화에 대한 LLM 점수 안정성은 문헌에서 다룬 곳을 찾지 못했다. 다섯째, Gemini의 프롬프트 토큰 로그확률 지원 여부는 확인하지 못했다. 여섯째, Hansen & Kazinnik, Chen-Kelly-Xiu 본문, de Kok, Carlson & Burbano, SpaceOAR 저널판은 [초록 수준]이고 회계 저널(JAR, TAR 등)은 체계적으로 검색하지 않았다.

## 결론

이 문헌이 알려 주는 것은 "kappa가 얼마면 합격"이라는 숫자가 아니다. 검증의 무게중심이 점수의 정확도에서 점수를 쓴 결론의 견고함으로 옮겨 갔다는 점이다. Ludwig 등과 Baumann 등은 정확도가 높아 보여도 하류 결론이 틀릴 수 있고, 그 방어는 사전에 고정한 설정, 무작위로 뽑은 소규모 사람 라벨, 설정 변경에 대한 민감도 보고라고 말한다. 우리 계획은 이 방어선의 뼈대를 이미 갖췄고, 시간 분할과 기준선 비교는 오히려 조사한 금융 응용 논문 다수보다 엄격하다. 약한 곳은 세 군데다. 30건 이중 라벨로는 사람 천장이 흐릿하고, C와 B의 비교만으로는 LLM 점수화의 몫과 텍스트 자체의 몫이 섞이며, 모델 경계·스타일 변화·테스트 기간이 겹쳐 있다. 발표에서는 "150건 기준 QWK는 얼마(신뢰구간), 사람-사람은 이만큼(넓은 신뢰구간), 시간 분할에서 텍스트 전용 기준선 대비 증분은 이만큼"이라는 문장을 한계와 함께 말하는 편이 어떤 단일 정확도 숫자보다 방어 가능하다.

## 출처

근거 등급은 [전문], [부분], [초록], [2차] 순으로 신뢰도가 낮아진다. 링크와 식별자는 조사 노트에 적힌 그대로다.

**금융·경제·회계 텍스트 점수화**

- Lopez-Lira & Tang, Can ChatGPT Forecast Stock Price Movements? [전문]: https://arxiv.org/abs/2304.07619
- Glasserman & Lin, Assessing Look-Ahead Bias in Stock Return Predictions Generated by GPT Sentiment Analysis [전문]: https://arxiv.org/abs/2309.17322
- Bybee, Surveying Generative AI's Economic Expectations (v2만) [전문]: https://arxiv.org/abs/2305.02823
- Jha, Qian, Weber, Yang, ChatGPT and Corporate Policies (NBER WP 32161) [전문]: https://www.nber.org/papers/w32161
- Kim, Muhn, Nikolaev, From Transcripts to Insights [전문]: https://arxiv.org/abs/2310.17721
- Kim, Muhn, Nikolaev, Financial Statement Analysis with LLMs (v3 철회) [부분]: https://arxiv.org/abs/2407.17866v3 , https://arxiv.org/html/2407.17866v2
- Kim, Muhn, Nikolaev, Bloated Disclosures (v5 철회, 철회 상태만 확인) [초록]: https://arxiv.org/abs/2306.10224
- Kirtac & Germano, Sentiment trading with large language models [전문]: https://arxiv.org/abs/2412.19245
- Chen, Kelly, Xiu 슬라이드 및 토론문 [초록]: https://jacobslevycenter.wharton.upenn.edu/wp-content/uploads/2024/09/ExpectedReturnAndLLM_Discussion_SophiaZhengziLi_NoPause.pdf
- Hansen & Kazinnik, Can ChatGPT Decipher Fedspeak? [초록]: https://www.frbsf.org/research-and-insights/publications/system-research-richmond-fed/2024/03/can-chatgpt-decipher-fedspeak/
- Peskoff 등, GPT Deciphering Fedspeak [부분]: https://arxiv.org/abs/2407.19110
- Shah, Paturi, Chava, Trillion Dollar Words [부분]: https://arxiv.org/abs/2305.07972
- Words That Unite The World (WCB) [부분]: https://arxiv.org/abs/2505.17048
- Wang & Wang, Assessing Consistency and Reproducibility in the Outputs of LLMs [전문]: https://arxiv.org/abs/2503.16974
- Camuffo 등, Variance-Aware LLM Annotation for Strategy Research (예비 초안) [전문]: https://arxiv.org/abs/2601.02370
- Baker, Bloom, Davis, Economic Policy Uncertainty (QJE 2016) [초록·스니펫]: https://users.ssc.wisc.edu/~mchinn/bakerbloomdavis_QJE2016.pdf

**어노테이션·일치도·검증 방법론**

- Gilardi, Alizadeh, Kubli, ChatGPT outperforms crowd-workers [전문]: https://arxiv.org/abs/2303.15056
- Ziems 등, Can LLMs transform computational social science? [전문]: https://arxiv.org/abs/2305.03514
- Pangakis, Wolken, Fasching, Automated annotation with generative AI requires validation (v1) [전문]: https://arxiv.org/abs/2306.00176
- Törnberg, Best practices for text annotation with large language models [전문]: https://arxiv.org/abs/2402.05129
- Calderon, Reichart, Dror, The Alternative Annotator Test (alt-test) [전문]: https://arxiv.org/abs/2501.10970
- Halterman & Keith, Codebook LLMs [부분]: https://arxiv.org/abs/2407.10747
- Baumann 등, Large language model hacking [전문]: https://arxiv.org/abs/2509.08825
- Ludwig, Mullainathan, Rambachan, Large Language Models: An Applied Econometric Framework (NBER WP 33344) [부분]: https://arxiv.org/abs/2412.07031
- Egami, Hinck, Stewart, Wei, Design-based supervised learning (DSL) [전문]: https://arxiv.org/abs/2306.04746
- Angelopoulos 등, Prediction-powered inference [부분]: https://arxiv.org/abs/2301.09633
- McLaren 등, Magic Words or Methodical Work? [부분]: https://arxiv.org/abs/2603.26898
- Zheng 등, MT-Bench / Chatbot Arena [부분]: https://arxiv.org/abs/2306.05685
- Chiang & Lee [부분]: https://arxiv.org/abs/2305.01937
- Haldar & Hockenmaier [부분]: https://arxiv.org/abs/2510.27106
- Chen, Zaharia, Zou, How is ChatGPT's behavior changing over time? [초록]: https://arxiv.org/abs/2307.09009
- Kappa paradox 사례 연구 [부분]: https://pmc.ncbi.nlm.nih.gov/articles/PMC5712640/
- ACT R2304 에세이 채점 성능 보고서 [2차]: https://www.act.org/content/dam/act/unsecured/documents/R2304-CRASE-Essay-Scoring-Model-Performance-02-2023.pdf
- Warrens, Some paradoxical results for the quadratically weighted kappa [초록]: https://www.cambridge.org/core/journals/psychometrika/article/some-paradoxical-results-for-the-quadratically-weighted-kappa/BFBA88B72EF53081B4F11C26C2A4A50A
- 증거 인용 검증 실무 자료 [초록]: https://benwhalley.github.io/soak/explanation/quote-verification-approach.html

**차량·안전·사고·민원 서술**

- Yang, Wang, Chiclana, Chen (2026), Advanced Engineering Informatics 69, 104135 [초록]: https://www.sciencedirect.com/science/article/abs/pii/S1474034625010286 , https://api.crossref.org/works/10.1016/j.aei.2025.104135
- Jones 등, A Check Engine Light for the Automotive Industry (ESV-26 paper 289) [전문]: https://static.nhtsa.gov/esv/pdf/ESV/Proceedings/28/ESV26-289.pdf
- Li 등 (2025), XGBoost-based risk prediction model for massive vehicle recalls, Risk Analysis [초록]: https://api.semanticscholar.org/graph/v1/paper/DOI:10.1111/risa.70052?fields=title,abstract,year,venue,authors
- CRASH (arXiv 2603.15364) [전문]: https://arxiv.org/pdf/2603.15364
- SAFARI (arXiv 2609.20584) [전문]: https://arxiv.org/pdf/2609.20584
- Bharati 등, Arkansas 치명 사고 코딩 (arXiv 2607.29064) [전문]: https://arxiv.org/pdf/2607.29064
- NHTSA 리콜 필드 분류, 시간 분할 (arXiv 2609.16267) [부분]: https://arxiv.org/html/2609.16267v1
- TransportAgents (arXiv 2601.15519) [부분]: https://arxiv.org/pdf/2601.15519
- SpaceOAR MAUDE 연구 (SUO 2024 초록) [초록]: https://suo-abstracts.secure-platform.com/a/gallery/rounds/21/details/3621
- Penn Medicine 안전 사건 서술 (medRxiv) [전문]: https://medrxiv.org/content/10.1101/2024.09.18.24313893.full.pdf
- RECALL-MM [부분]: https://arxiv.org/html/2503.23213v1
- 앱 리뷰 gpt-4.1 대 사람 2인 (arXiv 2605.12657) [전문]: https://arxiv.org/pdf/2605.12657
- ISARC 2024, OSHA 추락 사망 서술 [전문]: https://www.iaarc.org/publications/fulltext/058_ISARC_2024_Paper_172.pdf
- 원전 Station Condition Records (arXiv 2409.00091) [전문]: https://arxiv.org/pdf/2409.00091
- MOSAIC (arXiv 2607.05032) [초록, 일부 본문]: https://arxiv.org/abs/2607.05032
- AHRQ 위해 척도 신뢰도 요약 (PSNet) [2차]: https://psnet.ahrq.gov/issue/reliability-ahrq-common-format-harm-scales-rating-patient-safety-events

**누수·마스킹·기준 타당도·드리프트**

- Sarkar & Vafa, Lookahead bias in pretrained language models (NBER 학회 초안) [전문]: https://conference.nber.org/conf_papers/f205530/f205530.pdf
- Lopez-Lira, Tang, Zhu, The Memorization Problem [전문]: https://arxiv.org/html/2504.14765v2
- Gao, Jiang, Yan, Lookahead Propensity (단일 초안) [전문]: https://arxiv.org/pdf/2512.23847v1
- Golchin & Surdeanu, Time Travel in LLMs [전문]: https://arxiv.org/html/2308.08493v3
- Wu 등, Anonymization and Information Loss [부분]: https://arxiv.org/html/2511.15364v1
- He 등, ChronoBERT / ChronoGPT [전문]: https://arxiv.org/html/2502.21206v3
- Grimmer & Stewart, Text as Data (Political Analysis 2013) [전문]: https://web.stanford.edu/~jgrimmer/tad2.pdf
- Kapoor & Narayanan, Leakage and the reproducibility crisis (Patterns 2023) [2차]: https://pmc.ncbi.nlm.nih.gov/articles/PMC10499856
- Luu 등, Time Waits for No One! [초록]: https://arxiv.org/abs/2111.07408
- Gemini logprobs 관련 Google 블로그 [2차]: https://developers.googleblog.com/unlock-gemini-reasoning-with-logprobs-on-vertex-ai/
- Cheng 등, Dated Data (유효 컷오프) [초록]: https://arxiv.org/abs/2403.12958
- Benhenda, Look-Ahead-Bench (단일 저자 프리프린트, 신뢰도 낮음) [전문]: https://arxiv.org/pdf/2601.13770
