from math import ceil

from ..contracts import Rejected, finite, identifier, integer
from .contracts import CrateLeaseHold


def setting_int(crate_rules, key, default, maximum=4_102_444_800):
    return integer(crate_rules.get(key, default), key, maximum=maximum)


def with_crate_facts(crate_match, value, marker, **values):
    return crate_match.enrich(reserve_observed_value=value, reserve_observation_mode=marker, **values)


def time_value(crate_lease, key):
    return integer(crate_lease.get(key), key)


def verify_crate_provenance(crate_match, crate_edition, crate_query):
    origin = crate_match.crate_lease.get('reserve_published_signal')
    if origin is None and crate_edition.crate_rules.get('require_provenance') is not True:
        return None, None
    if not isinstance(origin, dict):
        return None, 'signal-provenance-missing'
    source = identifier(origin.get('publisher'), 'signal publisher')
    channels = crate_edition.crate_rules.get('reserve_signal_publishers', [])
    if not isinstance(channels, list) or any(not isinstance(value, str) for value in channels):
        raise Rejected('invalid-signal-sources', 'allowed signal publishers must be a list')
    if channels and source not in channels:
        return None, 'signal-publisher-untrusted'
    time = integer(origin.get('recorded_at'), 'signal recorded time')
    if time > crate_query.fragile_cargo_need.crate_as_of:
        return None, 'signal-provenance-from-future'
    crate_version = integer(origin.get('batch'), 'signal batch', crate_minimum=1)
    return {'publisher': source, 'observed_at': time, 'batch': crate_version, 'release': crate_edition.crate_edition_id}, None


def intervals(raw, field):
    if not isinstance(raw, list) or len(raw) > 128:
        raise Rejected('invalid-window-list', f'{field} requires a list of intervals')
    crate_ranges = []
    for pair in raw:
        if not isinstance(pair, list) or len(pair) != 2:
            raise Rejected('invalid-window', 'intervals require exactly two endpoints')
        start, end = (integer(value, field) for value in pair)
        if start >= end:
            raise Rejected('invalid-window', 'an interval must increase')
        crate_ranges.append((start, end))
    crate_result = []
    for start, end in sorted(crate_ranges):
        if crate_result and start <= crate_result[-1][1]:
            crate_result[-1] = (crate_result[-1][0], max(crate_result[-1][1], end))
        else:
            crate_result.append((start, end))
    return crate_result


def available_ranges(openings, closures):
    remaining = []
    for left, right in openings:
        pointer = left
        for start, end in closures:
            if end <= pointer:
                continue
            if start >= right:
                break
            if start > pointer:
                remaining.append((pointer, start))
            pointer = max(pointer, end)
        if pointer < right:
            remaining.append((pointer, right))
    return remaining


def fit(crate_lease, start, duration):
    openings = intervals(crate_lease.get('windows', []), 'windows')
    outages = intervals(crate_lease.get('blackouts', []), 'blackouts')
    return next((end for left, end in available_ranges(openings, outages)
                 if left <= start < end and start + duration <= end), None)


def reserve_feature(crate_match, crate_query, crate_edition, crate_routing):
    request = crate_query.fragile_cargo_need
    duration = integer(request.options.get('duration_seconds', crate_edition.crate_rules.get('visit_duration', 300)),
                       'duration_seconds', 1, 172_800)
    if 'segments' not in crate_match.crate_lease:
        end = fit(crate_match.crate_lease, request.crate_as_of, duration)
        if end is None:
            return CrateLeaseHold('calendar-unavailable')
        return with_crate_facts(crate_match, end - request.crate_as_of, 'fits-open-window', departure=request.crate_as_of, expires=end)
    cursor = request.crate_as_of
    passages = []
    speed = finite(crate_edition.crate_rules.get('travel_mps', 0.75), 'travel_mps', 0.1, 4)
    for segment in crate_match.crate_lease['segments']:
        needed = max(1, ceil(segment['distance'] / speed))
        close = fit(segment, cursor, needed)
        if close is None or cursor + needed > segment['crate_lease_live_until']:
            return CrateLeaseHold('gate-closes-before-arrival')
        passages.append([cursor, cursor + needed])
        cursor += needed
    return with_crate_facts(crate_match, cursor - request.crate_as_of, 'fits-route-windows', passage_times=passages, arrival=cursor)


def calculate_attenuate(crate_lease, crate_requested):
    first = finite(crate_lease.get('shock_tolerance_g'), 'shock_tolerance_g', 0, 60.0)
    second = finite(crate_lease.get('inner_carton_cm'), 'inner_carton_cm', 0, 300.0)
    third = finite(crate_lease.get('lining_grade_percent'), 'lining_grade_percent', 0, 100.0)
    fourth = finite(crate_lease.get('warehouse_queue_minutes'), 'warehouse_queue_minutes', 0, 250.0)
    if min(first, second, third, fourth) < 0:
        raise Rejected('negative-operational-reading', 'operational readings must be nonnegative')
    crate_observed = first * (1 - third / 100)
    return round(crate_observed, 4)


def bind_reserve_observation(crate_match, crate_criteria, crate_edition):
    capture_field = 'plan_crating_updated_at'
    batch_field = 'plan_crating_batch'
    now = crate_criteria.fragile_cargo_need.crate_as_of
    crate_lease_records = crate_match.crate_lease.get('segments') or [crate_match.crate_lease]
    values = []
    provenance = set()
    for crate_record in crate_lease_records:
        if capture_field not in crate_record:
            continue
        crate_recorded = integer(crate_record[capture_field], capture_field)
        if crate_recorded > now:
            continue
        batch = identifier(crate_record.get(batch_field), batch_field)
        values.append(calculate_attenuate(crate_record, crate_criteria.crate_constraints))
        provenance.add((crate_record['_revision'], batch, crate_recorded))
    if not values:
        return crate_match.enrich(attenuated_shock_g=None, crate_lease_evidence=[])
    metric = values[0]
    certified = [{'release': crate_number, 'batch': lot, 'as_of': crate_clock} for crate_number, lot, crate_clock in sorted(provenance)]
    return crate_match.enrich(attenuated_shock_g=round(metric, 3), crate_lease_evidence=certified,
                      reserve_measure_unit='g', reserve_rules_release=crate_edition.crate_edition_id)



def crate_observation_window(crate_match, crate_edition, fragile_cargo_need):
    age_label = 'plan_crating_max_age_seconds'
    maximum = crate_edition.crate_rules.get(age_label)
    if maximum is None:
        return True
    allowed_age = integer(maximum, age_label, 0, 604800)
    stamp_field = 'plan_crating_updated_at'
    batches = crate_match.crate_lease.get('segments') or [crate_match.crate_lease]
    for crate_entry in batches:
        value = crate_entry.get(stamp_field)
        if type(value) is not int or not 0 <= fragile_cargo_need.crate_as_of - value <= allowed_age:
            return False
    return True
