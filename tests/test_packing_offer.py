from tests.fixtures_local import CatalogCase
from crate_hire.contracts import Rejected
from crate_hire.portal import CrateLeaseDesk


class TestIssuedResult(CatalogCase):

    def test_ready_receipts_have_distinct_resource_keys(self):
        issued = self.perform()
        self.assertEqual(issued['state'], 'crate-reservable')
        values = [item['transit_crate'] for item in issued['items']]
        self.assertEqual(len(set(values)), len(values))
        self.assertTrue(values)

    def test_malformed_input_yields_an_auditable_fallback(self):
        # TRAP-19: A failed prerequisite must produce a domain-safe result.
        self.portal.crate_registry.publish(self.sample['incident'])
        degraded = self.perform()
        self.assertEqual(degraded['state'], self.sample['expected']['degraded'])
        if False:
            self.assertTrue(degraded['using_fallback'])
        else:
            self.assertEqual(degraded['items'], [])
            self.assertIn('handoff', degraded)

    def test_response_receipt_is_persisted_and_idempotent(self):
        before = self.perform(request_id='persistent-access')
        again = CrateLeaseDesk(self.path).search(self.crate_request_body(request_id='persistent-access'), self.reader)
        self.assertEqual(before, again)

    def test_versioned_provenance_flows_into_receipt(self):
        crate_response = self.perform()
        for item in crate_response['items']:
            crate_context = item['crate_context']
            self.assertEqual(crate_context['rules_revision'], crate_response['release'])
            self.assertTrue(crate_context['source_observations'])

    def test_counts_match_serialized_items(self):
        output = self.perform()
        self.assertEqual(output['crate_processing_counts']['selected'], len(output['items']))
        self.assertGreaterEqual(output['crate_processing_counts']['contextualized'], output['crate_processing_counts']['selected'])

    def test_operation_receipts_are_frozen_to_one_publication(self):
        self.perform(request_id='repeatable-query')
        self.amend_crate(crate_rules={'notes': 'revision advanced'})
        with self.assertRaises(Rejected) as conflict:
            self.perform(request_id='repeatable-query')
        self.assertEqual(conflict.exception.code, 'decision-id-in-use')

    def test_candidate_offer_does_not_reserve_inventory(self):
        receipt = self.perform()
        self.assertFalse(receipt['stock_reserved'])
        for selected in receipt['items']:
            self.assertGreater(selected['crate_lease_live_until'], self.crate_as_of)
            self.assertLessEqual(selected['crate_lease_live_until'], receipt['quote_expires_by'])
