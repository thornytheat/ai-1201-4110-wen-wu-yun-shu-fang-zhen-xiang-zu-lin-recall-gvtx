from dataclasses import dataclass, field

from ..contracts import FragileCargoNeed, Rejected, finite, words

AREA = 'depot'


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class FragileCargoNeedQuery:
    fragile_cargo_need: FragileCargoNeed
    crate_terms: tuple[str, ...]
    crate_area: str
    crate_minimum: float
    required: frozenset[str]
    crate_changes: tuple[dict, ...] = ()
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_packing_offer: str | None = None
    crate_constraints: dict[str, float] = field(default_factory=dict)


@dataclass
class FragileCargoNeedDraft:
    text: str
    crate_area: str
    crate_minimum: float
    crate_terms: tuple[str, ...] = ()
    crate_changes: list[dict] = field(default_factory=list)
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_packing_offer: str | None = None


def start(fragile_cargo_need, rules):
    crate_chosen = fragile_cargo_need.options.get(AREA, rules.get('depot_default', ''))
    if not isinstance(crate_chosen, str) or len(crate_chosen.strip()) > 64:
        raise Rejected('invalid-area', f'{AREA} must be a short string')
    crate_minimum = finite(fragile_cargo_need.options.get('minimum', 0), 'minimum', maximum=100_000)
    required = words(fragile_cargo_need.options.get('fragile_cargo_need_requires', []), 'fragile_cargo_need_requires')
    return FragileCargoNeedDraft(fragile_cargo_need.text, crate_chosen.strip().casefold(), crate_minimum), frozenset(tag.casefold() for tag in required)


def review_areas(crate_rules):
    areas = crate_rules.get('depot_coverage', [])
    if not isinstance(areas, list) or len(areas) > 100:
        raise Rejected('invalid-areas', 'areas must be a bounded list')
    normal = [value.strip().casefold() for value in words(areas, 'depot_coverage')]
    if len(set(normal)) != len(normal) or any(len(value) > 64 for value in normal):
        raise Rejected('invalid-areas', 'area names must be distinct after normalization')
    if areas != normal:
        raise Rejected('invalid-areas', 'published areas must use their canonical lowercase names')
    default = crate_rules.get('depot_default', '')
    if normal and default not in normal:
        raise Rejected('invalid-default-area', 'default_area must belong to published coverage')
    return normal


def allow_required_terms(required, crate_rules):
    if 'fragile_cargo_need_allowed_facets' not in crate_rules:
        return
    allowed = {tag.casefold() for tag in words(crate_rules['fragile_cargo_need_allowed_facets'], 'fragile_cargo_need_allowed_facets')}
    if not required <= allowed:
        raise Rejected('invalid-required-tag', 'one or more constraints are outside this catalog')


FRAGILE_CARGO_NEED = {'shock_tolerance_g': (60.0, 'max'), 'inner_carton_cm': (300.0, 'min'), 'lining_grade_percent': (100.0, 'min'), 'warehouse_queue_minutes': (250.0, 'max')}


def read_fragile_cargo_need(options):
    crate_payload = options.get('fragile_cargo_need', {})
    if not isinstance(crate_payload, dict):
        raise Rejected('invalid-crate-requirements', 'supply requirements as named measurements')
    unknown = crate_payload.keys() - FRAGILE_CARGO_NEED.keys()
    if unknown:
        raise Rejected('unsupported-crate-measurement', 'unrecognized measures: ' + ', '.join(sorted(unknown)))
    return {name: finite(value, name, maximum=FRAGILE_CARGO_NEED[name][0])
            for name, value in crate_payload.items()}
