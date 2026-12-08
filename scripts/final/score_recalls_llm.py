"""리콜 공지의 결과 설명(CONEQUENCE_DEFECT)을 LLM으로 0 ~ 3점 채점한다.

신고 채점(팀 llm-and-baseline 브랜치의 scripts/score_complaints.py, 프롬프트 v0.7)과 같은 방식으로 돌린다.
    - 제공자 · 모델 · 호출 설정이 같다: Gemini 2.5 Flash-Lite, temperature 0, seed 42, 생각(thinking) 끔, JSON 스키마로 응답 강제
    - 원본 응답 · 토큰 사용량 · 실제 응답 모델 버전을 한 줄(JSONL)씩 바로 저장하고, 중단하면 같은 명령으로 이어 한다
    - 심각도 기준은 v0.7을 리콜 결과 문장에 옮긴 configs/prompts/recall_consequence_scoring_v1.md
      (신고는 '실제로 일어난 일'만 채점하지만, 리콜 결과 설명은 '일어날 수 있는 일'이므로 적힌 결과 중 가장 심한 것으로 매긴다)

대상은 팀 리콜 파일(recalls_model_year_part.csv)에 있는 캠페인 326건이다. 리콜 공지는 NHTSA 공개 자료라 개인정보가 없다.
다 끝나면 단어 규칙(early_warning.py의 위험한 리콜)과 Claude 점수(data/processed/recall_consequence_claude_v1.csv, 있으면)와 비교한다.

준비
    pip install google-genai python-dotenv
    API 키: 환경변수 GEMINI_API_KEY 또는 저장소 루트 .env 에 GEMINI_API_KEY=... (키는 코드 · 로그 · 채팅에 남기지 않는다)

실행
    python -X utf8 scripts/final/score_recalls_llm.py --estimate          # 비용 어림 (호출 없음)
    python -X utf8 scripts/final/score_recalls_llm.py --dry-run           # 첫 요청 모양만 출력 (호출 없음 · 키 불필요)
    python -X utf8 scripts/final/score_recalls_llm.py --limit 5           # 시험으로 5건
    python -X utf8 scripts/final/score_recalls_llm.py                     # 전체 326건 (중단 후 같은 명령으로 이어 하기)
    python -X utf8 scripts/final/score_recalls_llm.py --summarize-only    # 호출 없이 저장된 응답으로 표만 다시 만들기

결과
    data/interim/llm/recall_consequence_<모델>_v1.jsonl   원본 응답 (git 밖)
    reports/final/recall_llm/리콜_LLM점수.csv            캠페인마다 점수 · 범주 · 근거 + 단어 규칙 · Claude 점수
    reports/final/recall_llm/비교_요약.csv               점수 분포, 단어 규칙 · Claude 점수와의 일치
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "recalls" / "us_recalls_hk_2015_2025.csv"
TEAM = ROOT / "data" / "raw" / "llm_v0.7_frozen_20261126" / "2_team_source" / "recalls_model_year_part.csv"
CLAUDE = ROOT / "data" / "processed" / "recall_consequence_claude_v1.csv"
PROMPT = ROOT / "configs" / "prompts" / "recall_consequence_scoring_v1.md"
OUT = ROOT / "reports" / "final" / "recall_llm"

# 팀 신고 채점(v0.7 동결 기록 configs/freeze/scoring_v0.7.yaml)과 같은 호출 설정
MODEL, TEMPERATURE, SEED, THINKING_BUDGET, MAX_TOKENS = "gemini-2.5-flash-lite", 0.0, 42, 0, 300
PRICE = {"gemini-2.5-flash-lite": (0.10, 0.40)}      # 100만 토큰당 USD (입력, 출력), 팀 gemini_backend.py와 같은 표

CATEGORY = {"fire": "화재", "stall_power_loss": "시동 꺼짐 · 동력 상실", "braking": "제동 상실 · 저하",
            "steering_control": "조향 상실", "unintended_motion": "의도치 않은 움직임", "airbag": "에어백",
            "projectile_injury": "파편 · 직접 부상", "other": "기타"}
SCHEMA = {
    "type": "object",
    "properties": {
        "unscorable": {"type": "boolean"},
        "potential_severity": {"type": "integer", "minimum": 0, "maximum": 3},   # Gemini가 보증하는 키워드만 (정수 enum 대신 범위)
        "category": {"type": "string", "enum": list(CATEGORY)},
        "evidence": {"type": "object", "properties": {"severity_quote": {"type": "string"}},
                     "required": ["severity_quote"], "additionalProperties": False},
    },
    "required": ["unscorable", "potential_severity", "category", "evidence"],
    "additionalProperties": False,
}

# 단어 규칙: early_warning.py · recall_steps.py의 위험한 리콜과 같다
DANGER = {
    "화재": r"\bfire",
    "시동 꺼짐 · 동력 상실": r"stall|loss of (motive |drive )?power(?! steer)|lose (motive |drive )?power(?! steer)|loss of propulsion|"
                       r"(engine|vehicle) (may |can )?(shut|turn)s? off|unable to (move|accelerate)",
    "제동 상실 · 저하": r"(reduced|loss of|lose|decreased|diminished) (the )?brak|brak\w* (performance|capability|ability|fail)|"
                   r"stopping distance|unable to stop|unintended brak",
    "조향 상실": r"loss of steering|lose steering|steering (control|lock)|loss of (vehicle )?control",
    "의도치 않은 움직임": r"roll ?away|vehicle (may )?roll|unintend\w* (movement|accelerat|motion)|unexpected(ly)? (movement|move|accelerat)",
    "에어백": r"air ?bag",
}


class Fatal(Exception):
    """잘못된 키 · 권한 · 모델 없음 · 일일 한도 소진처럼 계속해도 소용없는 오류"""


# ---------- 입력 ----------
def load_recalls() -> pd.DataFrame:
    """팀 리콜 파일에 있는 캠페인마다 한 줄: 캠페인 번호, 리콜신고일, 결과 설명, 운행 중지 · 실외 주차 권고"""
    raw = pd.read_csv(RAW, encoding="utf-8", encoding_errors="replace", low_memory=False).drop_duplicates("CAMPNO")
    used = set(pd.read_csv(TEAM, encoding="utf-8-sig", usecols=["CAMPNO"]).CAMPNO)
    df = raw[raw.CAMPNO.isin(used)][["CAMPNO", "RCDATE", "CONEQUENCE_DEFECT", "DO_NOT_DRIVE", "PARK_OUTSIDE"]]
    df = df.rename(columns={"RCDATE": "리콜신고일", "CONEQUENCE_DEFECT": "결과 설명"})
    df["결과 설명"] = df["결과 설명"].fillna("").astype(str).str.strip()
    return df.sort_values(["리콜신고일", "CAMPNO"]).reset_index(drop=True)


def load_prompt() -> tuple[str, str]:
    text = PROMPT.read_text(encoding="utf-8")
    return text, hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()[:12]


def user_message(text: str) -> str:
    return f"<recall_consequence>\n{text}\n</recall_consequence>"


# ---------- 호출 ----------
def request_config(system: str) -> dict:
    return {"system_instruction": system, "response_mime_type": "application/json", "response_json_schema": SCHEMA,
            "temperature": TEMPERATURE, "seed": SEED, "max_output_tokens": MAX_TOKENS,
            "thinking_config": {"thinking_budget": THINKING_BUDGET}}


def make_caller(model: str, system: str):
    """(text) -> dict(raw, usage, status, model_version) 를 돌려주는 함수. google-genai는 여기서만 쓴다"""
    from dotenv import load_dotenv
    from google import genai
    from google.genai import errors, types

    load_dotenv(ROOT / ".env")
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise Fatal("GEMINI_API_KEY가 없습니다. 저장소 루트 .env 에 넣거나 환경변수로 설정하세요 (키는 채팅에 붙여넣지 마세요).")
    client = genai.Client(api_key=key)
    safety = [types.SafetySetting(category=c, threshold="BLOCK_NONE") for c in (   # 화재 · 사고 문장이 안전 필터에 걸리지 않게 (팀 설정과 같다)
        "HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT")]
    cfg = types.GenerateContentConfig(**{**request_config(system), "thinking_config": types.ThinkingConfig(thinking_budget=THINKING_BUDGET)},
                                      safety_settings=safety)

    def call(text: str) -> dict:
        resp = None
        for attempt in range(7):
            try:
                resp = client.models.generate_content(model=model, contents=user_message(text), config=cfg)
                break
            except errors.ClientError as e:
                code, msg = getattr(e, "code", None), str(e)
                if code in (401, 403, 404) or (code == 400 and ("API key" in msg or "API_KEY_INVALID" in msg)):
                    raise Fatal(f"{code}: {msg[:300]}") from e
                if code == 429 and ("PerDay" in msg or "per day" in msg.lower()):
                    raise Fatal("일일 한도 소진") from e
                if code != 429:
                    return {"raw": None, "usage": {}, "status": f"bad_request:{msg[:200]}", "model_version": None}
            except errors.ServerError:
                pass
            except Exception as e:   # 네트워크 등
                if attempt == 6:
                    return {"raw": None, "usage": {}, "status": f"{type(e).__name__}", "model_version": None}
            time.sleep(min(60, 2 ** attempt + random.random()))                      # 429 · 5xx: 기다렸다 다시
        if resp is None:
            return {"raw": None, "usage": {}, "status": "retry_exhausted", "model_version": None}
        um = resp.usage_metadata
        usage = {"input": (um.prompt_token_count or 0) if um else 0, "output": (um.candidates_token_count or 0) if um else 0}
        fr = resp.candidates[0].finish_reason if resp.candidates else None
        try:
            raw = resp.text
        except Exception:
            raw = None
        status = "ok" if raw else "empty"
        if getattr(fr, "name", None) == "MAX_TOKENS":
            status = "max_tokens"
        return {"raw": raw, "usage": usage, "status": status, "model_version": getattr(resp, "model_version", None)}

    return call


def validate(obj: dict) -> str | None:
    """스키마 밖 값이면 사유, 정상이면 None (구조화 출력이 보장하지만 한 번 더 확인)"""
    try:
        if not isinstance(obj["unscorable"], bool):
            return "unscorable"
        if obj["potential_severity"] not in (0, 1, 2, 3):
            return "severity"
        if obj["category"] not in CATEGORY:
            return "category"
        if not isinstance(obj["evidence"]["severity_quote"], str):
            return "quote"
    except (KeyError, TypeError):
        return "missing_field"
    return None


def done_ids(path: Path) -> set[str]:
    """이미 성공한 캠페인 (이어 하기용). 실패한 줄은 다음 실행에서 다시 시도한다"""
    ids = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("parsed") is not None:
                ids.add(r["CAMPNO"])
    return ids


def score_one(call, campno: str, text: str, model: str, sha: str) -> dict:
    rec = {"CAMPNO": campno, "provider": "gemini", "model": model, "prompt_sha": sha, "parsed": None, "error": None}
    for _ in range(2):                                                          # 형식이 틀리면 한 번 더
        res = call(text)
        rec.update(raw=res["raw"], usage=res["usage"], model_version=res["model_version"])
        if res["status"] != "ok":
            rec["error"] = res["status"]
            continue
        try:
            obj = json.loads(res["raw"])
        except json.JSONDecodeError:
            rec["error"] = "json_decode"
            continue
        bad = validate(obj)
        if bad:
            rec["error"] = f"invalid:{bad}"
            continue
        rec["parsed"], rec["error"] = obj, None
        break
    rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return rec


def run(todo: pd.DataFrame, call, model: str, sha: str, out: Path, workers: int) -> dict:
    out.parent.mkdir(parents=True, exist_ok=True)
    stats = {"n": 0, "ok": 0, "input": 0, "output": 0}
    with out.open("a", encoding="utf-8") as f, ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(score_one, call, c, t, model, sha) for c, t in zip(todo.CAMPNO, todo["결과 설명"])]
        for fu in as_completed(futs):
            rec = fu.result()                                                    # Fatal이면 여기서 멈춘다
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            stats["n"] += 1
            stats["ok"] += rec["parsed"] is not None
            for k in ("input", "output"):
                stats[k] += (rec.get("usage") or {}).get(k, 0)
            if stats["n"] % 50 == 0:
                print(f"  {stats['n']}건 · 성공 {stats['ok']}", flush=True)
    return stats


# ---------- 결과 표 ----------
def latest(path: Path) -> pd.DataFrame:
    """캠페인마다 마지막 성공 응답"""
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r.get("parsed") is not None:
            p = r["parsed"]
            rows[r["CAMPNO"]] = {"CAMPNO": r["CAMPNO"], "LLM 판단 불가": p["unscorable"], "LLM 점수": p["potential_severity"],
                                 "LLM 범주": CATEGORY[p["category"]], "LLM 근거": p["evidence"]["severity_quote"],
                                 "응답 모델": r.get("model_version")}
    return pd.DataFrame(rows.values())


def kappa(a: pd.Series, b: pd.Series) -> float:
    po = (a == b).mean()
    pe = sum(a.eq(v).mean() * b.eq(v).mean() for v in set(a) | set(b))
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def summarize(rc: pd.DataFrame, jsonl: Path) -> None:
    text = rc["결과 설명"].str.lower()
    rc["단어 규칙 이유"] = [", ".join([k for k, p in DANGER.items() if re.search(p, t)]
                                + (["운행 중지 · 실외 주차 권고"] if a else []))
                          for t, a in zip(text, rc.DO_NOT_DRIVE.eq("Yes") | rc.PARK_OUTSIDE.eq("Yes"))]
    rc["단어 규칙 위험"] = rc["단어 규칙 이유"].ne("")
    tab = rc.drop(columns=["DO_NOT_DRIVE", "PARK_OUTSIDE"]).merge(latest(jsonl), on="CAMPNO", how="left")
    if CLAUDE.exists():
        tab = tab.merge(pd.read_csv(CLAUDE, encoding="utf-8-sig").rename(columns={"claude_점수": "Claude 점수", "claude_범주": "Claude 범주"}),
                        on="CAMPNO", how="left")
    tab["LLM 3점"] = tab["LLM 점수"].eq(3)

    ok = tab[tab["LLM 점수"].notna()]
    rows = [("채점", "대상 캠페인", len(tab)), ("채점", "채점 성공", len(ok)), ("채점", "판단 불가", int(ok["LLM 판단 불가"].sum()))]
    rows += [("LLM 점수 분포", f"{s}점", int(ok["LLM 점수"].eq(s).sum())) for s in (3, 2, 1, 0)]
    rows += [("LLM 3점 범주", c, int(n)) for c, n in ok[ok["LLM 3점"]]["LLM 범주"].value_counts().items()]
    w = ok["단어 규칙 위험"]
    rows += [("단어 규칙과 비교", "단어 규칙 위험", int(w.sum())),
             ("단어 규칙과 비교", "둘 다 위험 (LLM 3점 · 단어 규칙 위험)", int((w & ok["LLM 3점"]).sum())),
             ("단어 규칙과 비교", "LLM만 3점", int((~w & ok["LLM 3점"]).sum())),
             ("단어 규칙과 비교", "단어 규칙만 위험", int((w & ~ok["LLM 3점"]).sum())),
             ("단어 규칙과 비교", "위험 여부 일치율", round(float((w == ok["LLM 3점"]).mean()), 3))]
    if "Claude 점수" in ok:
        c = ok.dropna(subset=["Claude 점수"])
        rows += [("Claude 점수와 비교", "비교한 캠페인", len(c)),
                 ("Claude 점수와 비교", "점수 정확 일치율", round(float((c["LLM 점수"] == c["Claude 점수"]).mean()), 3)),
                 ("Claude 점수와 비교", "점수 kappa", round(kappa(c["LLM 점수"].astype(int), c["Claude 점수"].astype(int)), 3)),
                 ("Claude 점수와 비교", "3점 여부 일치율", round(float((c["LLM 3점"] == c["Claude 점수"].eq(3)).mean()), 3)),
                 ("Claude 점수와 비교", "3점 여부 kappa", round(kappa(c["LLM 3점"], c["Claude 점수"].eq(3)), 3))]
    summary = pd.DataFrame(rows, columns=["구분", "항목", "값"], dtype=object)   # 건수는 정수, 비율은 소수 그대로

    OUT.mkdir(parents=True, exist_ok=True)
    tab.to_csv(OUT / "리콜_LLM점수.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(OUT / "비교_요약.csv", index=False, encoding="utf-8-sig")
    print(summary.to_string(index=False))
    print(f"저장: {OUT}")


# ---------- 실행 ----------
def main() -> None:
    ap = argparse.ArgumentParser(description="리콜 결과 설명 LLM 채점 (Gemini, 팀 신고 채점 v0.7과 같은 설정)")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--out", type=Path, help="원본 응답 JSONL (기본: data/interim/llm/recall_consequence_<모델>_v1.jsonl)")
    ap.add_argument("--limit", type=int, help="앞에서부터 이만큼만 (시험용)")
    ap.add_argument("--workers", type=int, default=8, help="동시에 보낼 요청 수")
    ap.add_argument("--estimate", action="store_true", help="비용 어림만 (호출 없음)")
    ap.add_argument("--dry-run", action="store_true", help="첫 요청 모양만 출력 (호출 없음 · 키 불필요)")
    ap.add_argument("--summarize-only", action="store_true", help="호출 없이 저장된 응답으로 결과 표만 만든다")
    args = ap.parse_args()
    out = args.out or ROOT / "data" / "interim" / "llm" / f"recall_consequence_{args.model}_v1.jsonl"

    rc = load_recalls()
    system, sha = load_prompt()
    items = rc[rc["결과 설명"] != ""]
    if args.limit:
        items = items.head(args.limit)

    if args.estimate:
        pin, pout = PRICE.get(args.model, (0, 0))
        tin = len(items) * (len(system) + 60) / 3.8 + items["결과 설명"].str.len().sum() / 3.8   # 영어 1토큰 ≈ 3.8글자
        tout = len(items) * 80
        print(f"{args.model} · {len(items)}건 · 입력 ≈{tin:,.0f} · 출력 ≈{tout:,.0f} 토큰 → 약 ${(tin * pin + tout * pout) / 1e6:.3f}")
        return
    if args.dry_run:
        req = {"model": args.model, "contents": user_message(items["결과 설명"].iloc[0]), "config": request_config(system[:200] + " ...[생략]")}
        print(f"프롬프트 {PROMPT.name} (해시 {sha}) · 대상 {len(items)}건 (결과 설명이 빈 캠페인 {len(rc) - len(rc[rc['결과 설명'] != ''])}건 제외)")
        print(json.dumps(req, ensure_ascii=False, indent=2))
        return
    if not args.summarize_only:
        done = done_ids(out)
        todo = items[~items.CAMPNO.isin(done)]
        print(f"{args.model} · 프롬프트 {sha} · 대상 {len(items)} · 이미 완료 {len(done & set(items.CAMPNO))} · 남음 {len(todo)}")
        if len(todo):
            try:
                stats = run(todo, make_caller(args.model, system), args.model, sha, out, args.workers)
            except Fatal as e:
                sys.exit(f"!! 중단: {e}")
            pin, pout = PRICE.get(args.model, (0, 0))
            print(f"완료 {stats['n']}건 · 성공 {stats['ok']} · 실패 {stats['n'] - stats['ok']} · "
                  f"토큰 입력 {stats['input']:,} 출력 {stats['output']:,} · 비용 ≈${(stats['input'] * pin + stats['output'] * pout) / 1e6:.3f}")
    if not out.exists():
        sys.exit(f"응답 파일이 없습니다: {out}")
    summarize(rc, out)


if __name__ == "__main__":
    main()
