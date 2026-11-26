"""파일럿 표본의 사람 라벨 시트(xlsx)를 만든다. 레포 루트에서 실행.

- 입력: pilot_sample.csv(분할 · 이중 라벨 표시), complaints_prepared.parquet(마스킹 글 · 점수화 대상 여부),
  configs/labeling/guide_ko.yaml(안내 · 점수 기준 · 예시 · 용어집)
- 점수화 대상이 아닌 신고(score_eligible=False)는 뺀다. 새로 뽑아 채우지 않는다.
- 판정지에는 신고번호와 마스킹 글만 넣는다. 층(fire_flag 등) · 차종 · 연식 · 접수일 · 부품 분류는 점수를 짐작하게 하므로 넣지 않는다.
- 행 순서는 seed 로 섞는다.
- 라벨이 든 파일을 지우지 않도록, 출력 파일이 하나라도 있으면 아무것도 쓰지 않고 멈춘다.

출력 (data/interim/labeling): pilot_1_dev_A.xlsx, pilot_1_dev_B.xlsx(이중 라벨), pilot_2_val_A.xlsx, manifest.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.llm_scoring import FAILURE_MODES, load_prompt  # noqa: E402

THIN = Side(style="thin", color="BBBBBB")
BOX = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
HEAD_FILL = PatternFill("solid", fgColor="E8EEF7")
TEXT_WIDTH = 88

# (머리글, 너비, 드롭다운 값)
FIXED = [("순번", 6, None), ("신고번호", 11, None), ("원문 (영어, 익명 처리)", TEXT_WIDTH, None),
         ("점수 불가\n(0/1)", 9, "0,1"), ("심각도\n(0~3)", 8, "0,1,2,3"), ("맥락", 12, "in_motion,stationary,unknown"),
         ("재발\n(0/1)", 7, "0,1"), ("구체성\n(0~2)", 8, "0,1,2")]
TAIL = [("불분명\n(해당 시 1)", 10, "1"), ("메모", 30, None), ("입력 확인\n(자동)", 13, None)]


def row_height(text: str, width: int) -> float:
    """줄바꿈한 영어 글이 잘리지 않을 행 높이(pt). Calibri 11 의 글자 폭을 어림해 단어 단위로 줄을 센다.
    전부 대문자인 글은 소문자 글보다 폭을 더 차지해서 글자 수만으로는 모자란다."""
    def px(s: str) -> float:
        return sum(3.3 if ch in " .,:;'!|ilI()[]" else 10.0 if ch in "MWm@" else 8.0 if ch.isupper()
                   else 7.1 if ch.isdigit() else 6.3 for ch in s)

    limit, lines = width * 6.4, 0  # 여유를 둔 폭: Excel 자동 맞춤과 비교해 잘리는 행이 없게 정한 값
    for para in text.split("\n"):
        lines, used = lines + 1, 0.0
        for word in para.split(" "):
            w = px(word)
            if used and used + 3.3 + w > limit:
                lines, used = lines + 1, w
            else:
                used += (3.3 if used else 0.0) + w
    return min(409.0, max(60.0, 15.6 * (lines + 1) + 6))


def write_table(ws, header: list[str], rows: list[list], widths: list[int], bold_first: bool = True) -> None:
    ws.append(header)
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows():
        lines = 1
        for c, w in zip(row, widths):
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = BOX
            # 한글은 영문보다 넓어 한 줄에 들어가는 글자 수를 너비의 0.6배로 어림한다
            lines = max(lines, math.ceil(len(str(c.value or "")) / max(1.0, w * 0.6)))
        if bold_first:
            row[0].font = Font(bold=True)
        ws.row_dimensions[row[0].row].height = min(409, 16 * lines + 4)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = HEAD_FILL
    ws.freeze_panes = "A2"


def build(path: Path, title: str, items: pd.DataFrame, guide: dict, rubric_sha: str) -> None:
    wb = Workbook()
    intro = wb.active
    intro.title = "읽기 전에"
    sheet = wb.create_sheet("판정지")

    modes = {m[0]: m for m in guide["modes"]}
    assert list(modes) == FAILURE_MODES, "guide_ko.yaml 의 modes 가 스키마의 고장 유형과 다르다"
    mode_cols = [(f"{modes[m][1]}\n{m}", 12, "1") for m in FAILURE_MODES]  # 좁은 칸에서도 한국어 이름이 보이게 위에 둔다
    cols = FIXED + mode_cols + TAIL
    sheet.append([c[0] for c in cols])

    n = len(items)
    letter = {c[0]: get_column_letter(i) for i, c in enumerate(cols, 1)}
    c_uns = letter["점수 불가\n(0/1)"]
    c_first, c_ctx = letter["심각도\n(0~3)"], letter["구체성\n(0~2)"]
    m_first, m_last = letter[mode_cols[0][0]], letter[mode_cols[-1][0]]
    c_check = letter["입력 확인\n(자동)"]

    for k, (odino, text) in enumerate(zip(items.ODINO, items.text_masked), 1):
        r = k + 1
        sheet.cell(r, 1, k)
        sheet.cell(r, 2, odino)
        cell = sheet.cell(r, 3, text)
        cell.data_type = "s"  # '=' 로 시작하는 글이 수식이 되지 않게 한다
        sheet.cell(r, len(cols), (
            f'=IF({c_uns}{r}&""="","-",'
            f'IF({c_uns}{r}&""="1",IF(COUNTA({c_first}{r}:{m_last}{r})=0,"OK","확인: 칸 비우기"),'
            f'IF(OR(COUNTA({c_first}{r}:{c_ctx}{r})<4,COUNTIF({m_first}{r}:{m_last}{r},1)=0),"미완","OK")))'))
        sheet.row_dimensions[r].height = row_height(text, TEXT_WIDTH)

    for i, (_, width, choices) in enumerate(cols, 1):
        col = get_column_letter(i)
        sheet.column_dimensions[col].width = width
        if choices:
            dv = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=True, showErrorMessage=True,
                                errorTitle="입력 값", error=f"다음 중 하나만: {choices}")
            sheet.add_data_validation(dv)
            dv.add(f"{col}2:{col}{n + 1}")
    for row in sheet.iter_rows(min_row=1, max_row=n + 1, max_col=len(cols)):
        for c in row:
            center = c.column != 3 and c.column != len(cols) - 1
            c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if center else "left")
            c.border = BOX
    for c in sheet[1]:
        c.font = Font(bold=True)
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    sheet.row_dimensions[1].height = 66
    sheet.freeze_panes = "D2"
    check_range = f"{c_check}2:{c_check}{n + 1}"
    sheet.conditional_formatting.add(check_range, FormulaRule(formula=[f'{c_check}2="OK"'], fill=PatternFill("solid", bgColor="DFF0D8")))
    sheet.conditional_formatting.add(check_range, FormulaRule(
        formula=[f'OR({c_check}2="미완",LEFT({c_check}2,2)="확인")'], fill=PatternFill("solid", bgColor="FCE4D6")))

    intro_rows = [["파일", title], ["건수", f"{n}건"],
                  ["기준 버전", f"{guide['rubric_prompt']} (해시 {rubric_sha}) · 2026-11-26 동결"],
                  ["진행 (자동)", f'=COUNTIF(판정지!{check_range},"OK")&" / {n} 건 입력 완료"']] + guide["howto"]
    write_table(intro, ["항목", "내용"], intro_rows, [18, 110])

    ws = wb.create_sheet("점수 기준")
    write_table(ws, ["구분", "내용"], guide["criteria"], [20, 112])
    ws.append([])
    ws.append(["고장 유형", "글에 보고된 것을 모두 판정지에 1로 표시한다. 맞는 것이 없으면 other."])
    start = ws.max_row
    for m in FAILURE_MODES:
        ws.append([f"{m} ({modes[m][1]})", modes[m][2]])
    for row in ws.iter_rows(min_row=start, max_row=ws.max_row):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = BOX
        row[0].font = Font(bold=True)

    ws = wb.create_sheet("예시")
    write_table(ws, ["번호", "영어 예시 (합성 글)", "한국어 옮김", "정답", "라벨러 참고"],
                [[i, *e] for i, e in enumerate(guide["examples"], 1)], [6, 55, 45, 30, 30], bold_first=False)

    ws = wb.create_sheet("용어집")
    write_table(ws, ["묶음", "영어 표현", "뜻", "읽을 때 주의"], guide["glossary"], [18, 38, 46, 60], bold_first=False)

    wb.active = 0
    wb.save(path)


def verify(path: Path, items: pd.DataFrame) -> None:
    ws = load_workbook(path)["판정지"]
    assert ws.max_row == len(items) + 1, (path, ws.max_row)
    for row, (odino, text) in zip(ws.iter_rows(min_row=2), zip(items.ODINO, items.text_masked)):
        assert row[1].value == odino and row[2].value == text, (path, odino)
        assert all(c.value is None for c in row[3:-1]), (path, odino, "라벨 칸이 비어 있지 않다")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=Path, default=ROOT / "data/interim/pilot_sample.csv")
    ap.add_argument("--prepared", type=Path, default=ROOT / "data/interim/complaints_prepared.parquet")
    ap.add_argument("--guide", type=Path, default=ROOT / "configs/labeling/guide_ko.yaml")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "data/interim/labeling")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    guide = yaml.safe_load(args.guide.read_text(encoding="utf-8"))
    _, rubric_sha = load_prompt(ROOT / guide["rubric_prompt"])

    sample = pd.read_csv(args.sample, dtype={"ODINO": str}, encoding="utf-8-sig")
    prepared = pd.read_parquet(args.prepared, columns=["ODINO", "text_masked", "score_eligible", "exclusion_codes"])
    prepared["ODINO"] = prepared["ODINO"].astype(str)
    m = sample[["ODINO", "split", "double_label"]].merge(prepared, on="ODINO", how="left", validate="one_to_one")
    assert m.text_masked.notna().all(), "표본의 신고번호 일부가 입력 파일에 없다"
    eligible = m[m.score_eligible].sort_values("ODINO").reset_index(drop=True)
    excluded = m[~m.score_eligible].sort_values("ODINO")
    bad = eligible.text_masked.str.contains(ILLEGAL_CHARACTERS_RE)
    assert not bad.any(), f"엑셀에 넣을 수 없는 문자가 있는 글: {list(eligible.ODINO[bad])}"

    rng = np.random.default_rng(args.seed)
    dev = eligible[eligible.split == "dev"]
    dev = dev.iloc[rng.permutation(len(dev))]
    val = eligible[eligible.split == "val"]
    val = val.iloc[rng.permutation(len(val))]
    files = {
        "pilot_1_dev_A.xlsx": ("개발 시트 · 라벨러 A (먼저 매긴다)", dev),
        "pilot_1_dev_B.xlsx": ("개발 시트 · 라벨러 B (이중 라벨, A의 파일을 보지 않는다)", dev[dev.double_label]),
        "pilot_2_val_A.xlsx": ("검증 시트 · 라벨러 A (기준 동결 뒤에 연다)", val),
    }

    existing = [n for n in [*files, "manifest.json"] if (args.out_dir / n).exists()]
    if existing:
        sys.exit(f"이미 있는 파일이 있어 멈춘다(라벨 보호): {existing}\n다시 만들려면 --out-dir 로 새 폴더를 지정한다.")
    args.out_dir.mkdir(parents=True, exist_ok=True)

    for name, (title, items) in files.items():
        build(args.out_dir / name, title, items, guide, rubric_sha)
        verify(args.out_dir / name, items)
        print(f"{name}: {len(items)}건")

    manifest = {
        "created": date.today().isoformat(), "seed": args.seed,
        "rubric_prompt": guide["rubric_prompt"], "rubric_sha": rubric_sha,
        "guide_sha": hashlib.sha256(args.guide.read_bytes()).hexdigest()[:12],
        "files": {n: list(items.ODINO) for n, (_, items) in files.items()},
        "excluded_not_score_eligible": [
            {"ODINO": r.ODINO, "split": r.split, "double_label": bool(r.double_label), "codes": str(r.exclusion_codes)}
            for r in excluded.itertuples()],
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    by = excluded.split.value_counts().to_dict()
    print(f"제외(점수화 대상 아님): {len(excluded)}건 {by}")
    print(f"저장 폴더: {args.out_dir}")


if __name__ == "__main__":
    main()
