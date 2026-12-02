from dataclasses import dataclass, field

from ..contracts import CrateLeaseMatch


@dataclass(frozen=True)
class CrateLeaseSelection:
    found: tuple[CrateLeaseMatch, ...]
    holds: dict[str, int] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    route: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CrateLeaseMerit:
    relevance: float
    situation: float
    available: float

    @classmethod
    def of(cls, crate_match):
        return cls(crate_match.crate_score, crate_match.crate_signals['reserve_observed_value'], crate_match.crate_signals.get('reserve_clearance_quantity') or 0.0)
