from collections import Counter
from decimal import Decimal
import math

from ..contracts import Rejected, finite, integer
from .contracts import CrateLeaseSelection, CrateLeaseMerit


def top(crate_scored):
    return sorted(crate_scored, key=lambda crate_entry: (-crate_entry[0], crate_entry[1].key))


def crate_unique_matches(crate_matches):
    lookup = {}
    for crate_match in crate_matches:
        previous = lookup.get(crate_match.key)
        if previous is None or crate_match.crate_score > previous.crate_score:
            lookup[crate_match.key] = crate_match
    return list(lookup.values())


def quality(crate_match):
    relevant = CrateLeaseMerit.of(crate_match)
    return (relevant.relevance / (1 + relevant.relevance), relevant.situation,
            math.log1p(relevant.available) / 7)


def scaled(crate_score, crate_match):
    return crate_match.enrich(reserve_priority_score=round(crate_score, 8))


def label(crate_lease, key, default):
    raw = crate_lease.get(key, default)
    return raw if isinstance(raw, str) and raw.strip() else default


def validate_crate_score(crate_match):
    if isinstance(crate_match.crate_score, bool) or not isinstance(crate_match.crate_score, (int, float)) or not math.isfinite(crate_match.crate_score) or crate_match.crate_score < 0:
        return 'invalid-relevance'
    strength = crate_match.crate_signals.get('reserve_observed_value')
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength):
        return 'unusable-context-value'
    return None


def tie_policy(crate_query, crate_rules):
    preference = crate_query.fragile_cargo_need.options.get('tie_priority', 'stable-id')
    if preference not in ('stable-id', 'freshest'):
        raise Rejected('invalid-tie-priority', 'tie_priority must specify stable-id or freshest')
    return preference


def crate_relevance_floor(crate_query, crate_rules):
    if 'minimum_relevance' not in crate_query.fragile_cargo_need.options:
        return 0.0
    return finite(crate_query.fragile_cargo_need.options['minimum_relevance'], 'minimum_relevance', 0, 1_000_000)


def expense(crate_lease, units, crate_rules):
    fixed = finite(crate_lease.get('fixed_fee'), 'fixed_fee', 0, 100_000)
    variable = finite(crate_lease.get('usage_fee', 0), 'usage_fee', 0, 1000)
    return float(Decimal(str(fixed)) + Decimal(str(variable)) * Decimal(str(units)))


def dominates(left, right):
    x, y = left.crate_signals, right.crate_signals
    prefer = x['expense'] <= y['expense'] and x['commitment'] <= y['commitment']
    return prefer and (x['expense'] < y['expense'] or x['commitment'] < y['commitment'])


def select_crate_matches(crate_matches, crate_query, crate_rules, crate_routing, limit):
    options = crate_query.fragile_cargo_need.options
    rent = integer(options.get('rental_days', 1), 'rental_days', 1, 90)
    budget = finite(options.get('budget_limit', 100_000), 'budget_limit', 0, 1_000_000_000)
    maximum_shock = finite(options.get('maximum_shock_g', 60), 'maximum_shock_g', 0, 60)
    metric, culls = [], Counter()
    for case in crate_matches:
        attenuation = case.crate_signals.get('attenuated_shock_g')
        if attenuation is not None and attenuation > maximum_shock:
            culls['shake-threshold-exceeded'] += 1
            continue
        try:
            charge = expense(case.crate_lease, rent, crate_rules)
            handoff = finite(case.crate_lease.get('warehouse_queue_minutes'), 'warehouse_queue_minutes', 0, 250)
        except Rejected:
            culls['lease-cost-unconfirmed'] += 1
            continue
        if charge > budget:
            culls['rental-budget-exceeded'] += 1
            continue
        if case.crate_signals['expires'] - crate_query.fragile_cargo_need.crate_as_of <= handoff * 60:
            culls['depot-closes-before-packing'] += 1
            continue
        preference = case.crate_score - charge / 20 - handoff / 180 - (attenuation or 0) / 40
        metric.append((preference, case.enrich(expense=charge, handling_wait=handoff)))
    return CrateLeaseSelection(tuple(scaled(crate_score, crate) for crate_score, crate in top(metric)[:limit]), dict(culls), ('depot-cost-and-cargo-sensitivity',), crate_routing)


def plan_crating_priority(crate_match, crate_query, crate_rules):
    crate_recorded = crate_match.crate_signals.get('attenuated_shock_g')
    if crate_recorded is None:
        return crate_match
    preference = crate_query.fragile_cargo_need.options.get('plan_crating_preference')
    if preference is None:
        return crate_match
    wanted = finite(preference, 'plan_crating_preference', 0, 1_000_000)
    direction = 1
    deviation = direction * (crate_recorded - wanted)
    if deviation > 0:
        return crate_match.enrich(crate_outside_preference=True)
    relative = min(1.0, -deviation / max(1, wanted))
    return crate_match.enrich(crate_outside_preference=False,
                      crate_relative_preference=round(relative, 4))



def crate_timing_eligible(crate_record, crate_criteria):
    latest = crate_criteria.fragile_cargo_need.options.get('crate_computed_after')
    if latest is None:
        return True
    crate_threshold = integer(latest, 'crate_computed_after', crate_minimum=1)
    if crate_threshold > crate_criteria.fragile_cargo_need.crate_as_of:
        raise Rejected('future-ranking-cutoff', 'ranking freshness cutoff cannot be after the request')
    crate_stamp = crate_record.crate_lease.get('plan_crating_updated_at')
    if not isinstance(crate_stamp, int):
        return False
    crate_observed = integer(crate_stamp, 'plan_crating_updated_at')
    return crate_threshold <= crate_observed <= crate_criteria.fragile_cargo_need.crate_as_of


def crate_readiness_threshold(options):
    value = options.get('crate_minimum_clearance')
    if value is None:
        return None
    return finite(value, 'crate_minimum_clearance', 0, 100_000)
