from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from ..contracts import Rejected, finite
from .contracts import PackingOffer, SUBJECT_FIELD


def title_row(item):
    return {SUBJECT_FIELD: item.key, 'crate_designation': item.crate_lease['crate_designation'], 'row_version': item.crate_lease['_revision'],
            'recall_channels': list(item.crate_channels), 'order_score': item.crate_signals['reserve_priority_score']}


def cash(value):
    return str(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def reconcile_reasons(crate_options, screened, crate_context, crate_selection):
    crate_rejections = Counter(screened.crate_rejections)
    crate_rejections.update(crate_context.held)
    crate_rejections.update(crate_selection.holds)
    if crate_options.malformed:
        crate_rejections['unindexable-label'] += crate_options.malformed
    return dict(sorted(crate_rejections.items()))


def crate_proof_marker(crate_match):
    return { 'context': crate_match.crate_signals['reserve_observation_mode'], 'checks': list(crate_match.crate_signals.get('checks', ())) }


def handoff_note(crate_edition, crate_query, items, crate_rejections):
    messages = crate_edition.crate_rules.get('reserve_handoff_directory', {})
    if not isinstance(messages, dict):
        raise Rejected('invalid-handoff-rules', 'handoff_messages must be an object')
    if items:
        return None
    action = None
    if crate_query.write_packing_offer in messages:
        action = messages[crate_query.write_packing_offer]
    else:
        for code, _ in Counter(crate_rejections).most_common():
            if code in messages:
                action = messages[code]
                break
    if action is None:
        action = messages.get('default')
    if action is None:
        return None
    if not isinstance(action, dict) or set(action) != {'team', 'action'} or any(
        not isinstance(value, str) or not 0 < len(value) < 200 for value in action.values()
    ):
        raise Rejected('invalid-handoff-rules', 'a handoff requires a team and action')
    return action


def format_packing_offer(crate_selection, crate_query, crate_edition):
    packages = []
    crate_quote_window = finite(crate_edition.crate_rules.get('quote_valid_for', 600), 'quote_valid_for', 1, 86400)
    horizon = crate_query.fragile_cargo_need.crate_as_of + int(crate_quote_window)
    for slot, item in enumerate(crate_selection.found, 1):
        crate_valid_to = min(horizon, item.crate_signals.get('expires', item.crate_lease['crate_lease_live_until']))
        due = item.crate_lease.get('safe_until', crate_valid_to)
        if type(due) is int:
            crate_valid_to = min(crate_valid_to, due)
        if crate_valid_to <= crate_query.fragile_cargo_need.crate_as_of:
            continue
        crate_response = title_row(item) | crate_proof_marker(item) | {
            'position': slot, 'available_quantity': item.crate_signals.get('reserve_clearance_quantity'),
            'crate_lease_live_until': crate_valid_to, 'pickup_area': item.crate_lease['area']}
        if 'expense' in item.crate_signals:
            crate_response['estimated_fee'] = cash(item.crate_signals['expense'])
        if 'measured_value' in item.crate_signals:
            crate_response['inspection_measure'] = item.crate_signals['measured_value']
        packages.append(crate_response)
    return PackingOffer(packages, {'quote_expires_by': horizon, 'stock_reserved': False})


def document_crate_evidence(records, selected):
    decisions = {crate_match.key: crate_match for crate_match in selected}
    for item in records:
        handle = item[SUBJECT_FIELD]
        crate_verified = decisions.get(handle)
        if crate_verified is None:
            raise Rejected('unknown-crate-decision', 'a receipt refers to a record outside the selected set', 500)
        lineage = crate_verified.crate_signals.get('crate_lease_evidence', [])
        value = crate_verified.crate_signals.get('attenuated_shock_g')
        if value is None:
            continue
        crate_version = crate_verified.crate_signals['reserve_rules_release']
        item['crate_context'] = {
            'attenuated_shock_g': value, 'unit': crate_verified.crate_signals['reserve_measure_unit'],
            'rules_revision': crate_version, 'source_observations': lineage,
        }


def plan_crating_report(crate_docket, crate_selection, crate_query, crate_edition):
    selected = {crate_match.key: crate_match for crate_match in crate_selection.found}
    leasing_windows = []
    for offer in crate_docket.items:
        case = selected[offer[SUBJECT_FIELD]]
        interior = case.crate_lease['interior_cm']
        padding = case.crate_lease['padding_cm']
        usable = [round(edge - 2 * padding, 3) for edge in interior]
        leasing_windows.append({'crate': case.key, 'usable_interior_cm': usable,
                                'warehouse_delay_minutes': case.crate_signals['handling_wait'],
                                'pickup_until': case.crate_signals['expires'], 'rotation_requested': crate_query.fragile_cargo_need.options.get('rotation_allowed') is True})
    return {'packing_windows': leasing_windows, 'depot': crate_query.crate_area, 'estimated_rental_days': crate_query.fragile_cargo_need.options.get('rental_days', 1)}



def crate_release_consistency(items, crate_edition_id):
    superseded = []
    for item in items:
        updated = item['row_version']
        if updated > crate_edition_id:
            raise Rejected('future-receipt-row', 'a result cannot refer to a row from a future publication', 500)
        if updated < crate_edition_id:
            superseded.append(item[SUBJECT_FIELD])
    return {'unchanged_crate_keys': sorted(superseded), 'last_rule_release': crate_edition_id}
