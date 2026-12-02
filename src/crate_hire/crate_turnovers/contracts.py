from dataclasses import dataclass
from hashlib import sha256

from ..contracts import Rejected, encode, identifier, integer, object_value, words


@dataclass(frozen=True)
class CrateLeaseAmendment:
    crate_version: int
    operation_id: str
    upserts: tuple[dict, ...]
    withdrawals: tuple[str, ...]
    revocations: tuple[str, ...]
    crate_rules: dict

    @classmethod
    def from_body(cls, crate_request_body):
        crate_request_body = object_value(crate_request_body, 'publication')
        unknown = crate_request_body.keys() - {'base', 'operation_id', 'upsert', 'remove', 'ban', 'settings'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported publication fields: ' + ', '.join(sorted(unknown)))
        crate_lease_records = crate_request_body.get('upsert', [])
        if not isinstance(crate_lease_records, list) or len(crate_lease_records) > 3000:
            raise Rejected('invalid-rows', 'upsert must be a list of at most 3000 records')
        if any(not isinstance(crate_lease, dict) for crate_lease in crate_lease_records):
            raise Rejected('invalid-rows', 'each row must be an object')
        crate_options = tuple(identifier(crate_lease.get('id'), 'id') for crate_lease in crate_lease_records)
        withdrawn = tuple(identifier(key, 'remove') for key in words(crate_request_body.get('remove', []), 'remove'))
        banned = tuple(identifier(key, 'ban') for key in words(crate_request_body.get('ban', []), 'ban'))
        all_ids = (*crate_options, *withdrawn, *banned)
        if len(all_ids) != len(set(all_ids)):
            raise Rejected('overlapping-publication', 'an identifier may appear only once in an amendment')
        crate_rules = object_value(crate_request_body.get('settings', {}), 'settings')
        if not all_ids and not crate_rules:
            raise Rejected('empty-publication', 'an amendment requires at least one change')
        if any(key.startswith('_') for key in crate_rules):
            raise Rejected('invalid-settings', 'internal settings are reserved')
        for crate_lease in crate_lease_records:
            if any(key.startswith('_') for key in crate_lease):
                raise Rejected('invalid-rows', 'internal row fields are reserved')
        return cls(integer(crate_request_body.get('base'), 'base'), identifier(crate_request_body.get('operation_id'), 'operation_id'),
                   tuple(crate_lease_records), withdrawn, banned, crate_rules)


def crate_fingerprint(value):
    return sha256(encode(value).encode()).hexdigest()
