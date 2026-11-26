"""신고 CSV → LLM 점수화 입력 테이블 (정제 · 마스킹 · 제외 사유 · 잔존 건수표).

사용:
    python -X utf8 scripts/prepare_scoring_input.py --complaints <us_complaints_hk_2015_2025.csv>

출력 (data/interim, git 제외):
    complaints_prepared.parquet   신고 번호(ODINO)당 1행, 점수화 대상 여부(score_eligible) 포함
    attrition_table.csv           단계별 제외 · 잔존 건수 (docs/filter-criteria.md 3절)
    masking_qa.csv                마스킹 후 잔여 누수 건수
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.component_groups import ComponentGroups  # noqa: E402
from src.text_prep import Masker, clean_text, exclusion_reasons, residual_leak_flags, text_flags  # noqa: E402

KEEP = ["ODINO", "MAKETXT", "MODELTXT", "YEARTXT", "LDATE", "FAILDATE", "COMPDESC", "CRASH", "FIRE", "INJURED", "DEATHS",
        "MILES", "VEH_SPEED", "CMPL_TYPE", "PROD_TYPE", "MEDICAL_ATTN", "VEHICLES_TOWED_YN", "POLICE_RPT_YN"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--complaints", required=True, type=Path)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data" / "interim")
    ap.add_argument("--min-chars", type=int, default=20)
    ap.add_argument("--keep-campaign", action="store_true", help="캠페인 번호를 가리지 않는다 (기본: 가린다)")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    raw = pd.read_csv(args.complaints, dtype=str, low_memory=False, encoding_errors="replace")
    n_rows = len(raw)
    raw["CDESCR"] = raw["CDESCR"].fillna("")
    comp = raw.groupby("ODINO")["COMPDESC"].apply(lambda s: "|".join(dict.fromkeys(x for x in s if isinstance(x, str))))
    u = raw.sort_values(["ODINO", "CMPLID"]).drop_duplicates("ODINO").copy()
    u["comp_list"] = u["ODINO"].map(comp)
    n_unique = len(u)

    masker = Masker(sorted(u["MODELTXT"].dropna().unique()))
    cleaned, flags = zip(*(clean_text(t) for t in u["CDESCR"]))
    u["text_clean"] = list(cleaned)
    u = pd.concat([u.reset_index(drop=True), pd.DataFrame(list(flags))], axis=1)
    u["text_masked"] = [masker.mask(t, mask_campaign=not args.keep_campaign) for t in u["text_clean"]]
    u = pd.concat([u, pd.DataFrame([text_flags(t) for t in u["text_clean"]])], axis=1)
    reasons = [exclusion_reasons(c, prod_type=p, min_chars=args.min_chars) for c, p in zip(u["text_clean"], u["PROD_TYPE"])]
    # 부품군 (팀 "대분류", configs/component_groups.yaml). 신고 한 건이 여러 부품군에 걸릴 수 있다.
    # 모든 부품이 제외 목록이면 어떤 리콜과도 이을 수 없어 점수를 줘도 쓸 곳이 없으므로 점수화에서 뺀다 (U3).
    cg = ComponentGroups.load()
    u["part_groups"] = ["|".join(cg.groups_of(c)) for c in u["comp_list"]]
    reasons = [r + (["U3_COMPONENT_UNMAPPED"] if not g else []) for r, g in zip(reasons, u["part_groups"])]
    if cg.unknown:
        print(f"[경고] 매핑표에 없는 부품 이름 {len(cg.unknown)}종: {cg.unknown}", file=sys.stderr)
    u["exclusion_codes"] = ["|".join(r) for r in reasons]
    u["score_eligible"] = [len(r) == 0 for r in reasons]

    # 잔존 건수표 (우선순위 순서로 한 번만 센다)
    order = ["U1_NOT_VEHICLE_PRODUCT", "Q1_EMPTY_OR_SHORT", "Q1_BOILERPLATE", "Q2_REDACTED_ONLY", "U3_COMPONENT_UNMAPPED"]
    remaining = n_unique
    rows = [{"단계": "0. 원본 행 (신고 x 부품)", "사유 코드": "-", "제외 건수": 0, "잔존 건수": n_rows},
            {"단계": "0. 고유 신고 (ODINO)", "사유 코드": "-", "제외 건수": n_rows - n_unique, "잔존 건수": n_unique}]
    first = u["exclusion_codes"].str.split("|").str[0]
    for code in order:
        k = int((first == code).sum())
        remaining -= k
        rows.append({"단계": "점수화 제외", "사유 코드": code, "제외 건수": k, "잔존 건수": remaining})
    pd.DataFrame(rows).to_csv(args.out_dir / "attrition_table.csv", index=False, encoding="utf-8-sig")

    # 마스킹 QA (점수화 대상만)
    el = u[u["score_eligible"]]
    leaks = pd.DataFrame([residual_leak_flags(t, masker) for t in el["text_masked"]])
    qa = pd.DataFrame({"항목": list(leaks.columns) + ["mojibake_fixed", "has_operator_tag", "mentions_recall", "style_operator_summary", "is_all_caps", "maybe_truncated"],
                       "건수": [int(leaks[c].sum()) for c in leaks.columns] + [int(el[c].sum()) for c in ["mojibake_fixed", "has_operator_tag", "mentions_recall", "style_operator_summary", "is_all_caps", "maybe_truncated"]]})
    qa["대상 중 비율"] = (qa["건수"] / len(el)).round(4)
    qa.to_csv(args.out_dir / "masking_qa.csv", index=False, encoding="utf-8-sig")

    u["n_masked_tokens"] = u["text_masked"].str.count(r"\[[A-Z]+\]")
    out_cols = KEEP + ["comp_list", "part_groups", "text_clean", "text_masked", "mojibake_fixed", "has_operator_tag", "mentions_recall",
                       "style_operator_summary", "is_all_caps", "maybe_truncated", "n_chars", "n_masked_tokens", "exclusion_codes", "score_eligible"]
    u[out_cols].to_parquet(args.out_dir / "complaints_prepared.parquet", index=False)

    print(pd.DataFrame(rows).to_string(index=False))
    print(f"\n점수화 대상: {len(el):,}건 / 전체 {n_unique:,}건")
    print(qa.to_string(index=False))


if __name__ == "__main__":
    main()
