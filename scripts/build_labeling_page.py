"""개발 라벨을 폰에서 한 건씩 매기는 페이지를 만든다. 레포 루트에서 실행.
    --labeler A  48건, 계정 주인이 쓰는 페이지 (기본)
    --labeler B  그중 29건, 두 번째 라벨러에게 공유하는 페이지. 서버 저장이 안 되면 '결과 복사'로 받는다.

- 글과 순서는 라벨 시트와 같다(data/interim/labeling/manifest.json). 검증 글은 넣지 않는다.
- 어느 페이지에도 다른 사람의 라벨이나 LLM 점수는 넣지 않는다.
- 매기는 칸은 점수 불가와 심각도 둘이다(configs/freeze/pilot48_v0.7.yaml). 라벨 시트의 다른 칸은 이 화면에 없다.
- 안내 · 점수 기준 · 예시 · 용어집은 라벨 시트와 같은 configs/labeling/guide_ko.yaml 에서 읽고,
  두 칸과 무관한 기준 행과 예시 정답은 여기서 뺀다.
- 용어는 글 안에 밑줄을 긋지 않고(특정 단어가 점수를 이끌지 않게) 눌러서 펼치는 목록으로만 보여 준다.
- 번역은 파파고를 새 창으로 여는 방식이다. 채점 모델과 같은 계열(Gemini)의 번역을 피한다.
- 출력에는 신고 글이 들어 있으므로 git 에서 제외되는 data/interim 아래에 둔다.

출력: data/interim/labeling/pilot_label_page.html, pilot_label_page_B.html
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data/interim/labeling"

# 용어집의 영어 표현 -> 글에서 찾는 정규식
PATTERNS = {
    "the contact / TL*": r"\bthe contact\b|\bTL\*",
    "failure / the failure recurred": r"\bfailures?\b|\brecurr?ed\b",
    "failure mileage": r"failure mileage",
    "had not experienced a failure": r"(had|has) not (yet )?experienced",
    "diagnosed / unable to duplicate": r"\bdiagnos|(unable to|could ?not|couldn.t) (duplicate|replicate|reproduce)",
    "independent mechanic": r"independent mechanic",
    "towed": r"\btow(ed|ing)?\b",
    "parts not available / on back order": r"back ?order|not yet available|parts? (were|was|are|is) (not|un) ?available",
    "VIN was not included": r"not included in",
    "stall / stalled": r"\bstall",
    "shut off / shut down / cut out / cut off / died": r"\bshut(s|ting)?( itself)? (off|down)\b|\b(cut|cuts|cutting) (off|out)\b|\bdie[sd]\b",
    "loss of (motive) power / lost power": r"(loss of|lost|lose|losing|loses|no)( all| engine| motive)? power\b|motive power",
    "reduced (engine) power / limp mode": r"reduced (engine |motor )?power|\blimp",
    "hesitate / sluggish": r"hesitat|sluggish",
    "jerk / shudder / lurch": r"\bjerk|shudder|lurch",
    "surge": r"\bsurg(e|ed|es|ing)\b",
    "decelerate (independently)": r"decelerat",
    "coast": r"\bcoast",
    "pull over / pulled to the shoulder": r"pull(ed|ing|s)? ((the )?(car|vehicle) )?over\b|\bshoulder\b|side of the road",
    "misfire / rough idle": r"misfir|rough(ly)? idl|idl\w* rough",
    "cranks but won't start / jump start": r"\bcrank(s|ed|ing)?\b(?![ -]?(shaft|case))|jump(ed)?[- ]?start|\bjumped\b",
    "depress (the pedal)": r"\bdepress(ed|ing|es)?\b",
    "pedal went to the floor": r"to the floor",
    "soft / spongy pedal, extended stopping distance": r"spongy|soft (brake )?pedal|(stopping|braking) distance",
    "veer / swerve / pull to one side": r"\bveer|swerv|pull(s|ed|ing)? (hard )?(to|towards?) (the )?(left|right|side|passenger|driver)",
    "locked up / seized": r"\block(ed|s|ing)? up\b|\bseiz",
    "engage / disengage": r"\b(dis)?engag",
    "hard shift / downshift / slipping": r"hard shift|shift(s|ed|ing)? hard|down[- ]?shift|\bslip",
    "roll away / roll back": r"\broll(ed|ing|s)? (away|back)\b|rollaway|rollback",
    "odor / smell / fumes": r"\bodor|\bsmell|\bfume",
    "leak / puddle": r"\bleak|puddle",
    "oil consumption / burning oil": r"oil consumption|consum\w+ oil|burn\w+ oil|oil burn",
    "knock / tick / clunk / rattle / grinding": r"\bknock|\btick(s|ed|ing)?\b|\bclunk|\brattl|\bgrind",
    "overheat / melted / flames / caught fire": r"overheat|\bmelt|\bflames?\b|(caught|catch\w*)( on)? fire",
    "illuminated / warning indicator / MIL": r"illuminat|warning indicator|(?-i:\bMIL\b)",
    "deploy / failed to deploy": r"\bdeploy",
    "latch / buckle / retract": r"\blatch|\bbuckle|retract",
    "without warning / intermittently": r"without (any )?warning|intermittent",
    "inoperable / malfunction": r"inoperab|malfunction",
    "tie rod / control arm / ball joint / subframe": r"tie[- ]rod|control arm|ball joint|sub-?frame",
    "destroyed / totaled": r"\bdestroyed\b|\btotall?ed\b",
}

PHONE_HOWTO = [
    ["이 화면의 목적", "LLM 점수가 맞는지 확인할 사람 라벨을 만든다. 점수를 매길 수 있는 글인지와 심각도, 두 가지만 매긴다. 이 글들은 어떤 모델로도 점수화한 적이 없다(2026-11-25 확인). 다 매길 때까지 점수화하지 않는다."],
    ["기준", "영어 원문(익명 처리)이 판정 대상이다. LLM도 같은 글을 본다. 이 탭의 점수 기준을 따른다. 번역은 읽기를 돕는 용도다. 점수를 가르는 곳(주행 중이었는지, 꺼졌는지 느려졌는지, 실제로 일어났는지 걱정인지)은 원문과 용어 뜻으로 다시 확인한다."],
    ["번역", "'파파고로 번역'이나 '원문 복사'를 누르면 '번역기 사용함'이 켜진다. 번역해 읽지 않았으면 다시 눌러 끄고, 다른 방법으로 번역해 읽었으면 직접 켠다. 구글 번역은 쓰지 않는다. 구글은 2025년 12월에 번역에 Gemini를 넣기 시작했다고 발표했고, Gemini는 채점 모델과 같은 계열이다. 브라우저의 페이지 번역은 어떤 모델을 쓰는지 확인하지 못해 함께 뺀다."],
    ["하지 말 것", "LLM(Claude, ChatGPT, Gemini 등)에게 이 글의 점수 · 해석 · 요약 · 번역을 묻지 않는다. 라벨이 LLM과 독립이어야 검증이 된다. 신고번호로 NHTSA 사이트에서 차종을 찾아보지 않는다."],
    ["모르는 말", "글 아래의 용어 뜻, 용어 탭, 일반 사전을 쓴다. 번역과 용어 뜻이 다르면 원문 문장을 다시 보고 용어 설명의 주의를 확인한다."],
    ["2점 ⑦을 적용할 때", "점수 기준의 '2점 ⑦'(정비사가 위험하다고 한 구조 결함)로 2점을 줬으면 메모에 '⑦'이라고 적는다. 이 규칙은 LLM 프롬프트에 없어서 따로 계산한다."],
    ["글이 불분명할 때", "확실하게 읽히는 부분만으로 매기고 '글이 불분명함'을 누른 뒤 메모에 어느 문장인지 적는다. 평가는 이 글들을 넣은 값과 뺀 값을 둘 다 보고한다."],
    ["저장", "누를 때마다 자동으로 저장한다. 연결이 끊기면 폰에 두었다가 이어지면 보낸다. 닫기 전에 위쪽 표시가 '저장됨'인지 확인한다."],
    ["다 매긴 뒤", "Claude에게 알려 준다. LLM 점수를 본 뒤에는 라벨을 고치지 않는다."],
]


# 두 번째 라벨러용 안내. 앞 사람의 답, LLM 점수, 평가 결과는 싣지 않는다.
# 이 29건은 이미 채점했으므로 '점수화한 적이 없다'는 문장은 쓰지 않는다.
_A = dict((k, v) for k, v in PHONE_HOWTO)
PHONE_HOWTO_B = [
    ["이 화면의 목적", "LLM 점수를 확인할 때 쓸 사람 라벨을 두 번째 사람이 따로 만든다. 29건이고, 점수를 매길 수 있는 글인지와 심각도 두 가지만 매긴다."],
    ["혼자 매기기", "다 매길 때까지 다른 사람의 답, LLM 점수, 평가 결과를 보거나 묻지 않는다. 헷갈리는 글도 의논하지 않고, '글이 불분명함'을 누르거나 메모에 적는다."],
    ["점수 불가 판단", "'이 차에 실제로 일어났다고 적힌 증상이 하나라도 있나?'를 먼저 확인한다. 있으면 리콜 · 딜러 · 비용 얘기가 섞여 있어도 점수를 매긴다. 증상이 전혀 없거나 알아볼 수 없을 때만 점수 불가다."],
    ["기준", _A["기준"]],
    ["번역", _A["번역"] + " 번역 없이 읽을 수 있으면 쓰지 않아도 된다."],
    ["하지 말 것", _A["하지 말 것"]],
    ["모르는 말", _A["모르는 말"]],
    ["2점 ⑦을 적용할 때", _A["2점 ⑦을 적용할 때"]],
    ["글이 불분명할 때", _A["글이 불분명할 때"]],
    ["저장", "누를 때마다 자동으로 저장한다. 계정 권한에 따라 서버 저장이 안 될 수 있고, 그때는 이 폰의 이 브라우저에만 남는다. 같은 폰의 같은 브라우저에서 이어서 매기고, 시크릿 창은 쓰지 않는다."],
    ["다 매긴 뒤", "위쪽 표시가 '저장됨'이면 이 페이지를 보내 준 사람에게 알려 주기만 하면 된다. 아니면 목록 탭의 '결과 복사'를 눌러 개인 메시지로 보낸다. 보낸 뒤에는 답을 고치지 않는다."],
]

SETS = {
    "A": {"sheet": "pilot_1_dev_A.xlsx", "set": "pilot-dev-A", "out": "pilot_label_page.html", "title": "파일럿 라벨링",
          "shared": False, "tell": "Claude에게 알려 주세요.", "howto": PHONE_HOWTO},
    "B": {"sheet": "pilot_1_dev_B.xlsx", "set": "pilot-dev-B", "out": "pilot_label_page_B.html", "title": "라벨링 29건",
          "shared": True, "tell": "이 페이지를 보내 준 사람에게 알려 주세요.", "howto": PHONE_HOWTO_B},
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labeler", choices=list(SETS), default="A")
    cfg = SETS[ap.parse_args().labeler]
    guide = yaml.safe_load((ROOT / "configs/labeling/guide_ko.yaml").read_text(encoding="utf-8"))
    manifest = json.loads((OUT_DIR / "manifest.json").read_text(encoding="utf-8"))
    ids = manifest["files"][cfg["sheet"]]
    assert not set(ids) & set(manifest["files"]["pilot_2_val_A.xlsx"]), "검증 글이 섞였다"
    assert set(ids) <= set(manifest["files"]["pilot_1_dev_A.xlsx"]), "이중 라벨 글은 개발 48건 안에 있어야 한다"

    glossary = guide["glossary"]
    assert [g[1] for g in glossary] == list(PATTERNS), "용어집과 PATTERNS 의 표현 · 순서가 다르다"
    compiled = [re.compile(PATTERNS[g[1]], re.IGNORECASE) for g in glossary]

    prepared = pd.read_parquet(ROOT / "data/interim/complaints_prepared.parquet", columns=["ODINO", "text_masked"])
    prepared["ODINO"] = prepared["ODINO"].astype(str)
    text = prepared.set_index("ODINO").loc[ids, "text_masked"]

    items = [{"seq": k, "id": i, "text": text[i], "terms": [j for j, rx in enumerate(compiled) if rx.search(text[i])]}
             for k, i in enumerate(ids, 1)]
    # 두 칸(점수 불가 · 심각도)과 무관한 기준 행은 빼고, 예시 정답은 첫 항목(심각도 또는 점수 불가)만 남긴다.
    # 예시의 참고 문장은 맥락 칸 얘기뿐이라 함께 뺀다.
    unused = ("재발", "구체성", "맥락", "점수 불가일 때")
    criteria = [c for c in guide["criteria"] if not c[0].startswith(unused)]
    assert len(guide["criteria"]) - len(criteria) == 6, "뺄 기준 행의 수가 달라졌다. guide_ko.yaml 을 확인한다"
    examples = [[e[0], e[1], e[2].split(" · ")[0]] for e in guide["examples"]]
    assert all(e[2].startswith(("심각도 ", "점수 불가")) for e in examples)
    data = {"set": cfg["set"], "shared": cfg["shared"], "tell": cfg["tell"], "rubric_sha": manifest["rubric_sha"],
            "items": items, "glossary": glossary, "criteria": criteria, "examples": examples, "howto": cfg["howto"]}
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")

    template = (ROOT / "scripts/labeling_page.template.html").read_text(encoding="utf-8")
    assert template.count("__DATA__") == 1 and template.count("<title>파일럿 라벨링</title>") == 1
    template = template.replace("<title>파일럿 라벨링</title>", f"<title>{cfg['title']}</title>")
    out = OUT_DIR / cfg["out"]
    out.write_text(template.replace("__DATA__", payload), encoding="utf-8")
    n_terms = [len(i["terms"]) for i in items]
    print(f"{out} | 글 {len(items)}건 | {out.stat().st_size / 1024:.0f} KB | 글당 용어 중앙값 {sorted(n_terms)[len(n_terms) // 2]}")


if __name__ == "__main__":
    main()
