"""01 데이터: 원본 → 1차 전처리 → 위험한 리콜 · 위험 신고, 그리고 전처리 전후 비교표

    리콜   원본_리콜.csv        NHTSA 원본 그대로 (캠페인 x 차종 x 연식 x 부품 세부명, 29열)
           1차전처리_리콜.csv    팀 1차 전처리 (필요한 7열, 부품 세부명 → 부품 분류)
           위험리콜.csv         결과 설명에 위험 표현이 있거나 운행 중지 · 실외 주차 권고인 캠페인 + 위험 이유
    신고   1차전처리_신고.csv    팀 1차 전처리 (필요한 6열, 부품 세부명 → 부품 분류)
           위험신고.csv         LLM 심각도 2점 이상 신고 중 모델 패널(차종 x 부품, ~2025-06)에 들어가는 것
                               (신고 원문과 근거 문장은 개인정보가 섞일 수 있어 넣지 않는다, data/README.md)
    비교   전처리_전후비교.csv   리콜 · 신고 각각 원본과 1차 전처리를 나란히 (행 · 건수 · 열 · 부품 · 빠진 신고)

원본 신고 파일은 용량이 커서 저장소에 넣지 않는다. 화면에는 발표의 LLM 채점 숫자(채점 건수 · 점수 분포)도 찍는다.

실행    python -X utf8 scripts/final/01_data.py
결과    reports/전처리 데이터/
"""
import re

import pandas as pd

from common import DANGER, DATA_OUT, PANEL, RAW_COMPLAINTS, RAW_RECALLS, TEAM_COMPLAINTS, TEAM_RECALLS, LLM_SCORES

DATA_OUT.mkdir(parents=True, exist_ok=True)


def save(df: pd.DataFrame, name: str) -> None:
    df.to_csv(DATA_OUT / name, index=False, encoding="utf-8-sig")       # 엑셀에서 한글이 깨지지 않게


# %% 1. 리콜: 원본 → 1차 전처리 → 위험한 리콜
raw_r = pd.read_csv(RAW_RECALLS, encoding="utf-8", encoding_errors="replace", low_memory=False)
team_r = pd.read_csv(TEAM_RECALLS, encoding="utf-8-sig")
camp = raw_r.drop_duplicates("CAMPNO")[["CAMPNO", "CONEQUENCE_DEFECT", "DO_NOT_DRIVE", "PARK_OUTSIDE"]].copy()
text = camp.CONEQUENCE_DEFECT.fillna("").str.lower()
reasons = [[k for k, p in DANGER.items() if re.search(p, t)] for t in text]
advisory = camp.DO_NOT_DRIVE.eq("Yes") | camp.PARK_OUTSIDE.eq("Yes")
camp["위험 이유"] = [", ".join(r + (["운행 중지 · 실외 주차 권고"] if a else [])) for r, a in zip(reasons, advisory)]
camp = camp[camp["위험 이유"] != ""].rename(columns={"CONEQUENCE_DEFECT": "결과 설명", "DO_NOT_DRIVE": "운행 중지 권고",
                                                   "PARK_OUTSIDE": "실외 주차 권고"})
danger_r = team_r.merge(camp, on="CAMPNO")                               # 위험한 캠페인만 남는다
save(raw_r, "원본_리콜.csv")
save(team_r, "1차전처리_리콜.csv")
save(danger_r, "위험리콜.csv")
print(f"[1] 리콜 캠페인 {team_r.CAMPNO.nunique()}건 중 위험한 리콜 {danger_r.CAMPNO.nunique()}건")
print("    위험 이유별 캠페인 수: " + ", ".join(f"{k} {v}" for k, v in camp["위험 이유"].str.split(", ").explode().value_counts().items()))


# %% 2. 신고: 1차 전처리 → LLM 점수 → 위험 신고
team_c = pd.read_csv(TEAM_COMPLAINTS, encoding="utf-8-sig", dtype={"접수일": str, "연식": str})
llm = pd.read_csv(LLM_SCORES, encoding="utf-8-sig", low_memory=False,
                  usecols=["ODINO", "scored", "unscorable", "potential_severity", "failure_modes"])
