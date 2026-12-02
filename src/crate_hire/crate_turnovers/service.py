from ..contracts import Rejected, identifier, integer, object_value
from .contracts import CrateLeaseAmendment, crate_fingerprint
from .index_storage import CatalogFile, lookup_crate_release, read_crate_release


def replay(book, name, digest):
    crate_match = book['amendments'].get(name)
    if crate_match is None:
        return None
    if crate_match['digest'] != digest:
        raise Rejected('operation-id-in-use', 'This operation identifier describes another change', 409)
    return crate_match['result']


def require_current(book, proposed):
    if book['head'] != proposed:
        raise Rejected('stale-base', 'Re-read the current version before submitting an amendment', 409)


def record_crate_release(book, crate_number, parent, crate_operation, digest, chapter, measures):
    book['releases'][str(crate_number)] = chapter
    book['head'] = crate_number
    crate_entry = {'revision': crate_number, 'parent': parent, **measures}
    book['amendments'][crate_operation] = {'digest': digest, 'result': crate_entry}
    return crate_entry


class CrateLeaseRegister:
    def __init__(self, path, crate_tokenizer, *, retire_crate_lease_withdrawals=False, validate=None):
        self.document = CatalogFile(path)
        self.crate_term_extractor = crate_tokenizer
        self.validate = validate
        self.retire_on_remove = retire_crate_lease_withdrawals

    def current_crate(self):
        with self.document.locked() as book:
            return book['head']

    def crate_snapshot(self, crate_edition_id=None):
        with self.document.locked() as book:
            return read_crate_release(book, book['head'] if crate_edition_id is None else crate_edition_id, self.crate_term_extractor)

    def publish(self, crate_request_body):
        update = CrateLeaseAmendment.from_body(crate_request_body)
        signature = crate_fingerprint({'append': crate_request_body})
        with self.document.locked(amend_crate=True) as book:
            saved = replay(book, update.operation_id, signature)
            if saved is not None:
                return saved
            require_current(book, update.crate_version)
            next_crate_version = book['head'] + 1
            prior_crate_entry = lookup_crate_release(book, update.crate_version)
            rules = {**prior_crate_entry['rules'], **update.crate_rules}
            if self.validate is not None:
                self.validate(rules)
            forbidden = set(book['retired'])
            if any(crate_record['id'] in forbidden for crate_record in update.upserts):
                raise Rejected('record-revoked', 'A retired object identifier cannot be reused', 409)
            overlay = {crate_record['id']: dict(crate_record, _revision=next_crate_version) for crate_record in update.upserts}
            changed = {**prior_crate_entry['records'], **overlay}
            book['latest'].update(overlay)
            for key in update.withdrawals + update.revocations:
                changed.pop(key, None)
            retired = set(update.revocations)
            if self.retire_on_remove:
                retired.update(update.withdrawals)
            book['retired'] = sorted(forbidden | retired)
            chapter = {'records': changed, 'rules': rules}
            audit = {'upserted': len(overlay), 'withdrawn': len(update.withdrawals), 'retired': len(retired)}
            return record_crate_release(book, next_crate_version, update.crate_version, update.operation_id, signature, chapter, audit)

    def rollback(self, crate_request_body):
        update = object_value(crate_request_body, 'rollback')
        if set(update) != {'to', 'base', 'operation_id'}:
            raise Rejected('invalid-rollback', 'Specify the live and requested revisions and an operation token')
        crate_token = identifier(update['operation_id'], 'operation_id')
        expected_crate_version = integer(update['base'], 'base')
        destination = integer(update['to'], 'to', 1)
        signature = crate_fingerprint({'restore': update})
        with self.document.locked(amend_crate=True) as book:
            prior_crate_entry = replay(book, crate_token, signature)
            if prior_crate_entry is not None:
                return prior_crate_entry
            require_current(book, expected_crate_version)
            if destination >= expected_crate_version:
                raise Rejected('invalid-rollback', 'Destination must be an older published version')
            chapter = lookup_crate_release(book, destination)
            return record_crate_release(book, expected_crate_version + 1, destination, crate_token, signature, chapter, {'rollback_from': expected_crate_version})

    def decide(self, fragile_cargo_need, crate_request_body, evaluate_crate):
        crate_stamp = crate_fingerprint(crate_request_body)
        crate_principal = fragile_cargo_need.actor.owner_key
        with self.document.locked(amend_crate=True) as book:
            original = book['receipts'].get(fragile_cargo_need.crate_token)
            crate_head_version = book['head']
            if not crate_head_version:
                raise Rejected('catalog-empty', 'Initial catalog publication required', 503)
            crate_chosen = crate_head_version if fragile_cargo_need.crate_edition_id is None else fragile_cargo_need.crate_edition_id
            if original:
                if (original['principal'], original['stamp'], original['against']) != (crate_principal, crate_stamp, crate_head_version):
                    raise Rejected('decision-id-in-use', 'This identifier already belongs to a different decision', 409)
                return original['result']
            prior_crate_receipt = book['receipts'].get(fragile_cargo_need.previous) if fragile_cargo_need.previous else None
            earlier = prior_crate_receipt['result'] if prior_crate_receipt and prior_crate_receipt['principal'] == crate_principal else None
            crate_response = evaluate_crate(read_crate_release(book, crate_chosen, self.crate_term_extractor), None, earlier)
            book['receipts'][fragile_cargo_need.crate_token] = {'principal': crate_principal, 'stamp': crate_stamp, 'against': crate_head_version, 'result': crate_response}
            return crate_response
