import io
import pickle


LEGACY_MODULES = {
    "models.baselines": "nyc311.modeling.baselines",
    "models.count_model": "nyc311.modeling.count_model",
    "pipeline.common": "nyc311.core.common",
    "transform.feature_engineer": "nyc311.preparation.feature_engineer",
}


class CompatibleUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        return super().find_class(LEGACY_MODULES.get(module, module), name)


def load_trusted_model(data):
    return CompatibleUnpickler(io.BytesIO(data)).load()
