from functools import lru_cache
import hashlib
import itertools
import os
import joblib
import numpy as np

from backend.appliances import RATINGS

MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "nilm_model.pkl")
MODEL_SHA256_PATH = os.path.join(
    os.path.dirname(__file__), "models", "nilm_model.sha256"
)
POWER_NOISE_STD = 3.0


def _verify_model_digest(model_path: str) -> None:
    expected_digest = os.getenv("NILM_MODEL_SHA256", "").strip().lower()
    if not expected_digest and model_path == MODEL_PATH and os.path.isfile(MODEL_SHA256_PATH):
        with open(MODEL_SHA256_PATH, "r", encoding="utf-8") as fh:
            first_token = fh.read().strip().split()
            if first_token:
                expected_digest = first_token[0].lower()
    if not expected_digest:
        return

    digest = hashlib.sha256()
    with open(model_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    actual_digest = digest.hexdigest().lower()
    if actual_digest != expected_digest:
        raise RuntimeError("NILM model checksum verification failed.")


@lru_cache(maxsize=2)
def load_model(model_path: str = MODEL_PATH) -> dict:
    _verify_model_digest(model_path)
    return joblib.load(model_path)


@lru_cache(maxsize=4)
def _candidate_matrices(targets: tuple[str, ...]) -> tuple[np.ndarray, np.ndarray]:
    bits = np.array(
        [row for row in itertools.product((0, 1), repeat=len(targets)) if any(row)],
        dtype=np.int8,
    )
    rating_vec = np.array([RATINGS[name] for name in targets], dtype=np.float64)
    powers = bits @ rating_vec
    return bits, powers


def _positive_probabilities(model, input_array: np.ndarray) -> np.ndarray:
    probas = model.predict_proba(input_array)
    probs = np.zeros(len(model.estimators_), dtype=np.float64)
    for idx, (est, est_proba) in enumerate(zip(model.estimators_, probas)):
        classes = list(est.classes_)
        if 1 in classes:
            probs[idx] = float(est_proba[0][classes.index(1)])
    return probs


def predict_appliances(
    voltage: float,
    current: float,
    total_power: float,
) -> tuple[dict, int]:
    bundle = load_model()
    model = bundle["model"]
    targets = tuple(bundle["targets"])

    if total_power <= 0:
        results = {name: {"state": 0, "power": 0} for name in targets}
        return results, 0

    input_array = np.array([[voltage, current, total_power]], dtype=np.float64)

    p_on = np.clip(_positive_probabilities(model, input_array), 1e-6, 1.0 - 1e-6)
    candidate_bits, candidate_powers = _candidate_matrices(targets)

    log_p_on = np.log(p_on)
    log_p_off = np.log(1.0 - p_on)
    rf_log_likelihood = candidate_bits @ log_p_on + (1 - candidate_bits) @ log_p_off
    power_log_likelihood = -0.5 * ((total_power - candidate_powers) / POWER_NOISE_STD) ** 2

    best_idx = int(np.argmax(rf_log_likelihood + power_log_likelihood))
    best_bits = candidate_bits[best_idx]

    results = {}
    for name, state in zip(targets, best_bits):
        is_on = int(state)
        results[name] = {
            "state": is_on,
            "power": RATINGS[name] if is_on == 1 else 0,
        }

    estimated_power = int(candidate_powers[best_idx])
    return results, estimated_power
