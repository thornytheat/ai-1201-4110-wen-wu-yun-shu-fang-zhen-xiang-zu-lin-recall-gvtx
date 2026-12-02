from dataclasses import dataclass

from ..contracts import CrateLeaseMatch


@dataclass(frozen=True)
class CrateLeaseScreening:
    crate_eligible: tuple[CrateLeaseMatch, ...]
    crate_rejections: dict[str, int]


@dataclass(frozen=True)
class CrateLeaseClearance:
    code: str | None = None
    quantity: float | None = None
    details: tuple[str, ...] = ()

    @property
    def usable(self):
        return self.code is None
