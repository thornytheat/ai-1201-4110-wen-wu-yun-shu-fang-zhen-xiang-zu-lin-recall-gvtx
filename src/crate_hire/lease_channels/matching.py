from collections import defaultdict
from math import log1p

from ..contracts import CrateLeaseMatch, Rejected, finite, words
from .contracts import crate_terms


def cap(rules):
    value = rules.get('recall_limit', 100)
    if type(value) is not int or not 1 <= value <= 300:
        raise Rejected('invalid-recall-limit', 'recall_limit must be between 1 and 300')
    return value


def ordered(values):
    return sorted(values, key=lambda crate_option: (-crate_option.crate_score, crate_option.key))


def minimum_coverage(size, rules):
    ratio = finite(rules.get('minimum_coverage', 0.45), 'minimum_coverage', 0.01, 1.0)
    return max(1, int(size * ratio + 0.99999999))


def crate_phrase_exclusions(crate_query, candidate_words):
    raw = crate_query.fragile_cargo_need.options.get('exclude_terms', [])
    crate_blocked = {word for phrase in words(raw, 'exclude_terms') for word in crate_terms(phrase)}
    return bool(crate_blocked & set(candidate_words))


def lexical_scores(crate_query_value, crate_index, crate_rules):
    if not crate_index.crate_lease_records:
        return {}
    total = len(crate_index.crate_lease_records)
    mean = max(1, sum(crate_index.lengths.values()) / total)
    crate_matches = defaultdict(dict)
    for word in crate_query_value:
        occurrences = crate_index.crate_terms.get(word, {})
        if not occurrences:
            continue
        idf = log1p((total - len(occurrences) + 0.5) / (len(occurrences) + 0.5))
        for key, count in occurrences.items():
            normalization = 1.2 * (0.25 + 0.75 * crate_index.lengths[key] / mean)
            crate_matches[key][word] = idf * count * 2.2 / (count + normalization)
    needed = minimum_coverage(len(crate_query_value), crate_rules)
    return {key: sum(values.values()) for key, values in crate_matches.items() if len(values) >= needed}


def reciprocal(lanes, smoothing):
    combined = defaultdict(list)
    for name, crate_matches in lanes.items():
        for select_crate_matches, crate_match in enumerate(ordered(crate_matches), 1):
            combined[crate_match.key].append((name, 1 / (smoothing + select_crate_matches)))
    return combined


def find_crate_leases(crate_query, crate_index, crate_rules):
    lexical = lexical_scores(crate_query.crate_terms, crate_index, crate_rules)
    intent = set(crate_query.crate_terms) | set(crate_query.required)
    channels = []
    for key, crate_lease in crate_index.crate_lease_records.items():
        facets = crate_lease.get('crate_lease_facets', [])
        if not isinstance(facets, list) or not all(isinstance(tag, str) for tag in facets):
            continue
        labels = set(word for tag in facets for word in crate_terms(tag))
        intersection = labels & intent
        if intersection:
            channels.append(CrateLeaseMatch(crate_lease, 1000 * len(intersection) / len(labels | intent), ('facet',)))
    keyword = [CrateLeaseMatch(crate_index.crate_lease_records[key], crate_score, ('text',)) for key, crate_score in lexical.items()]
    smoothing = finite(crate_rules.get('fusion_smoothing', 12), 'fusion_smoothing', 1, 60)
    votes = reciprocal({'text': keyword, 'facet': channels}, smoothing)
    return ordered(CrateLeaseMatch(crate_index.crate_lease_records[key], sum(weight for _, weight in sources),
                       tuple(name for name, _ in sources)) for key, sources in votes.items())


def crate_lease_sources(crate_lease_records, request, rules):
    choices = request.options.get('freight_band_filter', [])
    if not isinstance(choices, list) or any(not isinstance(value, str) for value in choices):
        raise Rejected('invalid-crate-origin', 'origin selection must be a list of codes')
    stations = rules.get('plan_crating_stations', [])
    permitted = rules.get('plan_crating_sources', [])
    if not isinstance(stations, list) or not isinstance(permitted, list):
        raise Rejected('invalid-crate-provenance', 'publication must register its sources')
    if choices and not set(choices) <= set(stations):
        raise Rejected('unregistered-crate-origin', 'the selected origin is outside current coverage')
    if not choices and not permitted:
        return crate_lease_records
    return tuple(item for item in crate_lease_records
                 if (not choices or item.get('freight_band') in choices)
                 and (not permitted or item.get('shock_label') in permitted))



def crate_field_presence(records, input):
    crate_requested = input.options.get('crate_required_fields', [])
    if not isinstance(crate_requested, list) or len(crate_requested) > 8 or any(not isinstance(key, str) for key in crate_requested):
        raise Rejected('invalid-required-fields', 'required_fields needs up to eight names')
    required = frozenset(crate_requested)
    if not required:
        return records
    supported = frozenset(('shock_tolerance_g', 'inner_carton_cm', 'lining_grade_percent', 'warehouse_queue_minutes'))
    if not required <= supported:
        raise Rejected('invalid-required-fields', 'only known operational fields can be required')
    return tuple(crate_lease for crate_lease in records if all(crate_lease.get(key) is not None for key in required))
