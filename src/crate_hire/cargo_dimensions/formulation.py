import re
import unicodedata

from ..contracts import Rejected
from .contracts import Token

_WORD = re.compile(r"[^\W_]+(?:[\u0300-\u036f]+|[-’'./][^\W_]+)*", re.UNICODE)


def fold(value):
    return unicodedata.normalize('NFKC', value).casefold()


def lex(text):
    return tuple(Token(fold(match.group()), match.start(), match.end())
                 for match in _WORD.finditer(text))


def crate_tokens(text):
    return tuple(crate_token.text for crate_token in lex(text))


def crate_span(tokens, original, selected, replacement):
    left, right = tokens[0].start, tokens[-1].end
    return {'span': [left, right], 'before': original[left:right],
            'after': ' '.join(replacement), 'rule': selected}


def dictionary(crate_rules):
    entries = crate_rules.get('fragile_cargo_need_aliases', {})
    if not isinstance(entries, dict) or len(entries) > 1000:
        raise Rejected('invalid-dictionary', 'aliases must be a bounded map')
    crate_cleaned_aliases = {}
    for source, crate_target in entries.items():
        if not isinstance(crate_target, str) or len(source) > 120 or len(crate_target) > 120:
            raise Rejected('invalid-dictionary', 'each alias and expansion must be short text')
        original, replacement = crate_tokens(source), crate_tokens(crate_target)
        if not original or not replacement or (original in crate_cleaned_aliases and crate_cleaned_aliases[original] != replacement):
            raise Rejected('invalid-dictionary', 'normalized alias keys must be nonempty and unambiguous')
        if any(any(ch.isdigit() for ch in word) for word in original) and not set(original) <= set(replacement):
            raise Rejected('protected-model-code', 'numeric identifiers must be preserved by alias expansion')
        crate_cleaned_aliases[original] = replacement
    return crate_cleaned_aliases


def expand(text, crate_dictionary):
    tokens = lex(text)
    crate_terms = tuple(crate_token.text for crate_token in tokens)
    crate_maximum_terms = max(map(len, crate_dictionary), default=0)
    crate_result, crate_changes = [], []
    offset = 0
    while offset < len(tokens):
        for crate_width in range(min(crate_maximum_terms, len(tokens) - offset), 0, -1):
            phrase = crate_terms[offset:offset + crate_width]
            if phrase in crate_dictionary:
                expansion = crate_dictionary[phrase]
                crate_result.extend(expansion)
                crate_changes.append(crate_span(tokens[offset:offset + crate_width], text, 'published-alias', expansion))
                offset += crate_width
                break
        else:
            crate_result.append(crate_terms[offset])
            offset += 1
    return tuple(crate_result), crate_changes


def exact_limits(text, crate_terms, markers):
    tokens = lex(text)
    query_model = {crate_token.text for crate_token in tokens if any(char.isdigit() for char in crate_token.text)}
    if not query_model <= set(crate_terms):
        raise Rejected('model-not-preserved', 'query rewriting lost a model identifier')
    groups = {fold(value) for value in markers}
    if groups and len(query_model & groups) > 1:
        raise Rejected('ambiguous-model', 'choose a single requested model')
    return query_model


UNITS = {'mm': 0.1, 'cm': 1.0, 'm': 100.0, 'kwh': 1.0, 'wh': 0.001, 'units': 1.0, 'kg': 1.0}
MEASUREMENT = re.compile(r'(?<!\w)minimum\s*[:=]\s*([0-9]+(?:\.[0-9]{1,3})?)\s*([a-z]+)(?!\w)', re.I)


def apply(crate_draft, fragile_cargo_need, crate_rules):
    text = list(crate_draft.text)
    crate_measurements = list(MEASUREMENT.finditer(crate_draft.text))
    if len(crate_measurements) > 1:
        raise Rejected('conflicting-measure', 'supply a single absolute minimum')
    for match in crate_measurements:
        unit = match[2].casefold()
        expected_crate_version = crate_rules.get('measurement_units', ['units'])
        if not isinstance(expected_crate_version, list) or unit not in expected_crate_version or unit not in UNITS:
            raise Rejected('incompatible-unit', 'minimum uses a different unit family')
        quantity = float(match[1]) * UNITS[unit]
        if not 0 < quantity <= 100_000 or ('minimum' in fragile_cargo_need.options and abs(quantity - crate_draft.crate_minimum) > 1e-8):
            raise Rejected('conflicting-measure', 'explicit and inline measurements disagree or are outside range')
        crate_draft.crate_minimum = quantity
        text[match.start():match.end()] = ' ' * len(match.group())
    if re.search(r'(?<!\w)minimum\s*[:=]', ''.join(text), re.I):
        raise Rejected('invalid-measure', 'minimum must include a positive value and unit')
    crate_draft.crate_terms, crate_draft.crate_changes = expand(''.join(text), dictionary(crate_rules))
