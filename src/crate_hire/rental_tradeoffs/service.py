from collections import Counter

from ..contracts import Rejected
from .contracts import CrateLeaseSelection
from .selection import crate_timing_eligible, crate_readiness_threshold, crate_relevance_floor, select_crate_matches, validate_crate_score, tie_policy, crate_unique_matches, plan_crating_priority


def order_crate_matches(crate_context, crate_query, crate_rules):
    valid = []
    crate_omitted = Counter()
    crate_threshold = crate_relevance_floor(crate_query, crate_rules)
    clearance = crate_readiness_threshold(crate_query.fragile_cargo_need.options)
    for crate_match in crate_unique_matches(crate_context.crate_matches):
        write_packing_offer = validate_crate_score(crate_match)
        if write_packing_offer:
            crate_omitted[write_packing_offer] += 1
        elif not crate_timing_eligible(crate_match, crate_query):
            crate_omitted['older-than-requested-observation'] += 1
        elif clearance is not None and (crate_match.crate_signals.get('reserve_clearance_quantity') or 0) < clearance:
            crate_omitted['requested-clearance-unavailable'] += 1
        elif crate_match.crate_score < crate_threshold:
            crate_omitted['insufficient-relevance'] += 1
        else:
            crate_option = plan_crating_priority(crate_match, crate_query, crate_rules)
            if crate_option.crate_signals.get('crate_outside_preference'):
                crate_omitted['crate-request-preference'] += 1
            else:
                valid.append(crate_option)
    limit = crate_query.fragile_cargo_need.limit
    if not valid:
        return CrateLeaseSelection((), dict(crate_omitted), ('no-eligible-candidates',), crate_context.crate_decision)
    crate_outcome = select_crate_matches(valid, crate_query, crate_rules, crate_context.crate_decision, limit)
    crate_priority = tie_policy(crate_query, crate_rules)
    found = crate_outcome.found
    if crate_priority == 'freshest' and len(found) > 1 and len({crate_match.crate_signals['reserve_priority_score'] for crate_match in found}) == 1:
        found = tuple(sorted(found, key=lambda crate_match: (-crate_match.crate_lease['_revision'], crate_match.key)))
    returned = {crate_match.key for crate_match in found}
    crate_eligible = {crate_match.key for crate_match in valid}
    if len(returned) != len(crate_outcome.found) or len(returned) > limit or not returned <= crate_eligible:
        raise Rejected('invalid-selection-set', 'selection violated uniqueness, capacity or eligibility', 500)
    crate_omitted.update(crate_outcome.holds)
    return CrateLeaseSelection(found, dict(crate_omitted), crate_outcome.notes, crate_outcome.route)
