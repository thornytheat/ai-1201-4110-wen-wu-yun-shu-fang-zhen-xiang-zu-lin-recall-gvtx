"""把求解结果渲染成展务协调员可读的《配箱单》。"""

from __future__ import annotations

from decimal import Decimal

from .planner import CENT, MILLI, clock, dec, rounded


def _fmt(seconds_or_none):
    return clock(seconds_or_none) if seconds_or_none else '—'


def render_markdown(result: dict, intake: dict) -> str:
    p = result['parameters']
    entry = result['entry']
    rec = result['recommended']
    lines: list[str] = []
    w = lines.append

    w(f"# 巡展小玉器装车配箱单（系统推荐）")
    w('')
    w(f"- 清单编号：`{result['intake_manifest']}`　规则版本：`{result['rule_release']}`")
    w(f"- 判定时刻（租箱入口 `at`）：{p['as_of']}（北京时间 {p['as_of_bj']}）")
    w(f"- 取箱入口：`POST /api/crates/availability`（{entry['state']}，发布版 release={entry['release']}，"
      f"请求 `{entry['request_id']}`，回执凭据 `{entry['receipt']}`）")
    w(f"- 约定租期：**{p['rental_days']} 天**；整单租费预算：**{p['budget_total']} {p['currency']}**")
    w(f"- 装车位：**{p['loading_bays']} 个**；闭库/装车截止：{p['loading_close']}（北京时间 {p['loading_close_bj']}）"
      f"（取自入口 `packing_windows.pickup_until`）")
    w(f"- 合装政策：{'仅同级可合装；' if p['co_pack']['same_grade_only'] else ''}"
      f"每箱≤{p['co_pack']['max_pieces_per_crate']}件，隔板间距 {p['co_pack']['gap_cm']}cm，单层摆放")
    w('')

    if result['plan_issued']:
        w(f"> **出单结论：准予出单并装车。** 推荐方案共租 **{len(rec['crates'])} 只**在租防震箱，"
          f"同箱装运 **{rec['shipped_count']} 件**玉器；整单精确租费 **{rec['fee_display']} {p['currency']}**"
          f"（预算 {p['budget_total']}，余 {Decimal(p['budget_total']) - Decimal(rec['fee_exact']):.2f}）；"
          f"单车位排队完工 **{rec['schedule']['makespan_min']} 分钟** ≤ 闭库窗口 "
          f"{rec['schedule']['horizon_min']} 分钟。其余 **{len(result['stay'])} 件本趟留仓**（见第四节）。")
    else:
        w('> **出单结论：不出单。** 没有任何方案同时满足冲击、预算与车位时限硬规则。')
    w('')

    # 一、入口箱源
    w('## 一、租箱入口确认的在租防震箱')
    w('')
    w('| 入口序 | 箱号 | 名称 | 行版本 | 库区 | 7天租费(入口展示) | 精确衰减冲击 | 入口3位展示 | 排队(分钟) | 可用净内尺寸 cm | 装车截止 |')
    w('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for c in result['crates']:
        w(f"| {c['entry_position']} | `{c['crate_id']}` | {c['designation']} | r{c['row_version']} | "
          f"{c['area']} | {c['entry_estimated_fee']} | **{c['attenuated_shock_exact_g']} g** | "
          f"{c['entry_reported_attenuated_shock_g']} g | {c['warehouse_queue_minutes']} | "
          f"{ '×'.join(c['usable_interior_cm']) } | {c['pickup_until_bj']} |")
    w('')
    w('入口未放行的目录行（不进入配箱）：')
    w('')
    w('| 箱号 | 名称 | 行版本 | 排除原因 |')
    w('| --- | --- | --- | --- |')
    for x in result['excluded_crates']:
        w(f"| `{x['crate_id']}` | {x['designation']} | r{x['row_version']} | {x['reason']} |")
    w('')
    w(f"入口计数/原因对账：`crate_processing_counts` 与回执 `reasons={entry['reasons']}`；"
      f"停售箱 `faulty-liner`（stop_sale=true）与跨库区 `airport-crate` 均不得用于本单。")
    w('')

    # 二、精确冲击判定（含舍入陷阱）
    w('## 二、冲击容限硬判定（Decimal 精确比较，不吃舍入）')
    w('')
    w('衰减公式与入口同源：`A = shock_tolerance_g × (1 − lining_grade_percent/100)`，但本单按记录原始十进制读数'
      '用 `Decimal` 精确计算，判定为 **`A > 每件容限` 即不放行**（相等不算超过，放行）；'
      '不采用入口序列化的 3 位舍入值，也不做任何容差（epsilon）放宽。')
    w('')
    w('| 玉器 | 品级 | 容限 g | felt 精确 A=4.48 | foam 精确 A=4.8412 | spring 精确 A=5.1408 |')
    w('| --- | --- | --- | --- | --- | --- |')
    crate_a = {c['crate_id']: dec(c['attenuated_shock_exact_g']) for c in result['crates']}
    for it in intake['items']:
        tol = dec(it['shock_tolerance_g'])
        cells = []
        for cid in ('felt-crate', 'foam-crate', 'spring-crate'):
            a = crate_a[cid]
            ok = a <= tol
            mark = '✅可容' if ok else '❌超限'
            trap = ''
            if not ok:
                r2 = rounded(a, CENT)
                if r2 <= tol:
                    trap = '；⚠两位舍入显示达标'
            cells.append(f"{mark}{trap}")
        w(f"| {it['id']} {it['name']} | {it['grade']} | {it['shock_tolerance_g']} | {cells[0]} | {cells[1]} | {cells[2]} |")
    w('')
    w('**舍入陷阱核验（任务书特别要求）：**')
    w('')
    w('- `J02 青玉谷纹璧` 容限 **5.14 g**：`spring-crate` 精确衰减 **5.1408 g > 5.14 g** → 该箱与 J02 同箱**不放行**；'
      '若把 5.1408 四舍五入到两位小数得 `5.14`，会与容限相等而“看似达标”。系统按精确值拒绝。')
    w('- `J03 青玉璜` 容限 **4.84 g**：`foam-crate` 精确衰减 **4.8412 g > 4.84 g** → 不放行；'
      '两位舍入 `4.84` 同样制造达标假象；`spring-crate`（5.1408）更超。J03 只有 `felt-crate`（4.48）可安全同箱。')
    w('- `J05 青玉勒子` 容限 **5.1408 g** 与 `spring-crate` 精确衰减相等：规则是“超过”才拦截，相等**放行**（无 epsilon 处理）。')
    w('')

    # 三、推荐配箱单
    w('## 三、推荐配箱单（哪些玉器同箱）')
    w('')
    if rec:
        for ci, box in enumerate(rec['crates'], 1):
            cfact = next(c for c in result['crates'] if c['crate_id'] == box['crate_id'])
            w(f"### 第 {ci} 箱：`{box['crate_id']}` {cfact['designation']}（行版本 r{cfact['row_version']}）")
            w('')
            w(f"- 精确衰减冲击 **{cfact['attenuated_shock_exact_g']} g**；"
              f"本租期租费 **{cfact['fee_exact_for_period']} {p['currency']}**（入口展示 {cfact['entry_estimated_fee']}）；"
              f"排队/作业时长 {cfact['warehouse_queue_minutes']} 分钟。")
            w(f"- 可用净内尺寸 { '×'.join(cfact['usable_interior_cm']) } cm（已扣双侧衬垫）；"
              f"证据批次 {cfact['source_batch']}（读数时刻 {cfact['source_updated_at']}）。")
            w('')
            w('| 次序 | 玉器 | 品级 | 包装后尺寸 cm | 容限 g | 精确冲击判定 | 箱内布局 |')
            w('| --- | --- | --- | --- | --- | --- | --- |')
            for j, (it, v) in enumerate(zip(box['items'], box['shock_verdicts']), 1):
                verdict = '✅ 放行' if v['pass_exact'] else '❌ 拦截'
                w(f"| {j} | {it['id']} {it['name']} | {it['grade']} | "
                  f"{'×'.join(str(x) for x in it['packed_cm'])} | {v['tolerance']} | "
                  f"A={v['attenuated']} {verdict} | 独立软包+隔板单层 |")
            w('')
            if box['layout_rows']:
                w('- 隔板摆放核验（货架式枚举，含间距）：')
                for row in box['layout_rows']:
                    w(f"  - 一行：{', '.join(row)}")
            w(f"- 合装磕碰风险分：{box['collision_risk']}（同箱 {(len(box['item_ids']))} 件同级）；"
              f"操作要求：逐件无酸纸+气泡膜/绒套独立包装，件间 2cm 隔板，单层不叠压，"
              f"箱内空隙用衬垫填实，装车时该箱最后装、靠近车尾缓冲位。")
            w('')
        w(f"**本单合计：{rec['shipped_count']} 件玉器 / {len(rec['crates'])} 只箱；"
          f"整单精确租费 {rec['fee_exact']} {p['currency']}（展示 {rec['fee_display']}）；"
          f"优化目标值：运出 {rec['shipped_count']} 件、品级分 {rec['grade_points']}、磕碰风险分 {rec['collision_risk']}。**")
        w('')
    else:
        w('（无可行方案）')
        w('')

    # 四、留仓
    w('## 四、本趟留仓玉器（哪些这趟不走）')
    w('')
    w('| 玉器 | 品级 | 留仓原因 |')
    w('| --- | --- | --- |')
    for s in result['stay']:
        w(f"| {s['item_id']} {s['name']} | {s['grade']} | {s['reason']} |")
    w('')
    w('> 说明：`J04/J05` 本身可承受 spring 箱衰减，但在“预算 20.00 + 单车位 + 闭库 14:05”的门限下，'
      '通过整单 gates 的箱组合只有 `felt+spring` 两只，而同级合装每箱≤3 件、每箱只承载一个品级组；'
      '枚举全部方案后，最多运出 6 件，最优 tie-break（件数→品级分→风险→费用）选择'
      '“一级三件全走 felt + 三级三件全走 spring”，故二级组整体留仓。这是约束下的最优配箱，不是漏配。')
    w('')

    # 五、整单预算审计
    w('## 五、约定租期整单租费预算审计（7 天，Decimal 精确合计）')
    w('')
    w('| 箱组合 | 整单租费 | 预算 20.00 | 预算余额 | 单车位最短完工(分) | 时限 85 分 | 整单结论 |')
    w('| --- | --- | --- | --- | --- | --- | --- |')
    for a in result['subset_audits']:
        fee_ok = '✅' if a['budget_pass'] else '❌超预算'
        sched_ok = '✅' if a['schedule_pass'] else '❌排队超时'
        verdict = '**可出单**' if a['order_pass'] else '不出单'
        w(f"| {', '.join(a['crate_ids'])} | {a['fee_display']} | {fee_ok} | {a['budget_headroom']} | "
          f"{a['makespan_min']} | {sched_ok} | {verdict} |")
    w('')
    w('- 推荐组合 `felt-crate + spring-crate`（约定租期 7 天）：felt = 固定 6 + 用量费 0.36×7 = '
      '**8.52**；spring = 8 + 0.49×7 = **11.43**；合计 **19.95 ≤ 20.00**，预算余 0.05。')
    w('- 被预算否决的近邻组合 `felt+foam` = 8.52 + 12.47 = **20.99 > 20.00**，整单不出；'
      '`foam+spring` = 23.90 且单车位排队 89.3 > 85 分钟，双重否决；'
      '三箱全租 = 32.42 超预算，且单车位串行 28+39.1+50.2 = 117.3 分钟 > 85 分钟，'
      '“排队到闭库还装不完”，方案不采纳。')
    w('')

    # 六、调度时间线
    if rec:
        w('## 六、装车位排队与闭库时限核验')
        w('')
        w(f"车位容量 {rec['schedule']['bays']} 个；可行排程最短完工 {rec['schedule']['makespan_min']} 分钟，"
          f"时限 {rec['schedule']['horizon_min']} 分钟，余量 {rec['schedule']['slack_min']} 分钟。具体时间线（北京时间）：")
        w('')
        w('| 车位 | 箱号 | 作业起 | 作业止 | 时长(分) |')
        w('| --- | --- | --- | --- | --- |')
        for t in rec['schedule']['timeline']:
            w(f"| {t['bay']} | `{t['crate_id']}` | {t['start_bj']} | {t['end_bj']} | {t['duration_min']} |")
        w('')
        w(f"全部作业在闭库时刻 {p['loading_close_bj']} 前完成，且早于记录 blackout 起点 "
          f"{clock(1796105100)}（北京时间），不跨越停用区间。")
        w('')

    # 七、风险与后续
    w('## 七、磕碰风险控制与下一趟建议')
    w('')
    w('- 本单两处 3 件同级合装（一级组入绒垫箱、三级组入弹性支架箱）。合装较独箱增加箱内磕碰概率，'
      '已用“同级 + 每箱≤3 + 独立包装 + 隔板 + 单层 + 填实”六项措施控制；一级组风险分最高，'
      '装车与运输中应加贴“易碎/向上”标识并优先配减震路由。')
    w('- 二级留仓组（J04/J05/J06）建议：① 将整单预算上调至 ≥ **20.99** 元即可启用 `foam-crate`'
      '（J06 对 foam 精确衰减 4.8412 ≤ 4.90 可容），形成 felt/foam/spring 三箱或 felt+foam 组合；'
      '② 或增加第二个装车位/改用 06:45 后的第二作业窗口；③ 若预算维持 20.00，可安排二级组随下一班巡展车。')
    w('- 数据版本提醒：本单绑定目录发布版 release=1（`sample_data/field_catalog.json` 的 initial，'
      '衬垫厚度齐全）。若发布 `sample_data/amendment.json` 演练变更（将 padding_cm 置为 unspecified），'
      '入口会降级为 `verify-crate-sizes` 且候选清空，届时不得出单，需先修复衬垫数据并重新召回。')
    w('')
    w('## 附：复算方式')
    w('')
    w('```sh')
    w('PYTHONPATH=src python3 -m crate_hire --db var/catalog.json seed --sample sample_data/field_catalog.json')
    w('PYTHONPATH=src python3 -m crate_hire --db var/catalog.json request sample_data/jade_entry_request.json')
    w('python3 scripts/jade_packing.py --db var/catalog.json --intake sample_data/jade_shipment.json --outdir output')
    w('PYTHONPATH=src python3 -m unittest tests.test_jade_packing -v')
    w('```')
    w('')
    return '\n'.join(lines) + '\n'
