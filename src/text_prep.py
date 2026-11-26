"""신고 글(CDESCR) 정제 · 마스킹 · 제외 사유 코드 부여.

기준 문서: docs/filter-criteria.md (제외 사유 코드), docs/llm-codebook.md 4절 (입력 마스킹).
LLM 점수화 전에 반드시 이 모듈을 거친다. 마스킹은 규칙 기반이라 완벽하지 않으며,
잔여 누수는 scripts/prepare_scoring_input.py의 QA 표로 집계한다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# ---------------------------------------------------------------- 글자 복구
_MOJIBAKE_HINT = re.compile(r"[âÃÂ][\x80-\xbf]")
_C1 = re.compile(r"[\x80-\x9f]")
_C1_MAP = {
    "\x91": "'", "\x92": "'", "\x93": '"', "\x94": '"', "\x96": "-", "\x97": "-",
    "\x85": "...", "\xa0": " ", "’": "'", "‘": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "…": "...",
}
_OPERATOR_TAG = re.compile(r"\*[A-Z]{2,4}\b")  # NHTSA 상담원 이니셜 (예: *TR, *SMD)


def fix_mojibake(text: str) -> tuple[str, bool]:
    """UTF-8 바이트가 latin-1/cp1252로 잘못 풀린 글자를 복구한다. (복구한 글, 복구 여부)"""
    fixed = False
    if _MOJIBAKE_HINT.search(text):
        for enc in ("cp1252", "latin-1"):
            try:
                text = text.encode(enc).decode("utf-8")
                fixed = True
                break
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
    for k, v in _C1_MAP.items():
        text = text.replace(k, v)
    text = _C1.sub("", text)
    return text, fixed


def clean_text(text: str) -> tuple[str, dict]:
    """복구 + 상담원 이니셜 제거 + 공백 정리. 두 번째 반환값은 플래그."""
    raw = text or ""
    flags = {}
    text, flags["mojibake_fixed"] = fix_mojibake(raw)
    flags["has_operator_tag"] = bool(_OPERATOR_TAG.search(text))
    text = _OPERATOR_TAG.sub(" ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return text, flags


# ---------------------------------------------------------------- 마스킹
_MONTHS = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
RE_DATE_SLASH = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")
RE_DATE_MONTH_DAY = re.compile(rf"\b{_MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+(?:19|20)\d{{2}})?\b", re.I)
RE_DATE_MONTH_YEAR = re.compile(rf"\b{_MONTHS}\.?,?\s+(?:of\s+)?(?:19|20)\d{{2}}\b", re.I)
RE_YEAR = re.compile(r"(?<![\d,.$#-])(?:19[89]\d|20[0-2]\d)(?![\d,]|\s?(?:miles|mi\b|mph|k\b|dollars))", re.I)
RE_VIN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")
RE_PHONE = re.compile(r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b")
RE_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
RE_URL = re.compile(r"https?://\S+|www\.\S+", re.I)
RE_MAKE = re.compile(
    r"(?:hyundai(?:\s+motors?(?:\s+america)?)?|(?<![a-z])kia(?:\s+(?:motors?|america))?|\bgenesis(?:\s+motors?)?)(?:'?s\b)?",
    re.I,
)  # Hyundais · MyHyundai · Hyundai's 같은 복수형 · 합성어도 가린다
RE_CAMPAIGN_NHTSA = re.compile(r"\b\d{2}[VEPCvepc]-?\d{3}(?:\d{3})?\b")
RE_CAMPAIGN_MFR = re.compile(r"\b(?:SC|SA|SB)\s?-?\d{2,4}\b")
RE_CAMPAIGN_WORD = re.compile(r"\b(campaign|recall)(\s+(?:number|no\.?|#))?\s*:?\s*#?\s*(?=[A-Z0-9-]*\d)[A-Z0-9-]{3,}\b", re.I)
RE_REDACTED = re.compile(
    r"\(?\s*information redacted pursuant to the freedom of information act(?:\s*\(foia\))?[,.]?\s*(?:5\s*u\.?s\.?c\.?\s*552\s*\(?b\)?\s*\(?\d\)?)?\s*\)?"
    r"|\[\s*(?:xxx+|redacted)\s*\]"
    r"|5\s*u\.?s\.?c\.?\s*552\s*\(?b\)?\s*\(?\d\)?",
    re.I,
)
RE_ADDRESS_PAREN = re.compile(r"\([^()]*\b\d{2,5}\s+[A-Za-z0-9 .]+(?:rd|road|st|street|ave|avenue|blvd|hwy|highway|dr|drive|ln|lane|pkwy|way|ct)\b[^()]*\)", re.I)
RE_DEALER = re.compile(r"(?:\b[A-Z][\w'&.-]*\s+){1,4}(?=\[MAKE\])")
_DEALER_STOP = {"the", "my", "a", "an", "our", "your", "this", "that", "new", "used", "of", "to", "at", "from", "and", "i", "we", "me",
                "bought", "buy", "buying", "owner", "owners", "recall", "called", "call", "contact", "contacted", "by", "with", "for", "on", "in"}

# 일반 단어와 겹치는 차명은 [MAKE]/[YEAR] 바로 뒤에 올 때만 가린다.
_AMBIGUOUS_MODELS = {"SOUL", "FORTE", "ACCENT", "RIO", "VENUE", "STINGER", "CARNIVAL", "SPECTRA", "RONDO"}
_POWERTRAIN_TAIL = re.compile(r"\s+(?:HYBRID|PLUG-IN HYBRID|PHEV|ELECTRIC|ELECTRIFIED|EV)$")


@dataclass
class Masker:
    """차종 목록을 받아 정규식을 한 번만 컴파일한다."""

    model_names: list[str]

    def __post_init__(self) -> None:
        base = set()
        for m in self.model_names:
            m = (m or "").strip().upper()
            if not m:
                continue
            stripped = _POWERTRAIN_TAIL.sub("", m).strip()
            base.add(stripped or m)  # "SONATA HYBRID" -> "SONATA" (hybrid 단어는 남긴다)
        unamb = sorted((b for b in base if b not in _AMBIGUOUS_MODELS and len(b) >= 2), key=len, reverse=True)
        amb = sorted((b for b in base if b in _AMBIGUOUS_MODELS), key=len, reverse=True)

        def to_pat(names: list[str]) -> str:
            return "|".join(r"\s+".join(map(re.escape, n.split())) for n in names)

        self.re_unamb = re.compile(rf"(?<![\w-])(?:{to_pat(unamb)})(?![\w-])", re.I) if unamb else None
        self.re_amb = re.compile(rf"(?<=\[MAKE\] )(?:{to_pat(amb)})(?![\w-])|(?<=\[YEAR\] )(?:{to_pat(amb)})(?![\w-])", re.I) if amb else None

    def mask(self, text: str, *, mask_campaign: bool = True) -> str:
        t = text
        t = RE_REDACTED.sub(" [REDACTED] ", t)
        t = RE_URL.sub("[URL]", t)
        t = RE_EMAIL.sub("[EMAIL]", t)
        t = RE_ADDRESS_PAREN.sub("[ADDRESS]", t)
        t = RE_PHONE.sub("[PHONE]", t)
        t = RE_VIN.sub("[VIN]", t)
        if mask_campaign:
            t = RE_CAMPAIGN_NHTSA.sub("[CAMPAIGN]", t)
            t = RE_CAMPAIGN_MFR.sub("[CAMPAIGN]", t)
            t = RE_CAMPAIGN_WORD.sub(lambda m: f"{m.group(1)} [CAMPAIGN]", t)
        t = RE_DATE_SLASH.sub("[DATE]", t)
        t = RE_DATE_MONTH_DAY.sub("[DATE]", t)
        t = RE_DATE_MONTH_YEAR.sub("[DATE]", t)
        t = RE_YEAR.sub("[YEAR]", t)
        t = RE_MAKE.sub("[MAKE]", t)
        t = self._mask_dealers(t)
        if self.re_unamb:
            t = self.re_unamb.sub("[MODEL]", t)
        if self.re_amb:
            t = self.re_amb.sub("[MODEL]", t)
        t = re.sub(r"(\[(?:MAKE|MODEL|YEAR)\])(?:\s+\[(?:MAKE|MODEL|YEAR)\])+", lambda m: " ".join(sorted(set(re.findall(r"\[\w+\]", m.group(0))))), t)
        t = re.sub(r"\s{2,}", " ", t).strip()
        return t

    @staticmethod
    def _mask_dealers(t: str) -> str:
        if t.isupper():  # 전부 대문자인 글은 일반 단어와 구분이 안 되어 딜러명 마스킹을 건너뛴다
            return t

        def repl(m: re.Match) -> str:
            words = m.group(0).split()
            keep = []
            while words and words[0].lower().strip(".,;:'\"") in _DEALER_STOP:
                keep.append(words.pop(0))
            if not words:
                return m.group(0)
            return (" ".join(keep) + " " if keep else "") + "[DEALER] "

        return RE_DEALER.sub(repl, t)


# ---------------------------------------------------------------- 제외 사유
_BOILERPLATE = re.compile(r"^(?:see\s+)?(?:the\s+)?attach\w*(?:\s+\w+){0,4}$|^(?:unknown|n/?a|none|nothing|no comment|same as above)\.?$", re.I)


def exclusion_reasons(clean: str, *, prod_type: str | None, min_chars: int = 20) -> list[str]:
    """점수화 제외 사유 코드 목록 (docs/filter-criteria.md). 빈 리스트면 점수화 대상."""
    reasons: list[str] = []
    if prod_type is not None and str(prod_type).strip().upper() not in ("V", ""):
        reasons.append("U1_NOT_VEHICLE_PRODUCT")
    stripped = re.sub(r"\[(?:REDACTED|XXX)\]", " ", clean, flags=re.I)
    letters = re.sub(r"[^A-Za-z0-9]+", " ", stripped).strip()
    if len(clean) < min_chars:
        reasons.append("Q1_EMPTY_OR_SHORT")
    elif _BOILERPLATE.match(clean.strip().rstrip(".")) or _BOILERPLATE.match(letters):
        reasons.append("Q1_BOILERPLATE")
    elif len(letters) < 10:
        reasons.append("Q2_REDACTED_ONLY")
    return reasons


# ---------------------------------------------------------------- 보조 플래그
RE_MENTIONS_RECALL = re.compile(r"recall", re.I)
RE_OPERATOR_SUMMARY = re.compile(r"^\s*(?:the|this)\s+(?:contact|consumer|owner)\b", re.I)


def text_flags(clean: str) -> dict:
    return {
        "mentions_recall": bool(RE_MENTIONS_RECALL.search(clean)),
        "style_operator_summary": bool(RE_OPERATOR_SUMMARY.match(clean)),
        "is_all_caps": clean.isupper(),
        "maybe_truncated": len(clean) >= 1990,
        "n_chars": len(clean),
    }


# 마스킹 후 잔여 누수 점검용 (QA)
def residual_leak_flags(masked: str, masker: "Masker | None" = None) -> dict:
    return {
        "leak_make": bool(re.search(r"hyundai|(?<![a-z])kia(?![a-z])|\bgenesis\b", masked, re.I)),
        "leak_model": bool(masker and masker.re_unamb and masker.re_unamb.search(masked)),
        "leak_year": bool(RE_YEAR.search(masked)),
        "leak_campaign": bool(RE_CAMPAIGN_NHTSA.search(masked)),
        "leak_vin": bool(RE_VIN.search(masked)),
    }
