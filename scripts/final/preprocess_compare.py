"""전처리 전(NHTSA 원본)과 전처리 후(팀 1차 전처리)를 리콜 · 신고 각각 나란히 비교한 표 한 장

    리콜  전: data/raw/recalls/us_recalls_hk_2015_2025.csv          (원본_리콜.csv와 같다)
          후: 2_team_source/recalls_model_year_part.csv            (1차전처리_리콜.csv와 같다)
    신고  전: data/raw/complaints/us_complaints_hk_2015_2025.csv    (용량이 커서 저장소에는 없다)
          후: 2_team_source/complaints_model_year_part.csv         (1차전처리_신고.csv와 같다)

실행    python -X utf8 scripts/final/preprocess_compare.py
결과    reports/전처리 데이터/전처리_전후비교.csv   (데이터 · 항목 · 전처리 전 · 전처리 후 · 바뀐 점)
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
TEAM = ROOT / "data" / "raw" / "llm_v0.7_frozen_20261126" / "2_team_source"
SRC = {
    "리콜": (ROOT / "data" / "raw" / "recalls" / "us_recalls_hk_2015_2025.csv", TEAM / "recalls_model_year_part.csv"),
    "신고": (ROOT / "data" / "raw" / "complaints" / "us_complaints_hk_2015_2025.csv", TEAM / "complaints_model_year_part.csv"),
}
OUT = ROOT / "reports" / "전처리 데이터" / "전처리_전후비교.csv"

# 원본 열 → 전처리 후 열 (팀 전처리가 남긴 열)
KEEP = {
    "리콜": {"CAMPNO": "CAMPNO", "RCDATE": "리콜신고일", "ODATE": "차주통지일", "MAKETXT": "브랜드", "MODELTXT": "차종",
             "YEARTXT": "연식", "COMPNAME": "부품"},
    "신고": {"ODINO": "ODINO", "LDATE": "접수일", "MAKETXT": "브랜드", "MODELTXT": "차종", "YEARTXT": "연식", "COMPDESC": "부품"},
}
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
OUT.parent.mkdir(parents=True, exist_ok=True)
table.to_csv(OUT, index=False, encoding="utf-8-sig")
pd.set_option("display.width", 250)
pd.set_option("display.max_colwidth", 70)
print(table.to_string(index=False))
print("저장:", OUT)
