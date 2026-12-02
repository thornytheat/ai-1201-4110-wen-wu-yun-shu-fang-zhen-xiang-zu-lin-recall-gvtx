"""玉器配箱决策层的硬规则与端到端选优回归。"""

from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from crate_hire.contracts import CrateLeaseReader, decode
from crate_hire.portal import CrateLeaseDesk
from crate_hire.packing_plan.planner import (
    exact_attenuated_shock, exact_fee, schedule_assessment, solve, dec,
)

ROOT = Path(__file__).resolve().parents[1]
INTAKE = json.loads((ROOT / 'sample_data' / 'jade_shipment.json').read_text(encoding='utf-8'))
ENTRY_BODY = decode((ROOT / 'sample_data' / 'jade_entry_request.json').read_text(encoding='utf-8'))
CATALOG = ROOT / 'sample_data' / 'field_catalog.json'


class JadePlanCase(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.desk = CrateLeaseDesk(Path(self.tmp.name) / 'catalog.state')
        self.desk.seed(str(CATALOG))
        self.reader = CrateLeaseReader('jade-test', ('public',))
        self.receipt = self.desk.search(ENTRY_BODY, self.reader)
        self.edition = self.desk.crate_registry.crate_snapshot()
        self.result = solve(INTAKE, self.edition, self.receipt)

    def test_entry_still_returns_the_three_open_quayside_crates(self):
        self.assertEqual(self.receipt['state'], 'crate-reservable')
        self.assertEqual({i['transit_crate'] for i in self.receipt['items']},
                         {'felt-crate', 'foam-crate', 'spring-crate'})
        self.assertIn('lease-suspended', self.receipt['reasons'])
        self.assertIn('out-of-area', self.receipt['reasons'])

    def test_exact_shock_rounding_trap_is_rejected(self):
        records = {r['id']: r for r in self.edition.crate_lease_records}
        spring_a = exact_attenuated_shock(records['spring-crate'])
        foam_a = exact_attenuated_shock(records['foam-crate'])
        self.assertEqual(spring_a, Decimal('5.1408'))
        self.assertEqual(foam_a, Decimal('4.8412'))
        # J02 容限 5.14：精确值超限；两位舍入后恰为 5.14 的“达标假象”
        self.assertGreater(spring_a, Decimal('5.14'))
        self.assertEqual(spring_a.quantize(Decimal('0.01')), Decimal('5.14'))
        # J03 容限 4.84：泡棉箱同样是精确超限、舍入伪装达标
        self.assertGreater(foam_a, Decimal('4.84'))
        self.assertEqual(foam_a.quantize(Decimal('0.01')), Decimal('4.84'))
        # 相等不算超过：J05 的 5.1408 对 spring 必须放行
        self.assertFalse(spring_a > Decimal('5.1408'))

    def test_whole_order_fee_uses_exact_period_total(self):
        records = {r['id']: r for r in self.edition.crate_lease_records}
        self.assertEqual(exact_fee(records['felt-crate'], 7), Decimal('8.52'))
        self.assertEqual(exact_fee(records['spring-crate'], 7), Decimal('11.43'))
        self.assertEqual(exact_fee(records['foam-crate'], 7), Decimal('12.47'))
        self.assertEqual(exact_fee(records['felt-crate'], 7)
                         + exact_fee(records['spring-crate'], 7), Decimal('19.95'))
        self.assertGreater(exact_fee(records['felt-crate'], 7)
                           + exact_fee(records['foam-crate'], 7), Decimal('20.00'))

    def test_bay_queue_deadline_gate(self):
        from crate_hire.packing_plan.planner import CrateFact
        intake = INTAKE
        records = {r['id']: r for r in self.edition.crate_lease_records}

        def fact(cid):
            r = records[cid]
            return CrateFact(cid, r['crate_designation'], 1, r['area'], r,
                             exact_attenuated_shock(r), exact_fee(r, 7), 'x',
                             dec(r['warehouse_queue_minutes']), [Decimal('69')] * 3,
                             1, None, 1796105100)

        horizon_intake = dict(intake)
        all_three = schedule_assessment([fact('felt-crate'), fact('foam-crate'), fact('spring-crate')],
                                       horizon_intake)
        self.assertEqual(all_three['bays'], 1)
        self.assertEqual(all_three['makespan_min'], '117.3')
        self.assertFalse(all_three['feasible'])  # 排队到闭库装不完
        chosen = schedule_assessment([fact('felt-crate'), fact('spring-crate')], horizon_intake)
        self.assertEqual(chosen['makespan_min'], '78.2')
        self.assertTrue(chosen['feasible'])
        two_bays = schedule_assessment(
            [fact('felt-crate'), fact('foam-crate'), fact('spring-crate')],
            dict(intake, loading_bays=2))
        self.assertEqual(two_bays['makespan_min'], '67.1')
        self.assertTrue(two_bays['feasible'])

    def test_recommended_plan_assignment_and_stay(self):
        self.assertTrue(self.result['plan_issued'])
        rec = self.result['recommended']
        self.assertEqual([b['crate_id'] for b in rec['crates']], ['felt-crate', 'spring-crate'])
        by_crate = {b['crate_id']: b['item_ids'] for b in rec['crates']}
        self.assertEqual(by_crate['felt-crate'], ['J01', 'J02', 'J03'])
        self.assertEqual(by_crate['spring-crate'], ['J07', 'J08', 'J09'])
        self.assertEqual(rec['shipped_count'], 6)
        self.assertEqual([s['item_id'] for s in self.result['stay']], ['J04', 'J05', 'J06'])
        self.assertEqual(rec['fee_exact'], '19.95')
        self.assertLessEqual(Decimal(rec['fee_exact']), Decimal(INTAKE['budget_total']))
        self.assertTrue(rec['schedule']['feasible'])
        # 推荐方案内每一条冲击判定都必须是精确通过
        for box in rec['crates']:
            for verdict in box['shock_verdicts']:
                self.assertTrue(verdict['pass_exact'],
                                f"{box['crate_id']} x {verdict['item_id']} 不应放行失败")
        # 每个箱内都是同级合装且不超过上限
        for box in rec['crates']:
            grades = {next(i['grade'] for i in INTAKE['items'] if i['id'] == iid)
                      for iid in box['item_ids']}
            self.assertEqual(len(grades), 1)
            self.assertLessEqual(len(box['item_ids']), 3)

    def test_subset_audit_rejects_over_budget_and_over_queue_orders(self):
        audits = {tuple(a['crate_ids']): a for a in self.result['subset_audits']}
        self.assertFalse(audits[('felt-crate', 'foam-crate')]['budget_pass'])
        self.assertFalse(audits[('foam-crate', 'spring-crate')]['order_pass'])
        self.assertFalse(audits[('felt-crate', 'foam-crate', 'spring-crate')]['order_pass'])
        self.assertTrue(audits[('felt-crate', 'spring-crate')]['order_pass'])

    def test_result_is_json_serializable_without_nan(self):
        from crate_hire.packing_plan.planner import to_jsonable
        rendered = json.dumps(to_jsonable(self.result), ensure_ascii=False, allow_nan=False)
        self.assertIn('J03', rendered)
