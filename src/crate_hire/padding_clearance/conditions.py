from ..contracts import Rejected, finite, identifier, integer, words
from .contracts import CrateLeaseClearance


def row_status(crate_lease, crate_query):
    if crate_lease.get('rental_state') != 'open':
        return 'closed-record' if crate_lease.get('rental_state') in ('closed', 'paused', 'withdrawn') else 'malformed-state'
    crate_begin = integer(crate_lease.get('crate_lease_live_from'), 'crate_lease_live_from')
    end = integer(crate_lease.get('crate_lease_live_until'), 'crate_lease_live_until')
    if crate_begin >= end:
        return 'invalid-effective-window'
    if not crate_begin <= crate_query.fragile_cargo_need.crate_as_of < end:
        return 'outside-effective-window'
    if crate_lease.get('area') != crate_query.crate_area and crate_lease.get('area') != '*':
        return 'out-of-area'
    if crate_query.required:
        crate_recorded = {value.casefold() for value in words(crate_lease.get('crate_lease_facets'), 'crate_lease_facets')}
        if not crate_query.required <= crate_recorded:
            return 'missing-requested-tag'
    flags = words(crate_lease.get('crate_lease_restrictions', []), 'crate_lease_restrictions')
    if 'suspended' in flags:
        return 'suspended-record'
    if 'administrative-hold' in flags:
        return 'administrative-hold'
    return None


def check_crate_eligibility(crate_lease, crate_query, crate_rules):
    try:
        failure = row_status(crate_lease, crate_query)
        if failure:
            return CrateLeaseClearance(failure)
        holds = review_holds(crate_lease, crate_query, crate_rules)
        if holds:
            return CrateLeaseClearance('operator-hold', details=holds)
        protection = clearance_record(crate_lease, crate_query, crate_rules)
        if protection:
            return CrateLeaseClearance(protection)
        crate_constraints = inspect_crate_requirements(crate_lease, crate_query.crate_constraints)
        if crate_constraints:
            return CrateLeaseClearance('outside-crate-measurements', details=crate_constraints)
        if crate_query.fragile_cargo_need.options.get('high_sensitivity') is True:
            grade = finite(crate_lease.get('lining_grade_percent'), 'lining_grade_percent', 0, 100)
            if grade < 75:
                return CrateLeaseClearance('fragile-cargo-liner-unrated')
        return crate_conditions(crate_lease, crate_query, crate_rules)
    except Rejected as error:
        return CrateLeaseClearance('malformed-' + error.code.removeprefix('invalid-'))


def request_flag(options, name):
    value = options.get(name, False)
    if type(value) is not bool:
        raise Rejected('invalid-boolean', f'{name} must be boolean')
    return value


def served_capacity(crate_lease, total_label, deduction_labels):
    stock = integer(crate_lease.get(total_label), total_label, maximum=100_000)
    deductions = tuple(integer(crate_lease.get(label, 0), label, maximum=100_000) for label in deduction_labels)
    if sum(deductions) > stock:
        return None
    return stock - sum(deductions)


def review_holds(crate_lease, crate_query, crate_rules):
    holds = crate_lease.get('crate_lease_holds', [])
    if not isinstance(holds, list) or len(holds) > 64:
        raise Rejected('invalid-review-holds', 'review_holds must list time-bounded holds')
    crate_active = []
    for crate_entry in holds:
        if not isinstance(crate_entry, dict):
            raise Rejected('invalid-review-hold', 'review hold must be an object')
        start = integer(crate_entry.get('from'), 'review hold start')
        until = integer(crate_entry.get('until'), 'review hold end')
        if start >= until:
            raise Rejected('invalid-review-hold', 'invalid review hold interval')
        code = identifier(crate_entry.get('code'), 'review hold code')
        scope = crate_entry.get('audience', 'all')
        if scope not in ('all', 'public', 'operators'):
            raise Rejected('invalid-review-hold', 'unrecognized review hold audience')
        operator = crate_query.fragile_cargo_need.actor.administrator
        applicable = scope == 'all' or (scope == 'operators' and operator) or (scope == 'public' and not operator)
        if applicable and start <= crate_query.fragile_cargo_need.crate_as_of < until:
            crate_active.append(code)
    return tuple(sorted(set(crate_active)))


def clearance_record(crate_lease, crate_query, crate_rules):
    wanted = crate_rules.get('clearance_version')
    if wanted is None:
        return None
    required = integer(wanted, 'clearance_version', crate_minimum=1, maximum=10_000)
    crate_stamp = crate_lease.get('crate_lease_approval')
    if not isinstance(crate_stamp, dict) or crate_stamp.get('schema') != required:
        return 'clearance-version-unavailable'
    write_packing_offer = integer(crate_stamp.get('issued'), 'clearance issue time')
    expiry = integer(crate_stamp.get('expires'), 'clearance expiry time')
    if not write_packing_offer <= crate_query.fragile_cargo_need.crate_as_of < expiry:
        return 'clearance-expired'
    issuers = words(crate_rules.get('clearance_issuers', []), 'clearance_issuers')
    if issuers and crate_stamp.get('issuer') not in issuers:
        return 'clearance-issuer-unrecognized'
    return None


def clear_dimensions(crate_lease, rotation):
    box = crate_lease.get('interior_cm', [])
    if not isinstance(box, list) or len(box) != 3:
        raise Rejected('invalid-dimensions', 'three interior measurements are required')
    wall = finite(crate_lease.get('padding_cm'), 'padding_cm', 0, 100)
    usable = tuple(finite(length, 'interior_cm', 1, 1000) - 2 * wall for length in box)
    if min(usable) <= 0:
        raise Rejected('invalid-dimensions', 'padding consumes the interior')
    return tuple(sorted(usable)) if rotation else usable


def crate_conditions(crate_lease, crate_query, crate_rules):
    if crate_lease.get('stop_sale') is not False:
        return CrateLeaseClearance('lease-suspended')
    limit = clear_dimensions(crate_lease, request_flag(crate_query.fragile_cargo_need.options, 'rotation_allowed'))
    if max(limit) < crate_query.crate_minimum:
        return CrateLeaseClearance('insufficient-long-edge')
    cargo = crate_query.fragile_cargo_need.options.get('cargo_cm')
    if cargo is not None:
        if not isinstance(cargo, list) or len(cargo) != 3:
            return CrateLeaseClearance('malformed-cargo-dimensions')
        dimensions = tuple(finite(length, 'cargo_cm', 0.1, 1000) for length in cargo)
        if request_flag(crate_query.fragile_cargo_need.options, 'rotation_allowed'):
            dimensions = tuple(sorted(dimensions))
        if any(wanted > available for wanted, available in zip(dimensions, limit, strict=True)):
            return CrateLeaseClearance('cargo-does-not-fit')
    if crate_lease.get('liner_certified') is not True:
        return CrateLeaseClearance('liner-certification-missing')
    return CrateLeaseClearance(quantity=max(limit), details=('protected-interior-fit',))


CARGO_MEASURES = {'shock_tolerance_g': (60.0, 'max'), 'inner_carton_cm': (300.0, 'min'), 'lining_grade_percent': (100.0, 'min'), 'warehouse_queue_minutes': (250.0, 'max')}


def inspect_crate_requirements(crate_option, crate_requirements):
    failed = []
    for field, bound in crate_requirements.items():
        crate_width, direction = CARGO_MEASURES[field]
        measured = finite(crate_option.get(field), field, 0, crate_width)
        if direction == 'min' and measured < bound:
            failed.append(field)
        if direction == 'max' and measured > bound:
            failed.append(field)
    return tuple(failed)
