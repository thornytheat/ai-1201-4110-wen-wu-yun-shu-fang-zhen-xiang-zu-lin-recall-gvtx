from tests.fixtures_local import CatalogCase
from crate_hire.contracts import Rejected
from crate_hire.cargo_dimensions.service import review_reserve_dictionary
from crate_hire.cargo_dimensions.formulation import lex


class TestQueryIntake(CatalogCase):

    def test_query_normalizes_to_search_terms(self):
        packet = self.parse_crate_query()
        self.assertIn('shock', packet.crate_terms)
        self.assertEqual(packet.crate_area, 'quayside')

    def test_request_limits_reject_boolean_values(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_crate_query(limit=True)
        self.assertEqual(fault.exception.code, 'invalid-integer')

    def test_area_scope_is_validated(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_crate_query(options={'depot': 'outside-registry'})
        self.assertIn(fault.exception.code, ('unknown-area', 'conflicting-area'))

    def test_measurement_request_contract(self):
        packet = self.parse_crate_query(options={'fragile_cargo_need': {'shock_tolerance_g': 10}})
        self.assertEqual(packet.crate_constraints, {'shock_tolerance_g': 10.0})
        with self.assertRaises(Rejected):
            self.parse_crate_query(options={'fragile_cargo_need': {'unpublished_dimension': 10}})

    def test_offsets_point_back_to_original_input(self):
        # TRAP-45: Unicode normalization may change glyphs without moving the original span.
        raw = '🔥 Ｂirch cáfe ﬁttings'
        parsed = lex(raw)
        self.assertEqual(parsed[0].text, 'birch')
        self.assertEqual(raw[parsed[0].start:parsed[0].end], 'Ｂirch')
        self.assertEqual(parsed[-1].text, 'fittings')

    def test_numeric_identifier_cannot_be_normalized_away(self):
        with self.assertRaises(Rejected) as fault:
            review_reserve_dictionary(self.crate_edition.crate_rules | {'fragile_cargo_need_aliases': {'case 110': 'case'}})
        self.assertEqual(fault.exception.code, 'protected-model-code')

    def test_inline_and_explicit_quantities_are_consistent(self):
        raw = 'shock crate' + ' minimum:1' + self.crate_edition.crate_rules['measurement_units'][0]
        with self.assertRaises(Rejected) as fault:
            self.parse_crate_query(crate_query_value=raw, options={'minimum': 95})
        self.assertEqual(fault.exception.code, 'conflicting-measure')
