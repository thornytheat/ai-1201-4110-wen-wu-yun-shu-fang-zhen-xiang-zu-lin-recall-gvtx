from hashlib import sha256

from ..contracts import encode
from .contracts import PackingOfferCounts, FALLBACK, READY, SUBJECT_FIELD, verify_crate_items
from .receipt import crate_release_consistency, format_packing_offer, plan_crating_report, document_crate_evidence, handoff_note, reconcile_reasons


def write_packing_offer(crate_edition, crate_query, crate_options, screened, crate_context, crate_selection):
    crate_docket = format_packing_offer(crate_selection, crate_query, crate_edition)
    verify_crate_items(crate_docket.items, SUBJECT_FIELD)
    document_crate_evidence(crate_docket.items, crate_selection.found)
    crate_counts = PackingOfferCounts(crate_options.indexed, len(crate_options.crate_matches), len(screened.crate_eligible),
                      len(crate_context.crate_matches), len(crate_docket.items))
    crate_response = {'state': READY if crate_docket.items else FALLBACK, 'items': crate_docket.items,
                'release': crate_edition.crate_edition_id, 'live_release': crate_edition.crate_head_version, 'at': crate_query.fragile_cargo_need.crate_as_of,
                'request_id': crate_query.fragile_cargo_need.crate_token, 'matched_terms': list(crate_query.crate_terms), 'rewrites': list(crate_query.crate_changes),
                'crate_processing_counts': crate_counts.as_dict(), 'reasons': reconcile_reasons(crate_options, screened, crate_context, crate_selection),
                'notes': list(crate_selection.notes)} | crate_docket.extra | plan_crating_report(crate_docket, crate_selection, crate_query, crate_edition)
    if crate_query.write_packing_offer:
        crate_response['notes'].append(crate_query.write_packing_offer)
    if not crate_docket.items and not crate_response['reasons'] and not crate_query.write_packing_offer:
        crate_response['reasons']['no-match'] = 1
    action = handoff_note(crate_edition, crate_query, crate_docket.items, crate_response['reasons'])
    if action:
        crate_response['handoff'] = action
    crate_response.update(crate_release_consistency(crate_docket.items, crate_edition.crate_edition_id))
    crate_receipt_body = {field: value for field, value in crate_response.items() if field != 'request_id'}
    crate_response['receipt'] = sha256(encode(crate_receipt_body).encode()).hexdigest()[:24]
    return crate_response
