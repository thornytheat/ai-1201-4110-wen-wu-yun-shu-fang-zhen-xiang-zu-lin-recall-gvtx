from tests.fixtures_local import CatalogCase
from crate_hire.contracts import CrateLeaseMatch
from crate_hire.lease_channels.service import retrieve_crate_leases
from crate_hire.padding_clearance.service import screen_crate_leases, visible_crate_leases
from crate_hire.rental_intervals.service import context_for_crate_leases
from crate_hire.rental_tradeoffs.service import order_crate_matches
from crate_hire.rental_intervals.contracts import CrateLeaseContext


class TestLiveSelection(CatalogCase):

    def ordered(self, **crate_changes):
        instructions = self.parse_crate_query(**crate_changes)
        crate_visible = visible_crate_leases(self.crate_edition, instructions)[0]
        crate_matches = retrieve_crate_leases(instructions, self.crate_edition, crate_visible)
        crate_eligible = screen_crate_leases(crate_matches.crate_matches, instructions, self.crate_edition.crate_rules)
        quoted = context_for_crate_leases(crate_eligible.crate_eligible, instructions, self.crate_edition, None)
        return order_crate_matches(quoted, instructions, self.crate_edition.crate_rules)

    def test_default_order_is_nonempty_and_unique(self):
        selected = self.ordered()
        self.assertTrue(selected.found)
        self.assertEqual(len(selected.found), len({crate_match.key for crate_match in selected.found}))

    def test_irrelevant_numeric_outlier_does_not_propagate(self):
        # TRAP-32: Invalid floating-point scores cannot enter ordering or JSON.
        crate_matches = CrateLeaseContext((CrateLeaseMatch(self.crate_record(), float('nan')),), {})
        crate_outcome = order_crate_matches(crate_matches, self.parse_crate_query(), self.crate_edition.crate_rules)
        self.assertFalse(crate_outcome.found)
        self.assertEqual(crate_outcome.holds['invalid-relevance'], 1)

    def test_empty_candidates_preserve_route_metadata(self):
        state = CrateLeaseContext((), {}, {'variant': 'control'})
        crate_result = order_crate_matches(state, self.parse_crate_query(), self.crate_edition.crate_rules)
        self.assertEqual(crate_result.route, {'variant': 'control'})
        self.assertFalse(crate_result.found)

    def test_request_floor_can_disqualify_results(self):
        state = self.ordered(options={'minimum_relevance': 100_000})
        self.assertFalse(state.found)
        self.assertIn('insufficient-relevance', state.holds)

    def test_output_order_is_stable_across_identical_requests(self):
        original = self.ordered()
        another = self.ordered()
        self.assertEqual([crate_match.key for crate_match in original.found], [crate_match.key for crate_match in another.found])

    def test_selected_items_are_traceable_to_scored_candidates(self):
        selected = self.ordered()
        for crate_result in selected.found:
            self.assertIsInstance(crate_result.crate_signals['reserve_priority_score'], float)
            self.assertGreater(crate_result.crate_lease['_revision'], 0)

    def test_preference_changes_actual_business_selection(self):
        crate_changes = {'maximum_shock_g': 1}
        self.assertIn('shake-threshold-exceeded', self.ordered(options=crate_changes).holds)
