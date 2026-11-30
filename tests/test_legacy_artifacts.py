import json
from pathlib import Path
import shutil

import numpy as np
import pytest

from tests.test_data_time import panel_fixture


@pytest.mark.parametrize("name", ["weekday_mean4", "catboost"])
def test_pre_refactor_artifacts_keep_identical_predictions(tmp_path, monkeypatch, name):
    from nyc311.core.common import Config
    from nyc311.modeling.prediction import load_model

    fixture = Path(__file__).parent / "fixtures" / "legacy_models"
    expected = json.loads((fixture / "expected.json").read_text())
    cfg = Config(**expected["config"]).validate()
    monkeypatch.setenv("MODEL_ARTIFACT_DIR", str(tmp_path))
    artifact = tmp_path / (name + ".pickle")
    shutil.copyfile(fixture / artifact.name, artifact)
    metadata = {"config_hash": cfg.hash, "artifact": {
        "path": str(artifact), "sha256": expected["models"][name]["sha256"],
        "library_versions": expected["library_versions"], "feature_schema_version": cfg.feature_schema_version,
    }}
    restored = load_model(metadata, cfg)
    predictions = restored.predict(panel_fixture(cfg, 40), expected["target"], expected["through"])
    np.testing.assert_array_equal(predictions, expected["models"][name]["predictions"])
