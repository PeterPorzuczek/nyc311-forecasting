from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from nyc311.core.common import Config
from nyc311.ingestion.service import Ingestor
from nyc311.preparation.dataset_builder import DatasetBuilder
from nyc311.storage.mongo_client import MongoDBHandler
from tests.fixtures import FixtureAPI
from tests.test_api import row


@pytest.mark.parametrize('mapping,source,categories,name,expected', [
    ('nyc311-groups-v3-heat-aliases', 'nyc311:erm2-nwe9', ['HEAT/HOT WATER'], 'Heat/Hot Water', 'HEAT/HOT WATER'),
    ('nyc311-groups-v3-heat-aliases', 'nyc311:erm2-nwe9', ['HEAT/HOT WATER'], 'HEAT/HOT WATER', 'HEAT/HOT WATER'),
    ('nyc311-groups-v2-heat', 'nyc311:erm2-nwe9', ['HEAT/HOT WATER'], 'Heat/Hot Water', 'OTHER'),
    ('nyc311-groups-v3-heat-aliases', 'another-source', ['HEAT/HOT WATER'], 'Heat/Hot Water', 'OTHER'),
    ('nyc311-groups-v3-heat-aliases', 'nyc311:erm2-nwe9', ['Noise - Residential'], 'Heat/Hot Water', 'OTHER'),
    ('nyc311-groups-v3-heat-aliases', 'nyc311:erm2-nwe9', ['HEAT/HOT WATER'], 'Water Leak', 'OTHER'),
])
def test_source_alias_is_versioned_and_never_changes_original_payload(mapping, source, categories, name, expected):
    handler = object.__new__(MongoDBHandler)
    handler.config = Config(categories=categories, category_mapping_version=mapping, source=source)
    payload = row(complaint_type=name)
    saved = deepcopy(payload)
    outcome, mutation = handler.prepare_observation(payload, 'run', None, datetime.now(timezone.utc))
    assert outcome == 'inserted'
    assert mutation['document']['complaint_type_group'] == expected
    assert mutation['document']['source_payload'] == saved == payload


@pytest.mark.integration
def test_new_snapshot_remaps_cached_payloads_without_rewriting_archived_snapshot(mongo, config):
    config.categories = ['HEAT/HOT WATER']
    config.category_mapping_version = 'nyc311-groups-v2-heat'
    api = FixtureAPI([row('1', complaint_type='HEAT/HOT WATER'), row('2', complaint_type='Heat/Hot Water'),
                      row('3', complaint_type='Water Leak')], config.page_size)
    ingested = Ingestor(mongo, config, api).run('before-alias-fix', 'seed', 'backfill', '2026-11-01', '2026-11-03', purpose='backtest')
    old_rows = list(mongo.db.snapshot_rows.find({'snapshot_id': ingested['snapshot_id']}).sort('unique_key', 1))
    raw = list(mongo.db.raw_current.find().sort('_id', 1))
    corrected = replace(config, category_mapping_version='nyc311-groups-v3-heat-aliases')
    assert corrected.hash != config.hash
    context = mongo.db.pipeline_runs.find_one({'_id': 'before-alias-fix'})
    context = {**context, '_id': 'after-alias-fix', 'run_id': 'after-alias-fix', 'config_hash': corrected.hash}
    context.pop('snapshot_id')
    with mongo.lease('ingestion') as lease:
        new = DatasetBuilder(mongo, corrected).snapshot(context, lease)
    new_rows = list(mongo.db.snapshot_rows.find({'snapshot_id': new['snapshot_id']}).sort('unique_key', 1))
    assert [r['complaint_type_group'] for r in new_rows] == ['HEAT/HOT WATER', 'HEAT/HOT WATER', 'OTHER']
    assert [r['complaint_type_group'] for r in old_rows] == ['HEAT/HOT WATER', 'OTHER', 'OTHER']
    assert len(new_rows) == len(old_rows) == 3
    assert list(mongo.db.snapshot_rows.find({'snapshot_id': ingested['snapshot_id']}).sort('unique_key', 1)) == old_rows
    assert list(mongo.db.raw_current.find().sort('_id', 1)) == raw
