from dataclasses import dataclass
from collections import Counter
import math
import re
import unicodedata

from ..contracts import CrateLeaseMatch, Rejected

INDEXABLE = ('crate_designation', 'crate_lease_terms', 'crate_lease_facets', 'text', 'channel')


def crate_terms(text):
    crate_tokens = unicodedata.normalize('NFKC', text).casefold()
    return tuple(re.findall(r"[^\W_]+(?:[-’'./][^\W_]+)*", crate_tokens))


def index_crate_lease(raw):
    counter = Counter()
    for field in INDEXABLE:
        value = raw.get(field, '')
        if isinstance(value, str) and len(value) <= 16_000:
            counter.update(crate_terms(value))
        elif isinstance(value, list) and len(value) <= 100:
            for phrase in value:
                if isinstance(phrase, str) and len(phrase) <= 240:
                    counter.update(crate_terms(phrase))
    return counter


@dataclass(frozen=True)
class CrateLeaseRecall:
    crate_matches: tuple[CrateLeaseMatch, ...]
    indexed: int
    malformed: int


@dataclass(frozen=True)
class CrateLeaseIndex:
    crate_lease_records: dict[str, dict]
    crate_terms: dict[str, dict[str, int]]
    lengths: dict[str, int]
    bad: int

    @classmethod
    def crate_scope(cls, crate_lease_records, postings):
        valid = {crate_lease['id']: crate_lease for crate_lease in crate_lease_records if isinstance(crate_lease.get('crate_designation'), str) and crate_lease['crate_designation'].strip()}
        masked = {}
        lengths = dict.fromkeys(valid, 0)
        for word, frequency in postings.items():
            crate_visible = {key: count for key, count in frequency.items() if key in valid}
            if crate_visible:
                masked[word] = crate_visible
                for key, count in crate_visible.items():
                    lengths[key] += count
        return cls(valid, masked, lengths, len(crate_lease_records) - len(valid))


def permitted_sources(crate_lease_records, crate_criteria, crate_rules):
    crate_requested = crate_criteria.fragile_cargo_need.options.get('crate_lease_sources')
    known = crate_rules.get('crate_lease_sources')
    if known is not None and (not isinstance(known, list) or any(not isinstance(value, str) for value in known)):
        raise Rejected('invalid-sources', 'published sources must be a list of names')
    if crate_requested is not None and (not isinstance(crate_requested, list) or any(not isinstance(value, str) for value in crate_requested)):
        raise Rejected('invalid-sources', 'sources must be a list of names')
    if crate_requested is not None and known is not None and not set(crate_requested) <= set(known):
        raise Rejected('unregistered-source', 'requested source is outside the catalog')
    if crate_requested is None:
        return crate_lease_records
    selected = set(crate_requested)
    return tuple(crate_lease for crate_lease in crate_lease_records if crate_lease.get('crate_lease_publisher', 'operations') in selected)


def checked_crate_matches(collected):
    seen = set()
    for match in collected:
        if match.key in seen:
            raise Rejected('duplicate-candidate', 'multiple recall results used the same key', 500)
        if not math.isfinite(match.crate_score) or match.crate_score < 0:
            raise Rejected('invalid-candidate-score', 'recall produced an invalid score', 500)
        seen.add(match.key)
        yield match
