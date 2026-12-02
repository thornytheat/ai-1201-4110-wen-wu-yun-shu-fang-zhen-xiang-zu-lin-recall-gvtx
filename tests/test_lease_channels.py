from tests.fixtures_local import CatalogCase
from dataclasses import replace
from crate_hire.contracts import CrateLeaseMatch, Rejected
from crate_hire.lease_channels.service import index_crate_lease, retrieve_crate_leases
from crate_hire.padding_clearance.service import visible_crate_leases
from crate_hire.lease_channels.matching import reciprocal


class TestRetrieval(CatalogCase):

    def gathered(self, **crate_changes):
        plan = self.parse_crate_query(**crate_changes)
        return retrieve_crate_leases(plan, self.crate_edition, visible_crate_leases(self.crate_edition, plan)[0]).crate_matches

    def test_query_returns_candidates_with_recall_channels(self):
        crate_matches = self.gathered()
        self.assertTrue(crate_matches)
        self.assertTrue(all(crate_option.crate_channels for crate_option in crate_matches))

    def test_permuting_visible_records_keeps_same_order(self):
        # TRAP-53: Result order must be invariant to source batch order.
        plan = self.parse_crate_query()
        crate_visible = visible_crate_leases(self.crate_edition, plan)[0]
        normal = retrieve_crate_leases(plan, self.crate_edition, crate_visible)
        permuted = retrieve_crate_leases(plan, self.crate_edition, crate_visible[::-1])
        self.assertEqual([(crate_match.key, crate_match.crate_score) for crate_match in normal.crate_matches], [(crate_match.key, crate_match.crate_score) for crate_match in permuted.crate_matches])

    def test_index_drops_invalid_index_fields_but_keeps_other_terms(self):
        source = self.first | {'crate_lease_terms': ['Abert', None, 13], 'text': 'Abert'}
        self.assertEqual(index_crate_lease(source)['abert'], 2)

    def test_out_of_catalog_supply_source_is_rejected(self):
        with self.assertRaises(Rejected) as fault:
            self.gathered(options={'freight_band_filter': ['not-on-register']})
        self.assertEqual(fault.exception.code, 'unregistered-crate-origin')

    def test_invalid_recall_capacity_cannot_silently_hide_candidates(self):
        instructions = self.parse_crate_query()
        invalid = replace(self.crate_edition, crate_rules=self.crate_edition.crate_rules | {'recall_limit': 0})
        with self.assertRaises(Rejected):
            retrieve_crate_leases(instructions, invalid, visible_crate_leases(self.crate_edition, instructions)[0])

    def test_query_with_no_hits_has_no_arbitrary_fallback_candidate(self):
        self.assertFalse(self.gathered(crate_query_value='cobaltbramble'))

    def test_rank_fusion_invariant_to_monotone_channel_rescale(self):
        left = CrateLeaseMatch(self.crate_record(0), 90)
        right = CrateLeaseMatch(self.crate_record(1), 2)
        forward = reciprocal({'keyword': [left, right]}, 12)
        magnified = reciprocal({'keyword': [replace(left, crate_score=9000), replace(right, crate_score=200)]}, 12)
        self.assertEqual(forward, magnified)
