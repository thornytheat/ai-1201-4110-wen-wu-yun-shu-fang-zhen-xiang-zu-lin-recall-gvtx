from .contracts import CrateLeaseRecall, CrateLeaseIndex, checked_crate_matches, index_crate_lease as index_crate_lease, permitted_sources
from .matching import crate_field_presence, cap, find_crate_leases, crate_lease_sources


def retrieve_crate_leases(crate_criteria, crate_edition, visible_crate_leases):
    crate_scope = permitted_sources(visible_crate_leases, crate_criteria, crate_edition.crate_rules)
    crate_options = crate_lease_sources(crate_scope, crate_criteria.fragile_cargo_need, crate_edition.crate_rules)
    crate_index = CrateLeaseIndex.crate_scope(crate_field_presence(crate_options, crate_criteria.fragile_cargo_need), crate_edition.postings)
    if crate_criteria.write_packing_offer:
        return CrateLeaseRecall((), len(crate_index.crate_lease_records), crate_index.bad)
    crate_options = find_crate_leases(crate_criteria, crate_index, crate_edition.crate_rules)
    crate_verified = tuple(checked_crate_matches(crate_options))
    return CrateLeaseRecall(crate_verified[:cap(crate_edition.crate_rules)], len(crate_index.crate_lease_records), crate_index.bad)
