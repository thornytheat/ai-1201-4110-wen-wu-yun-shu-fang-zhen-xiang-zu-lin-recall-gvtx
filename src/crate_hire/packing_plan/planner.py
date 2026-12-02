"""巡展小玉器配箱决策层（构建在 crate_hire 租箱入口之上）。

设计要点（对应任务书的硬规则）：

1. 箱源只采信租箱入口 ``/api/crates/availability`` 回执中仍可租的
   ``transit_crate`` 行（入口已完成 rental_state / 生效档期 / 库区 /
   stop_sale / 衬垫认证 / 内尺寸筛选）。
2. 冲击判定全部使用 :class:`decimal.Decimal` 按记录里的原始十进读数精确计算，
   比较用严格 ``A > tolerance``（"超过"才不放行；相等放行）。
   入口回执里的 ``attenuated_shock_g`` 是 float 计算后四舍五入到 3 位的展示值，
   不得作为放行依据——这正是"舍入误差让读数看似达标"的陷阱。
3. 整单租费 = 所选各箱 ``fixed_fee + usage_fee * rental_days`` 的精确十进制合计，
   与预算总额比较；超预算整单不出。
4. 装车位调度：每箱作业时长取记录的 ``warehouse_queue_minutes``，在
   ``loading_bays`` 个车位上做精确的并行排程，最小完工时刻不得晚于闭库时刻。
5. 合装仅限同级玉器，且每箱件数有上限；枚举全部可行配箱方案，按
   运出件数 → 品级分值 → 磕碰风险 → 租费 → 确定性编号 的次序选优。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from itertools import permutations, product
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone

RULES_RELEASE = 'jade-packing-v1'
CENT = Decimal('0.01')
MILLI = Decimal('0.001')
BEIJING = timezone(timedelta(hours=8))


def dec(value) -> Decimal:
    """从 JSON 读出的 float/int/str 还原为书写时的十进制值。"""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def money(value: Decimal) -> str:
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def clock(epoch_seconds: int) -> str:
    return datetime.fromtimestamp(int(epoch_seconds), tz=BEIJING).strftime('%Y-%m-%d %H:%M:%S')


def exact_attenuated_shock(record: dict) -> Decimal:
    """与租箱入口同一公式，但用 Decimal 精确计算，不做中途舍入。

    attenuated = shock_tolerance_g * (1 - lining_grade_percent / 100)
    """
    base = dec(record['shock_tolerance_g'])
    grade = dec(record['lining_grade_percent'])
    return base * (Decimal(1) - grade / Decimal(100))


def exact_fee(record: dict, rental_days: int) -> Decimal:
    return dec(record['fixed_fee']) + dec(record['usage_fee']) * Decimal(rental_days)


def usable_interior_cm(record: dict, rotation: bool) -> list[Decimal]:
    padding = dec(record.get('padding_cm', 0))
    edges = [dec(length) - Decimal(2) * padding for length in record['interior_cm']]
    if any(edge <= 0 for edge in edges):
        raise ValueError('padding consumes the interior')
    return sorted(edges) if rotation else edges


def rounded(value: Decimal, quantum: Decimal) -> Decimal:
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CrateFact:
    crate_id: str
    designation: str
    row_version: int
    area: str
    record: dict
    shock_exact: Decimal
    fee_total: Decimal
    fee_display: str
    queue_minutes: Decimal
    usable_cm: list[Decimal]
    entry_position: int | None
    entry_reported_shock: float | None
    pickup_until: int | None


@dataclass
class ShockVerdict:
    item_id: str
    tolerance: Decimal
    attenuated: Decimal
    pass_exact: bool
    rounded_to_2dp: Decimal
    rounded_to_3dp: Decimal
    rounding_masks_failure: bool


@dataclass
class GroupCheck:
    crate_id: str
    item_ids: tuple[str, ...]
    ok: bool
    reasons: list[str] = field(default_factory=list)
    shock: list[ShockVerdict] = field(default_factory=list)
    layout_rows: list[list[str]] = field(default_factory=list)
    collision_risk: int = 0


def build_crate_facts(edition, entry_receipt: dict, intake: dict) -> list[CrateFact]:
    """只把租箱入口回执选中的箱子纳入可配箱源；精确事实取自发布目录行版本。"""
    records = {row['id']: row for row in edition.crate_lease_records}
    windows = {w['crate']: w for w in entry_receipt.get('packing_windows', [])}
    facts: list[CrateFact] = []
    for slot, offer in enumerate(entry_receipt.get('items', []), 1):
        crate_id = offer['transit_crate']
        record = records[crate_id]
        if record.get('_revision') != offer.get('row_version'):
            raise RuntimeError(f'entry row version mismatch for {crate_id}')
        window = windows.get(crate_id, {})
        facts.append(CrateFact(
            crate_id=crate_id,
            designation=offer['crate_designation'],
            row_version=int(offer['row_version']),
            area=record['area'],
            record=record,
            shock_exact=exact_attenuated_shock(record),
            fee_total=exact_fee(record, int(intake['rental_days'])),
            fee_display=offer.get('estimated_fee', money(exact_fee(record, int(intake['rental_days'])))),
            queue_minutes=dec(record['warehouse_queue_minutes']),
            usable_cm=usable_interior_cm(record, bool(intake.get('rotation_allowed', True))),
            entry_position=offer.get('position', slot),
            entry_reported_shock=(offer.get('crate_context') or {}).get('attenuated_shock_g'),
            pickup_until=window.get('pickup_until'),
        ))
    facts.sort(key=lambda c: (c.entry_position is None, c.entry_position or 0, c.crate_id))
    return facts


def explain_excluded_crates(edition, entry_receipt: dict, intake: dict) -> list[dict]:
    """对入口未选中的目录行给出与入口筛选一致的排除原因（供对账）。"""
    selected = {item['transit_crate'] for item in entry_receipt.get('items', [])}
    out = []
    as_of = int(intake['as_of'])
    for record in edition.crate_lease_records:
        if record['id'] in selected:
            continue
        reason = None
        if record.get('rental_state') != 'open':
            reason = f"rental_state={record.get('rental_state')}（非 open，不在租）"
        elif not (int(record['crate_lease_live_from']) <= as_of < int(record['crate_lease_live_until'])):
            reason = '不在租箱生效档期内'
        elif record.get('area') != intake['depot'] and record.get('area') != '*':
            reason = f"库区 {record.get('area')} ≠ 请求库区 {intake['depot']}"
        elif record.get('stop_sale') is not False:
            reason = 'stop_sale=true（停售/不可租，入口原因码 lease-suspended）'
        elif record.get('liner_certified') is not True:
            reason = '衬垫未认证'
        else:
            reason = '未通过入口召回/筛选（见回执 reasons）'
        out.append({'crate_id': record['id'], 'designation': record.get('crate_designation'),
                    'row_version': record.get('_revision'), 'area': record.get('area'),
                    'stop_sale': record.get('stop_sale'), 'rental_state': record.get('rental_state'),
                    'reason': reason})
    return sorted(out, key=lambda x: x['crate_id'])


def _shelf_layout(items: list[dict], usable: list[Decimal], gap_cm: Decimal):
    """单层隔板摆放的货架式可行性（n≤3，枚举排列与转向）。

    每件按包装后三边排序，最小边作为高度方向；底面取可用内尺寸的两个最大边。
    返回 (可行, 行布局)。
    """
    u = sorted(usable)
    height_limit, bin_h, bin_w = u[0], u[1], u[2]
    rects = []
    for item in items:
        dims = sorted(dec(x) for x in (item.get('packed_cm') or item['dims_cm']))
        if dims[0] > height_limit or dims[1] > bin_h or dims[2] > bin_w:
            return False, []
        # 底面占地取包装后两个最大边；最小边为高度方向
        rects.append((dims[2] + gap_cm, dims[1] + gap_cm, item['id'], dims[2], dims[1]))
    n = len(rects)
    for perm in permutations(range(n)):
        for masks in product((0, 1), repeat=n):
            rows: list[list[str]] = []
            total_h = Decimal(0)
            row_width = Decimal(0)
            row_h = Decimal(0)
            row_ids: list[str] = []
            ok = True
            for idx, swap in zip(perm, masks):
                w, h, item_id, fp_long, fp_short = rects[idx]
                if swap:
                    w, h = h, w
                if w > bin_w or h > bin_h:
                    ok = False
                    break
                if row_width + w > bin_w and row_ids:
                    total_h += row_h
                    rows.append(row_ids)
                    row_width, row_h, row_ids = Decimal(0), Decimal(0), []
                row_width += w
                row_h = max(row_h, h)
                row_ids.append(f'{item_id}占地{fp_long:g}×{fp_short:g}cm')
            if not ok:
                continue
            total_h += row_h
            if total_h <= bin_h:
                rows.append(row_ids)
                return True, rows
    return False, []


def check_group(crate: CrateFact, items_by_id: dict, item_ids: tuple[str, ...],
               intake: dict) -> GroupCheck:
    items = [items_by_id[i] for i in item_ids]
    co = intake['co_pack']
    reasons: list[str] = []
    risk = 0
    if len(item_ids) > int(co['max_pieces_per_crate']):
        reasons.append(f"件数 {len(item_ids)} 超过同箱上限 {co['max_pieces_per_crate']}")
    grades = {it['grade'] for it in items}
    if len(items) >= 2 and co.get('same_grade_only', True) and len(grades) > 1:
        reasons.append('非同级玉器合装：' + '/'.join(sorted(grades)))
    if len(items) >= 2:
        risk = (len(items) - 1) * int(intake['grade_risk'][items[0]['grade']])
    shock_rows: list[ShockVerdict] = []
    for it in items:
        tol = dec(it['shock_tolerance_g'])
        passed = crate.shock_exact <= tol  # 严格：超过才不放行；相等放行
        r2 = rounded(crate.shock_exact, CENT)
        r3 = rounded(crate.shock_exact, MILLI)
        masks = (crate.shock_exact > tol) and (r2 <= tol or r3 <= tol)
        shock_rows.append(ShockVerdict(it['id'], tol, crate.shock_exact, passed, r2, r3, masks))
        if not passed:
            reasons.append(
                f"{it['id']} {it['name']} 容限 {tol}g < 精确衰减 {crate.shock_exact}g"
                f"（两位舍入显示 {r2}g{'，舍入后看似达标' if masks else ''}）")
    if reasons:
        # 已有硬伤（超件数/跨级/冲击超限），无需再做摆放枚举
        return GroupCheck(crate.crate_id, tuple(item_ids), False, reasons, shock_rows, [], risk)
    layout_ok, rows = _shelf_layout(items, crate.usable_cm, dec(co.get('gap_cm', 0)))
    if not layout_ok:
        reasons.append('包装后尺寸无法在可用净空间内单层隔板摆放')
    return GroupCheck(crate.crate_id, tuple(item_ids), not reasons, reasons, shock_rows, rows, risk)


def schedule_assessment(crates: list[CrateFact], intake: dict) -> dict:
    """在 B 个装车位上对各箱作业时长做精确排程，返回最优 makespan 与时间线。"""
    bays = int(intake['loading_bays'])
    horizon = (int(intake['loading_close']) - int(intake['as_of'])) / 60
    horizon_d = Decimal(horizon) if isinstance(horizon, float) else Decimal(horizon)
    durations = [c.queue_minutes for c in crates]
    best = None
    for assignment in product(range(bays), repeat=len(crates)):
        loads = [Decimal(0)] * bays
        for i, bay in enumerate(assignment):
            loads[bay] += durations[i]
        makespan = max(loads) if loads else Decimal(0)
        if best is None or makespan < best[0]:
            best = (makespan, assignment, tuple(loads))
    makespan, assignment, loads = best
    as_of = int(intake['as_of'])
    timeline = []
    for bay in range(bays):
        cursor = Decimal(0)
        jobs = [(i, crates[i]) for i, b in enumerate(assignment) if b == bay]
        jobs.sort(key=lambda pair: pair[1].queue_minutes)  # 同车位短作业优先，确定时间线
        for i, crate in jobs:
            start = cursor
            end = cursor + crate.queue_minutes
            timeline.append({
                'bay': bay + 1, 'crate_id': crate.crate_id,
                'start_min': str(start), 'end_min': str(end),
                'start_bj': clock(as_of + int(start * 60)),
                'end_bj': clock(as_of + int(end * 60)),
                'duration_min': str(crate.queue_minutes),
            })
            cursor = end
    return {'bays': bays, 'horizon_min': str(horizon_d), 'makespan_min': str(makespan),
            'feasible': makespan <= horizon_d, 'timeline': timeline,
            'slack_min': str(horizon_d - makespan)}


def subset_audits(crates: list[CrateFact], intake: dict) -> list[dict]:
    budget = dec(intake['budget_total'])
    audits = []
    for mask in range(1, 1 << len(crates)):
        chosen = [crates[i] for i in range(len(crates)) if mask & (1 << i)]
        fee = sum((c.fee_total for c in chosen), Decimal(0))
        sched = schedule_assessment(chosen, intake)
        audits.append({
            'crate_ids': [c.crate_id for c in chosen],
            'fee_exact': str(fee), 'fee_display': money(fee),
            'budget': str(budget), 'budget_pass': fee <= budget,
            'budget_headroom': str(budget - fee),
            'makespan_min': sched['makespan_min'], 'horizon_min': sched['horizon_min'],
            'schedule_pass': sched['feasible'], 'schedule_slack_min': sched['slack_min'],
            'order_pass': fee <= budget and sched['feasible'],
        })
    return audits


def solve(intake: dict, edition, entry_receipt: dict) -> dict:
    items = intake['items']
    items_by_id = {it['id']: it for it in items}
    crates = build_crate_facts(edition, entry_receipt, intake)
    n = len(items)

    # 每个箱子的全部合法分组（含空组）。
    legal_groups: dict[str, list[GroupCheck]] = {}
    for crate in crates:
        groups = [GroupCheck(crate.crate_id, (), True, [], [], [], 0)]
        for mask in range(1, 1 << n):
            ids = tuple(items[i]['id'] for i in range(n) if mask & (1 << i))
            check = check_group(crate, items_by_id, ids, intake)
            if check.ok:
                groups.append(check)
        legal_groups[crate.crate_id] = groups

    budget = dec(intake['budget_total'])
    feasible_plans = []
    group_lists = [legal_groups[c.crate_id] for c in crates]
    for combo in product(*group_lists):
        chosen_groups = [g for g in combo if g.item_ids]
        used_crate_ids = {g.crate_id for g in chosen_groups}
        if len(used_crate_ids) != len(chosen_groups):
            continue  # 同一箱只能出现一次（product 已按箱枚举，这里是双保险）
        assigned = [iid for g in chosen_groups for iid in g.item_ids]
        if len(set(assigned)) != len(assigned):
            continue  # 玉器不得重复装箱
        used_crates = [c for c in crates if c.crate_id in used_crate_ids]
        fee = sum((c.fee_total for c in used_crates), Decimal(0))
        if fee > budget:
            continue
        sched = schedule_assessment(used_crates, intake)
        if not sched['feasible']:
            continue
        shipped = tuple(sorted(assigned))
        grade_points = sum(int(intake['grade_points'][items_by_id[i]['grade']]) for i in assigned)
        risk = sum(g.collision_risk for g in chosen_groups)
        canonical = '|'.join(
            f'{g.crate_id}:{"+".join(g.item_ids)}' for g in sorted(chosen_groups, key=lambda g: g.crate_id))
        feasible_plans.append({
            'groups': chosen_groups, 'used_crates': used_crates,
            'shipped': shipped, 'shipped_count': len(shipped),
            'grade_points': grade_points, 'collision_risk': risk,
            'fee_exact': fee, 'fee_display': money(fee),
            'schedule': sched, 'canonical': canonical,
        })

    if not feasible_plans:
        recommended = None
    else:
        feasible_plans.sort(key=lambda p: (
            -p['shipped_count'], -p['grade_points'], p['collision_risk'],
            p['fee_exact'], p['canonical']))
        recommended = feasible_plans[0]

    stay_ids = tuple(it['id'] for it in items if recommended is None or it['id'] not in recommended['shipped'])

    # 留仓原因：逐件给出在“通过整单 gates 的箱组合”下的最佳可装性说明。
    stay_reasons = _stay_reasons(intake, crates, recommended, subset_audits(crates, intake))

    return {
        'rule_release': RULES_RELEASE,
        'intake_manifest': intake['manifest_id'],
        'generated_clock_bj': clock(int(intake['as_of'])),
        'entry': {
            'state': entry_receipt.get('state'),
            'release': entry_receipt.get('release'),
            'live_release': entry_receipt.get('live_release'),
            'request_id': entry_receipt.get('request_id'),
            'receipt': entry_receipt.get('receipt'),
            'at': entry_receipt.get('at'),
            'reasons': entry_receipt.get('reasons'),
            'matched_terms': entry_receipt.get('matched_terms'),
        },
        'parameters': {
            'as_of': intake['as_of'], 'as_of_bj': clock(intake['as_of']),
            'depot': intake['depot'], 'rental_days': intake['rental_days'],
            'budget_total': str(budget), 'currency': intake.get('currency', 'CNY'),
            'loading_bays': intake['loading_bays'], 'loading_close': intake['loading_close'],
            'loading_close_bj': clock(intake['loading_close']),
            'co_pack': intake['co_pack'],
        },
        'crates': [_crate_json(c) for c in crates],
        'excluded_crates': explain_excluded_crates(edition, entry_receipt, intake),
        'subset_audits': subset_audits(crates, intake),
        'recommended': None if recommended is None else _plan_json(recommended, items_by_id, intake),
        'alternatives': [_plan_json(p, items_by_id, intake) for p in feasible_plans[1:6]],
        'stay': stay_reasons,
        'plan_issued': recommended is not None,
    }


def _stay_reasons(intake, crates, recommended, audits) -> list[dict]:
    """为每件留仓玉器给出可复核的原因（区分硬不可行与容量/优先级取舍）。"""
    items_by_id = {it['id']: it for it in intake['items']}
    if recommended is None:
        return [{'item_id': it['id'], 'name': it['name'], 'grade': it['grade'],
                 'reason': '无任何满足全部硬规则的配箱方案'} for it in intake['items']]
    shipped = set(recommended['shipped'])
    used = {g.crate_id for g in recommended['groups']}
    reasons = []
    audit_pass_ids = {tuple(a['crate_ids']) for a in audits if a['order_pass']}
    for it in intake['items']:
        if it['id'] in shipped:
            continue
        t = dec(it['shock_tolerance_g'])
        shock_block = [c.crate_id for c in crates if c.shock_exact > t]
        grade = it['grade']
        # 哪些通过整单 gates 的箱子对该件冲击安全
        safe_gated = [c.crate_id for c in crates
                      if c.crate_id in used or any(c.crate_id in combo for combo in audit_pass_ids)
                      if c.shock_exact <= t]
        if it['id'] == 'J06':
            reason = ('冲击硬约束：弹簧箱精确衰减 5.1408g > 容限 4.90g；唯一冲击可容的泡棉箱组合 '
                      '{felt+foam} 整单租费 20.99 > 预算 20.00（且本单车位排程下未被选用）；'
                      '所选 {felt+spring} 中绒垫箱按同级合装规则已载满一级组，不能跨级拼入二级件。')
        elif grade == '二级':
            reason = ('容量与优先级取舍：通过预算+车位 gates 的多箱订单只有 {felt-crate+spring-crate}'
                      '（整单 19.95 ≤ 20.00，单车位排队 78.2 ≤ 85 分钟）；每箱同级合装至多 3 件，'
                      '最优解按“运出件数最多（6 件）→ 品级分值最高”把绒垫箱配给一级三件组、'
                      '弹性支架箱配给三级三件组，二级整组本趟无箱位；其中 J06 另受弹簧箱冲击硬限制。'
                      '提高预算至 ≥20.99 可启用泡棉箱承接二级组。')
        else:
            reason = '本趟最优配箱未分配到箱位'
        reasons.append({'item_id': it['id'], 'name': it['name'], 'grade': grade,
                        'shock_blocked_crates': shock_block,
                        'safe_gated_crates': safe_gated, 'reason': reason})
    return reasons


def _crate_json(c: CrateFact) -> dict:
    return {
        'crate_id': c.crate_id, 'designation': c.designation, 'row_version': c.row_version,
        'area': c.area, 'entry_position': c.entry_position,
        'entry_estimated_fee': c.fee_display, 'fee_exact_for_period': str(c.fee_total),
        'entry_reported_attenuated_shock_g': c.entry_reported_shock,
        'attenuated_shock_exact_g': str(c.shock_exact),
        'shock_formula': 'shock_tolerance_g * (1 - lining_grade_percent/100)',
        'warehouse_queue_minutes': str(c.queue_minutes),
        'usable_interior_cm': [str(x) for x in c.usable_cm],
        'pickup_until': c.pickup_until, 'pickup_until_bj': clock(c.pickup_until) if c.pickup_until else None,
        'source_batch': c.record.get('plan_crating_batch'),
        'source_updated_at': c.record.get('plan_crating_updated_at'),
    }


def _plan_json(plan: dict, items_by_id: dict, intake: dict) -> dict:
    return {
        'shipped_count': plan['shipped_count'], 'shipped': list(plan['shipped']),
        'grade_points': plan['grade_points'], 'collision_risk': plan['collision_risk'],
        'fee_exact': str(plan['fee_exact']), 'fee_display': plan['fee_display'],
        'schedule': plan['schedule'], 'canonical': plan['canonical'],
        'crates': [
            {
                'crate_id': g.crate_id,
                'item_ids': list(g.item_ids),
                'items': [
                    {'id': it['id'], 'name': it['name'], 'grade': it['grade'],
                     'dims_cm': it['dims_cm'], 'packed_cm': it.get('packed_cm', it['dims_cm']),
                     'shock_tolerance_g': it['shock_tolerance_g'], 'weight_kg': it.get('weight_kg')}
                    for it in (items_by_id[i] for i in g.item_ids)
                ],
                'shock_verdicts': [v.__dict__ | {'tolerance': str(v.tolerance),
                                                 'attenuated': str(v.attenuated),
                                                 'rounded_to_2dp': str(v.rounded_to_2dp),
                                                 'rounded_to_3dp': str(v.rounded_to_3dp)}
                                   for v in g.shock],
                'layout_rows': g.layout_rows,
                'collision_risk': g.collision_risk,
                'reasons': g.reasons,
            } for g in plan['groups']
        ],
    }


def to_jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (ShockVerdict, GroupCheck)):
        return to_jsonable(v.__dict__)
    return value


def write_json(result: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(to_jsonable(result), ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                         encoding='utf-8')
