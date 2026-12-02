from dataclasses import dataclass, field

from ..contracts import CrateLeaseMatch


@dataclass(frozen=True)
class CrateLeaseContext:
    crate_matches: tuple[CrateLeaseMatch, ...]
    held: dict[str, int]
    crate_decision: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CrateLeaseReading:
    value: float
    observed_at: int
    crate_version: int
    marker: str


@dataclass(frozen=True)
class CrateLeaseHold:
    code: str
