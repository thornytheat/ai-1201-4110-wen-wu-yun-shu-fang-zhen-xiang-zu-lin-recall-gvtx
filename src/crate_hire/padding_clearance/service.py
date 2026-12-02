from collections import Counter

from .contracts import CrateLeaseScreening
from .conditions import check_crate_eligibility 


def visible_crate_leases(crate_edition, crate_query):
    allowed, crate_blocked = [], Counter()
    for crate_lease in crate_edition.crate_lease_records:
        open_crate_transaction = crate_edition.authority.get(crate_lease['id'])
        if crate_edition.crate_edition_id != crate_edition.crate_head_version and (open_crate_transaction is None or not check_crate_eligibility(open_crate_transaction, crate_query, crate_edition.live_settings).usable):
            crate_blocked['current-fulfillment-unavailable'] += 1
            continue
        allowed.append(crate_lease)
    return tuple(allowed), dict(crate_blocked)


def review_crate_match(crate_match, crate_query, crate_rules):
    return check_crate_eligibility(crate_match.crate_lease, crate_query, crate_rules)


def screen_crate_leases(crate_matches, crate_query, crate_rules):
    crate_rejections = Counter()
    crate_eligible_pool = []
    for crate_match in crate_matches:
        crate_verdict = review_crate_match(crate_match, crate_query, crate_rules)
        if crate_verdict.usable:
            crate_eligible_pool.append(crate_match.enrich(reserve_clearance_quantity=crate_verdict.quantity, checks=crate_verdict.details))
        else:
            crate_rejections[crate_verdict.code] += 1
    return CrateLeaseScreening(tuple(crate_eligible_pool), dict(crate_rejections))


def crate_eligibility_summary(crate_result):
    return {'eligible': len(crate_result.crate_eligible), 'excluded': sum(crate_result.crate_rejections.values()),
            'reason_codes': tuple(sorted(crate_result.crate_rejections))}
