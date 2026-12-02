#!/usr/bin/env python3
"""从租箱入口取数并生成玉器配箱单。

用法（在仓库根目录）：
    python3 scripts/jade_packing.py \
        --db var/catalog.json \
        --intake sample_data/jade_shipment.json \
        --entry-request sample_data/jade_entry_request.json \
        --outdir output

流程：
  1. 必要时用 sample_data/field_catalog.json 的 initial 发布播种目录；
  2. 经 crate_hire 租箱入口（与 HTTP /api/crates/availability 同一代码路径）
     取得当前可租防震箱回执；
  3. packing_plan.planner 用 Decimal 精确规则枚举配箱方案并选优；
  4. 写出 output/packing_plan.json、output/entry_receipt.json、output/配箱单.md。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from crate_hire.contracts import CrateLeaseReader, decode  # noqa: E402
from crate_hire.portal import CrateLeaseDesk  # noqa: E402
from crate_hire.packing_plan.planner import solve, write_json  # noqa: E402
from crate_hire.packing_plan.report import render_markdown  # noqa: E402


def resolve(path: str) -> Path:
    p = Path(path)
    return p if p.is_absolute() else ROOT / p


def main() -> int:
    parser = argparse.ArgumentParser(description='生成巡展小玉器配箱单')
    parser.add_argument('--db', default='var/catalog.json')
    parser.add_argument('--sample-catalog', default='sample_data/field_catalog.json')
    parser.add_argument('--intake', default='sample_data/jade_shipment.json')
    parser.add_argument('--entry-request', default='sample_data/jade_entry_request.json')
    parser.add_argument('--outdir', default='output')
    parser.add_argument('--subject', default='local-reader')
    parser.add_argument('--role', action='append', default=['public'])
    args = parser.parse_args()

    db_path = resolve(args.db)
    intake_path = resolve(args.intake)
    entry_path = resolve(args.entry_request)
    out_dir = resolve(args.outdir)
    out_dir.mkdir(parents=True, exist_ok=True)

    intake = json.loads(intake_path.read_text(encoding='utf-8'))
    entry_body = decode(entry_path.read_text(encoding='utf-8'))

    desk = CrateLeaseDesk(db_path)
    if not desk.health()['release']:
        desk.seed(str(resolve(args.sample_catalog)))

    actor = CrateLeaseReader(subject=args.subject, roles=tuple(args.role))
    entry_receipt = desk.search(entry_body, actor)
    edition = desk.crate_registry.crate_snapshot()

    result = solve(intake, edition, entry_receipt)

    write_json(result, out_dir / 'packing_plan.json')
    (out_dir / 'entry_receipt.json').write_text(
        json.dumps(entry_receipt, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
        encoding='utf-8')
    (out_dir / '配箱单.md').write_text(render_markdown(result, intake), encoding='utf-8')

    rec = result['recommended']
    print(json.dumps({
        'plan_issued': result['plan_issued'],
        'entry_state': result['entry']['state'],
        'release': result['entry']['release'],
        'receipt': result['entry']['receipt'],
        'used_crates': [b['crate_id'] for b in rec['crates']] if rec else [],
        'shipped': rec['shipped'] if rec else [],
        'stay': [s['item_id'] for s in result['stay']],
        'total_fee': rec['fee_display'] if rec else None,
        'makespan_min': rec['schedule']['makespan_min'] if rec else None,
        'artifacts': [str(out_dir / 'packing_plan.json'),
                      str(out_dir / 'entry_receipt.json'),
                      str(out_dir / '配箱单.md')],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
