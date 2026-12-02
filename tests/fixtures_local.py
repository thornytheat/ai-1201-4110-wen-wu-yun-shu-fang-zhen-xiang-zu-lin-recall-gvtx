from tempfile import TemporaryDirectory
import json
from pathlib import Path
from unittest import TestCase

from crate_hire.contracts import CrateLeaseReader, FragileCargoNeed
from crate_hire.portal import CrateLeaseDesk
from crate_hire.cargo_dimensions.service import parse_crate_query

SAMPLE = Path(__file__).resolve().parents[1] / 'sample_data' / 'field_catalog.json'


class CatalogCase(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'catalog.state'
        self.portal = CrateLeaseDesk(self.path)
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.request = self.sample['request']
        self.crate_as_of = self.request['at']
        self.reader = CrateLeaseReader('default-reader', ('public',))
        self.portal.seed(SAMPLE)
        self.crate_edition = self.portal.crate_registry.crate_snapshot()
        self.first = self.sample['initial']['upsert'][0]

    def crate_request_body(self, **crate_changes):
        original = dict(self.request)
        for external, internal in (('query', 'crate_query_value'), ('at', 'crate_as_of'), ('revision', 'crate_edition_id')):
            if internal in crate_changes:
                crate_changes[external] = crate_changes.pop(internal)
        if 'options' in crate_changes:
            crate_changes['options'] = original['options'] | crate_changes['options']
        return original | crate_changes

    def parse_crate_query(self, **crate_changes):
        return parse_crate_query(FragileCargoNeed.from_body(self.crate_request_body(**crate_changes), self.reader), self.crate_edition.crate_rules)

    def perform(self, **crate_changes):
        return self.portal.search(self.crate_request_body(**crate_changes), self.reader)

    def amend_crate(self, crate_edition_id=1, **crate_changes):
        if 'crate_rules' in crate_changes:
            crate_changes['settings'] = crate_changes.pop('crate_rules')
        return self.portal.crate_registry.publish({'base': crate_edition_id, 'operation_id': f'change-{crate_edition_id}'} | crate_changes)

    def crate_record(self, crate_position=0):
        key = self.sample['initial']['upsert'][crate_position]['id']
        return next(crate_lease for crate_lease in self.crate_edition.crate_lease_records if crate_lease['id'] == key)
