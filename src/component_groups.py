"""부품 이름 → 부품군(팀 "대분류") 매핑. 표는 configs/component_groups.yaml 에 있다.

    from src.component_groups import ComponentGroups
    cg = ComponentGroups.load()
    cg.groups_of("ENGINE:GASOLINE|AIR BAGS:FRONTAL")   # -> ["ENGINE", "AIR BAGS"]  (중복 없이, 순서 유지)
    cg.group_of("UNKNOWN OR OTHER")                     # -> None (제외 대상)

"미분류"(표에 없는 이름)는 None 이 아니라 `unknown` 에 따로 모은다. 제외와 섞이면 조용히 사라지기 때문이다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "configs" / "component_groups.yaml"


def l1_name(raw: object) -> str:
    """첫 ':' 앞까지, 대문자, 앞뒤 공백 제거. 빈 값이면 빈 문자열."""
    if not isinstance(raw, str):
        return ""
    return raw.split(":")[0].strip().upper()


@dataclass
class ComponentGroups:
    to_group: dict[str, str]          # L1 이름 -> 부품군
    excluded: frozenset[str]          # 부품군을 주지 않는 L1 이름
    unknown: dict[str, int] = field(default_factory=dict)   # 표에 없던 L1 이름 -> 본 횟수

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "ComponentGroups":
        cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        to_group: dict[str, str] = {}
        for group, names in cfg["groups"].items():
            for n in names:
                to_group[n.upper()] = group
        for n in cfg["as_is"]:
            to_group[n.upper()] = n.upper()
        excluded = frozenset(n.upper() for n in cfg["exclude"])
        overlap = excluded & set(to_group)
        if overlap:
            raise ValueError(f"묶는 목록과 제외 목록에 같은 이름이 있다: {sorted(overlap)}")
        return cls(to_group=to_group, excluded=excluded)

    @property
    def group_names(self) -> list[str]:
        return sorted(set(self.to_group.values()))

    def group_of(self, raw: object) -> str | None:
        """부품 이름 하나의 부품군. 제외 대상이거나 표에 없으면 None (표에 없으면 unknown 에 센다)."""
        name = l1_name(raw)
        if name in self.to_group:
            return self.to_group[name]
        if name and name not in self.excluded:
            self.unknown[name] = self.unknown.get(name, 0) + 1
        return None

    def groups_of(self, comp_list: object, sep: str = "|") -> list[str]:
        """신고 한 건의 부품 목록(sep 로 이어붙인 문자열) → 부품군 목록. 중복을 한 번만 세고 순서를 유지한다."""
        if not isinstance(comp_list, str):
            return []
        out: dict[str, None] = {}
        for part in comp_list.split(sep):
            g = self.group_of(part)
            if g is not None:
                out[g] = None
        return list(out)
