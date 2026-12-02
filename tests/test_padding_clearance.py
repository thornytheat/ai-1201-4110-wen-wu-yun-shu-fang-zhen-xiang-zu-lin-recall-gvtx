from tests.fixtures_local import CatalogCase
from crate_hire.padding_clearance.conditions import check_crate_eligibility


class TestEligibility(CatalogCase):

    def evaluate_crate(self, crate_record=None, **crate_changes):
        return check_crate_eligibility(self.crate_record() if crate_record is None else crate_record, self.parse_crate_query(**crate_changes), self.crate_edition.crate_rules)

    def test_effective_window_uses_exclusive_end(self):
        end = self.crate_record()['crate_lease_live_until']
        self.assertEqual(self.evaluate_crate(crate_as_of=end).code, 'outside-effective-window')

    def test_missing_operational_state_never_defaults_open(self):
        broken = dict(self.crate_record())
        del broken['rental_state']
        self.assertEqual(self.evaluate_crate(broken).code, 'malformed-state')

    def test_malformed_dates_are_masked_independently(self):
        # TRAP-44: The broken record cannot poison or pass the eligible set.
        crate_match = self.crate_record() | {'crate_lease_live_from': 'late'}
        self.assertEqual(self.evaluate_crate(crate_match).code, 'malformed-integer')
        self.assertTrue(self.evaluate_crate().usable)

    def test_unexpected_area_does_not_pass(self):
        notice = self.crate_record() | {'area': 'unserved'}
        self.assertEqual(self.evaluate_crate(notice).code, 'out-of-area')

    def test_operator_hold_expires_at_upper_boundary(self):
        crate_active = {'code': 'close-for-review', 'from': self.crate_as_of-1, 'until': self.crate_as_of+50}
        item = self.crate_record() | {'crate_lease_holds': [crate_active]}
        self.assertEqual(self.evaluate_crate(item).code, 'operator-hold')
        self.assertTrue(self.evaluate_crate(item, crate_as_of=self.crate_as_of+50).usable)

    def test_missing_required_clearance_is_visible_as_a_hold(self):
        crate_query_value = self.parse_crate_query()
        rule = self.crate_edition.crate_rules | {'clearance_version': 8}
        self.assertEqual(check_crate_eligibility(self.crate_record(), crate_query_value, rule).code, 'clearance-version-unavailable')

    def test_domain_operational_rule(self):
        self.assertEqual(self.evaluate_crate(self.crate_record() | {'interior_cm': [7, 6]}).code, 'malformed-dimensions')
