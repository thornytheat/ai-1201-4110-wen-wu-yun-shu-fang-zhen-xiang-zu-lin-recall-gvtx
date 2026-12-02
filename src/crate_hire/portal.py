from dataclasses import replace
from pathlib import Path

from .contracts import FragileCargoNeed, decode
from .crate_turnovers.service import CrateLeaseRegister
from .cargo_dimensions.service import parse_crate_query, review_reserve_dictionary
from .lease_channels.service import index_crate_lease, retrieve_crate_leases
from .padding_clearance.service import screen_crate_leases, visible_crate_leases 
from .rental_intervals.service import context_for_crate_leases 
from .rental_tradeoffs.service import order_crate_matches
from .packing_offer.service import write_packing_offer

TITLE = '文物运输防震箱租赁召回'
PACKAGE = 'crate_hire'
CRATE_LOOKUP = '/api/crates/availability'
CRATE_EXPOSURE_ENABLED = False


class CrateLeaseDesk:
    def __init__(self, path):
        self.crate_registry = CrateLeaseRegister(path, index_crate_lease, retire_crate_lease_withdrawals=False, validate=check_crate_publication)

    def health(self):
        crate_edition_id = self.crate_registry.current_crate()
        return {'service': PACKAGE, 'status': 'ready' if crate_edition_id else 'waiting-for-catalog', 'release': crate_edition_id}

    def seed(self, path):
        bundle = decode(Path(path).read_text(encoding='utf-8'))
        return self.crate_registry.publish(bundle['initial'])

    def search(self, crate_request_body, actor):
        fragile_cargo_need = FragileCargoNeed.from_body(crate_request_body, actor)

        def evaluate_crate(crate_edition, traffic, prior_crate_receipt):
            crate_query = parse_crate_query(fragile_cargo_need, crate_edition.crate_rules)

            crate_visible, crate_exclusions = visible_crate_leases(crate_edition, crate_query)
            pool = retrieve_crate_leases(crate_query, crate_edition, crate_visible)
            crate_eligible_pool = screen_crate_leases(pool.crate_matches, crate_query, crate_edition.crate_rules)
            if crate_exclusions:
                crate_eligible_pool = replace(crate_eligible_pool, crate_rejections=crate_eligible_pool.crate_rejections | crate_exclusions)
            contextual = context_for_crate_leases(crate_eligible_pool.crate_eligible, crate_query, crate_edition, traffic)
            selected = order_crate_matches(contextual, crate_query, crate_edition.crate_rules)
            return write_packing_offer(crate_edition, crate_query, pool, crate_eligible_pool, contextual, selected)

        return self.crate_registry.decide(fragile_cargo_need, crate_request_body, evaluate_crate)


def check_crate_publication(crate_rules):
    review_reserve_dictionary(crate_rules)