llm = llm.rename(columns={"scored": "LLM 채점됨", "unscorable": "판단 불가", "potential_severity": "심각도", "failure_modes": "고장 유형"})
scored = team_c.merge(llm, on="ODINO", how="left")
scored["위험 신고"] = (scored["LLM 채점됨"].eq(True) & scored["판단 불가"].eq(False) & (scored["심각도"] >= 2)).astype(int)
# 모델 패널에 있는 차종 x 부품 · 2025-06까지 (연식 9999 · 부품 UNKNOWN은 여기서 빠진다), 보증 기간과 상관없이 모두
keys = pd.read_csv(PANEL, encoding="utf-8-sig", usecols=["차종", "부품"]).drop_duplicates()
used = scored[(scored.연식 != "9999") & (scored.접수일 <= "20250699")].merge(keys, on=["차종", "부품"])
danger_c = used[used["위험 신고"] == 1]
save(team_c, "1차전처리_신고.csv")
save(danger_c, "위험신고.csv")

one = scored.drop_duplicates("ODINO")                                    # 신고 한 건에 한 줄
ok = one[one["LLM 채점됨"].eq(True)]
unsc = ok["판단 불가"].eq(True)
sev = ok.loc[~unsc, "심각도"].astype(int).value_counts()
print(f"\n[2] 신고 {len(one):,}건 중 LLM 채점 {len(ok):,}건 (판단 불가 {int(unsc.sum()):,}) · "
      + " · ".join(f"{k}점 {sev.get(k, 0):,}" for k in (3, 2, 1, 0))
      + f" → 2점 이상 {int(sev.get(2, 0) + sev.get(3, 0)):,}건")
print(f"    모델에 들어가는 위험 신고 {danger_c.ODINO.nunique():,}건 ({len(danger_c):,}행)")


# %% 3. 전처리 전후 비교표
KEEP = {
    "리콜": {"CAMPNO": "CAMPNO", "RCDATE": "리콜신고일", "ODATE": "차주통지일", "MAKETXT": "브랜드", "MODELTXT": "차종",
             "YEARTXT": "연식", "COMPNAME": "부품"},
    "신고": {"ODINO": "ODINO", "LDATE": "접수일", "MAKETXT": "브랜드", "MODELTXT": "차종", "YEARTXT": "연식", "COMPDESC": "부품"},
}
SRC = {"리콜": (RAW_RECALLS, TEAM_RECALLS), "신고": (RAW_COMPLAINTS, TEAM_COMPLAINTS)}
ID = {"리콜": ("CAMPNO", "CAMPNO", "캠페인"), "신고": ("ODINO", "ODINO", "신고")}
DATE = {"리콜": ("RCDATE", "리콜신고일"), "신고": ("LDATE", "접수일")}
PART = {"리콜": "COMPNAME", "신고": "COMPDESC"}


def span(s: pd.Series) -> str:
    s = s.astype(str).str[:8]
    return f"{s.min()[:4]}-{s.min()[4:6]}-{s.min()[6:]} ~ {s.max()[:4]}-{s.max()[4:6]}-{s.max()[6:]}"


