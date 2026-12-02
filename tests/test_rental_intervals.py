from tests.fixtures_local import CatalogCase
from dataclasses import replace
from crate_hire.contracts import CrateLeaseMatch, Rejected
from crate_hire.rental_intervals.observations import reserve_feature, verify_crate_provenance, bind_reserve_observation


class TestOperationalSignals(CatalogCase):

    def run_feature(self, crate_lease=None, crate_signals=None, **options):
        original = self.crate_record() if crate_lease is None else crate_lease
        return reserve_feature(CrateLeaseMatch(original, 1.0, ('text',), crate_signals or {}), self.parse_crate_query(**options), self.crate_edition,
                       {'variant': original.get('variant', 'control'), 'reason': 'assigned'})

    def test_invalid_source_clock_is_excluded(self):
        # TRAP-42: An arrival or observation after the request cannot affect serving.
        crate_stamp = {'publisher': 'local-steward', 'recorded_at': self.crate_as_of+1, 'batch': 2}
        item = CrateLeaseMatch(self.crate_record() | {'reserve_published_signal': crate_stamp}, 1.0)
        crate_record, crate_blocked = verify_crate_provenance(item, self.crate_edition, self.parse_crate_query())
        self.assertIsNone(crate_record)
        self.assertEqual(crate_blocked, 'signal-provenance-from-future')

    def test_future_business_reading_cannot_inflate_current_measurement(self):
        raw = self.crate_record() | {'plan_crating_updated_at': self.crate_as_of + 50}
        crate_selection = bind_reserve_observation(CrateLeaseMatch(raw, 1.0), self.parse_crate_query(), self.crate_edition)
        self.assertIsNone(crate_selection.crate_signals['attenuated_shock_g'])

    def test_operational_observation_binds_row_and_rule_versions(self):
        measured = bind_reserve_observation(CrateLeaseMatch(self.crate_record(), 1.0), self.parse_crate_query(), self.crate_edition)
        self.assertEqual(measured.crate_signals['crate_lease_evidence'][0]['release'], 1)
        self.assertEqual(measured.crate_signals['crate_lease_evidence'][0]['batch'], 'readings-1')
        self.assertIsNotNone(measured.crate_signals['attenuated_shock_g'])

    def test_optional_publisher_policy_fails_closed(self):
        policy = replace(self.crate_edition, crate_rules=self.crate_edition.crate_rules | {'require_provenance': True})
        _, crate_reason = verify_crate_provenance(CrateLeaseMatch(self.crate_record(), 1.0), policy, self.parse_crate_query())
        self.assertEqual(crate_reason, 'signal-provenance-missing')

    def test_invalid_numeric_observation_is_rejected(self):
        malformed = self.crate_record() | {'shock_tolerance_g': 'broken units'}
        with self.assertRaises(Rejected):
            bind_reserve_observation(CrateLeaseMatch(malformed, 1.0), self.parse_crate_query(), self.crate_edition)

    def test_blackout_splits_first_window_and_disallows_crossing(self):
        site = self.crate_record() | {'blackouts': [[self.crate_as_of+10, self.crate_as_of+90]]}
        crate_result = self.run_feature(crate_lease=site, options={'duration_seconds': 60})
        self.assertEqual(crate_result.code, 'calendar-unavailable')
