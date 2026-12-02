from collections import Counter

from ..contracts import Rejected
from .contracts import CrateLeaseContext, CrateLeaseHold
from .observations import crate_observation_window, reserve_feature, verify_crate_provenance, bind_reserve_observation 





def context_for_crate_leases(crate_matches, crate_criteria, crate_edition, traffic):
    crate_routing = {}
    screened = []
    holds = Counter()
    for crate_match in crate_matches:
        try:
            if not crate_observation_window(crate_match, crate_edition, crate_criteria.fragile_cargo_need):
                holds['business-reading-too-old'] += 1
                continue
            proved, crate_reason = verify_crate_provenance(crate_match, crate_edition, crate_criteria)
            value = CrateLeaseHold(crate_reason) if crate_reason else reserve_feature(crate_match, crate_criteria, crate_edition, crate_routing)
            if not isinstance(value, CrateLeaseHold):
                value = bind_reserve_observation(value, crate_criteria, crate_edition)
            if proved is not None and not isinstance(value, CrateLeaseHold):
                value = value.enrich(provenance=proved)
        except Rejected as write_packing_offer:
            value = CrateLeaseHold('malformed-' + write_packing_offer.code.removeprefix('invalid-'))
        if isinstance(value, CrateLeaseHold):
            holds[value.code] += 1
        else:
            screened.append(value)
    return CrateLeaseContext(tuple(screened), dict(holds), crate_routing)
