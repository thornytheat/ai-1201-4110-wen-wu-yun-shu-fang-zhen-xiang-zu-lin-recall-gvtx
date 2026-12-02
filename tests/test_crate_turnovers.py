from tests.fixtures_local import CatalogCase
from crate_hire.contracts import Rejected
from crate_hire.portal import CrateLeaseDesk


class TestReleaseLedger(CatalogCase):

    def test_publications_advance_and_retry_is_idempotent(self):
        options = {'settings': {'review_note': 'verified by steward'}}
        once = self.amend_crate(**options)
        repeated = self.amend_crate(**options)
        self.assertEqual(once, repeated)
        self.assertEqual(self.portal.crate_registry.current_crate(), 2)

    def test_operation_key_cannot_describe_two_amendments(self):
        self.amend_crate(crate_rules={'review_note': 'first'})
        with self.assertRaisesRegex(Rejected, r'[Oo]peration|identifier|token'):
            self.amend_crate(crate_rules={'review_note': 'changed'})

    def test_release_restores_previous_postings(self):
        # TRAP-54: A historical edition must pair records with its own index.
        key = self.first['id']
        cue = 'backdated-phrase'
        self.amend_crate(upsert=[self.first | {'crate_lease_terms': [cue]}])
        self.assertIn(key, self.portal.crate_registry.crate_snapshot().postings[cue])
        self.assertNotIn(cue, self.portal.crate_registry.crate_snapshot(1).postings)
        restore = self.portal.crate_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-postings'})
        self.assertEqual(restore['revision'], 3)
        self.assertNotIn(cue, self.portal.crate_registry.crate_snapshot().postings)

    def test_permanent_withdrawal_survives_rollback(self):
        key = self.first['id']
        self.amend_crate(ban=[key])
        self.portal.crate_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-others'})
        self.assertNotIn(key, {crate_lease['id'] for crate_lease in self.portal.crate_registry.crate_snapshot().crate_lease_records})
        self.assertNotIn(key, {crate_lease['id'] for crate_lease in self.portal.crate_registry.crate_snapshot(1).crate_lease_records})

    def test_two_writers_cannot_both_advance_same_base(self):
        from concurrent.futures import ThreadPoolExecutor

        def write(name):
            try:
                return self.amend_crate(operation_id=name, crate_rules={'revision_writer': name})['revision']
            except Rejected as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            crate_observed = set(pool.map(write, ('publisher-a', 'publisher-b')))
        self.assertEqual(crate_observed, {2, 'stale-base'})

    def test_new_process_recovers_same_release_data(self):
        self.amend_crate(crate_rules={'verified': True})
        crate_window = CrateLeaseDesk(self.path).crate_registry.crate_snapshot()
        self.assertEqual(crate_window.crate_edition_id, 2)
        self.assertIs(crate_window.crate_rules['verified'], True)

    def test_bad_amendment_rolls_back_atomically(self):
        item = self.first | {'crate_lease_terms': ['removed marker']}
        with self.assertRaises(Rejected):
            self.amend_crate(upsert=[item], crate_rules={'fragile_cargo_need_aliases': {'part 420': 'no-model'}})
        self.assertEqual(self.portal.crate_registry.current_crate(), 1)
        self.assertNotIn('removed', self.portal.crate_registry.crate_snapshot().postings)