def compare(kind: str) -> list[dict]:
    p0, p1 = SRC[kind]
    enc = {"encoding": "utf-8", "encoding_errors": "replace"} if kind == "리콜" else {"encoding": "utf-8-sig"}
    a = pd.read_csv(p0, low_memory=False, dtype=str, **enc)
    b = pd.read_csv(p1, encoding="utf-8-sig", dtype=str)
    i0, i1, unit = ID[kind]
    d0, d1 = DATE[kind]
    part = PART[kind]
    lost = a[~a[i0].isin(set(b[i1]))]
    keep = KEEP[kind]
    rows = [
        ("한 행의 단위", f"{unit} x 차종 x 연식 x 부품 세부명", f"{unit} x 차종 x 연식 x 부품 분류",
         "같은 분류로 묶이는 세부명 여러 줄을 한 줄로 합침"),
        ("행 수", f"{len(a):,}", f"{len(b):,}", f"{len(b) - len(a):+,}행 (세부명 합침" + (f", 빠진 {unit} 포함)" if not lost.empty else ")")),
        (f"{unit} 수", f"{a[i0].nunique():,}", f"{b[i1].nunique():,}",
         "그대로" if lost.empty else f"{lost[i0].nunique()}건 빠짐 (아래 '빠진 {unit}')"),
        ("열 수", a.shape[1], b.shape[1], f"{a.shape[1]}열 중 {len(keep)}열만 남김"),
        ("남긴 열", ", ".join(keep), ", ".join(keep.values()), "영문 열 이름을 한글로"),
        ("뺀 열 (예)", ", ".join([c for c in a.columns if c not in keep][:8]) + " 등", "-",
         "분석에 쓰지 않는 열 (설명 문장 · 제조사 정보 · 기타 코드)"),
        ("부품", f"세부명 {a[part].nunique()}개 (예: {a[part].dropna().iloc[0]})", f"분류 {b['부품'].nunique()}개 (예: {b['부품'].iloc[0]})",
         "첫 ':' 앞 대분류로 묶은 뒤 팀 분류표로 합침"),
        ("브랜드", ", ".join(f"{k} {v:,}" for k, v in a.MAKETXT.value_counts().items()),
         ", ".join(f"{k} {v:,}" for k, v in b["브랜드"].value_counts().items()), "행 수 기준 (현대 · 기아 · 제네시스)"),
        ("차종 수", a.MODELTXT.nunique(), b["차종"].nunique(), "그대로" if a.MODELTXT.nunique() == b["차종"].nunique() else "빠진 신고의 차종만큼 줄어듦"),
        ("연식", f"{a.YEARTXT.min()} ~ {a.YEARTXT.max()}", f"{b['연식'].min()} ~ {b['연식'].max()}",
         "9999 = 연식 모름 (원본 표기 그대로)" if (b["연식"] == "9999").any() else "그대로"),
        ("날짜 범위", f"{d0} {span(a[d0])}", f"{d1} {span(b[d1])}", "열 이름만 바뀜, 값은 YYYYMMDD 그대로"),
        ("중복 행", int(a.duplicated().sum()), int(b.duplicated().sum()), "-"),
    ]
    if kind == "리콜":
        rows.insert(6, ("결과 설명 (CONEQUENCE_DEFECT)", f"있음 (캠페인 {a.drop_duplicates('CAMPNO').CONEQUENCE_DEFECT.notna().sum()}건)", "없음",
                        "위험한 리콜 판단에는 원본의 결과 설명을 따로 붙여 쓴다 (위험리콜.csv)"))
    if not lost.empty:
        first = lost.drop_duplicates(i0)
        why = first[part].str.split(":").str[0].str.upper()
        seat = why.str.contains("CHILD SEAT|CHEST CLIP|CARRY HANDLE|INSERT|TETHER") & ~first.MODELTXT.str.startswith("EXPRESSWAY")
        other = first.MODELTXT.str.startswith("EXPRESSWAY")
        rest = int((~seat & ~other).sum())
        rows.append((f"빠진 {unit}", f"{len(first)}건", "-",
                     f"카시트 제품 신고 {int(seat.sum())}건 · 승용 차종 목록에 없는 EXPRESSWAY 995 · 996 (연식 9999) {int(other.sum())}건"
                     + (f" · 그 밖 {rest}건" if rest else "") + ": 차량 부품 분류와 연결할 수 없는 신고"))
    return [{"데이터": kind, "항목": k, "전처리 전": v0, "전처리 후": v1, "바뀐 점": note} for k, v0, v1, note in rows]


table = pd.DataFrame(compare("리콜") + compare("신고"))
files = pd.DataFrame([{"데이터": "리콜", "항목": "파일", "전처리 전": "원본_리콜.csv (NHTSA 원본)", "전처리 후": "1차전처리_리콜.csv", "바뀐 점": "-"},
                      {"데이터": "신고", "항목": "파일", "전처리 전": "NHTSA 원본 신고 (용량이 커서 저장소에는 없다)", "전처리 후": "1차전처리_신고.csv", "바뀐 점": "-"}])
table = pd.concat([files[files.데이터 == "리콜"], table[table.데이터 == "리콜"], files[files.데이터 == "신고"], table[table.데이터 == "신고"]],
                  ignore_index=True)
save(table, "전처리_전후비교.csv")
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 60)
print("\n[3] 전처리 전후 비교\n" + table[table.항목.isin(["행 수", "캠페인 수", "신고 수", "빠진 신고"])].to_string(index=False))
print(f"\n저장: {DATA_OUT}")
