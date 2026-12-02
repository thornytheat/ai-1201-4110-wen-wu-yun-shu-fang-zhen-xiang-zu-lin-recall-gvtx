from ..contracts import Rejected
from .contracts import FragileCargoNeedQuery, allow_required_terms, read_fragile_cargo_need, review_areas, start
from .formulation import apply, dictionary


def review_reserve_dictionary(crate_rules):
    dictionary(crate_rules)
    review_areas(crate_rules)
    allow_required_terms(frozenset(), crate_rules)


def parse_crate_query(fragile_cargo_need, crate_rules):
    crate_draft, required = start(fragile_cargo_need, crate_rules)
    apply(crate_draft, fragile_cargo_need, crate_rules)
    allowed = review_areas(crate_rules)
    allow_required_terms(required, crate_rules)
    if crate_draft.crate_area and allowed and crate_draft.crate_area not in allowed:
        raise Rejected('unknown-area', f'{crate_draft.crate_area} is outside published coverage')
    if not crate_draft.crate_terms and not crate_draft.write_packing_offer:
        raise Rejected('empty-terms', 'query contains no searchable terms')
    unique_terms = tuple(dict.fromkeys(crate_draft.crate_terms))
    if len(unique_terms) > 48:
        raise Rejected('too-many-terms', 'at most 48 distinct search terms are allowed')
    return FragileCargoNeedQuery(fragile_cargo_need, unique_terms, crate_draft.crate_area, crate_draft.crate_minimum, required,
                       tuple(crate_draft.crate_changes), crate_draft.endpoints, crate_draft.followup, crate_draft.write_packing_offer, read_fragile_cargo_need(fragile_cargo_need.options))
