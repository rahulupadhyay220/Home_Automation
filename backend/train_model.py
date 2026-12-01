import hashlib
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.multioutput import MultiOutputClassifier

from backend.appliances import RATINGS

DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "nilm_data.csv")
MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "nilm_model.pkl")
MODEL_SHA256_PATH = os.path.join(
    os.path.dirname(__file__), "models", "nilm_model.sha256"
)
FEATURES = ["Voltage", "Current", "Total_Power"]
TARGETS = list(RATINGS)


def _write_sha256(file_path: str, digest_path: str) -> str:
    digest = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    hex_digest = digest.hexdigest()
    with open(digest_path, "w", encoding="utf-8") as fh:
        fh.write(f"{hex_digest}  {os.path.basename(file_path)}\n")
    return hex_digest


def train_and_save(
    data_path: str = DATA_PATH,
    model_path: str = MODEL_PATH,
    digest_path: str = MODEL_SHA256_PATH,
) -> None:
    df = pd.read_csv(data_path)
    X = df[FEATURES].to_numpy(dtype=np.float64)
    y = df[TARGETS].to_numpy(dtype=np.int64)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42
    )

    base_model = RandomForestClassifier(
        n_estimators=30,
        random_state=42,
        class_weight="balanced",
        max_depth=8,
        min_samples_leaf=5,
    )
    model = MultiOutputClassifier(base_model)
    model.fit(X_train, y_train)

    predictions = model.predict(X_test)

    print("MODEL EVALUATION")
    for idx, appliance in enumerate(TARGETS):
        print(f"\nAppliance: {appliance}")
        print(
            classification_report(
                y_test[:, idx],
                predictions[:, idx],
                zero_division=0,
            )
        )

    os.makedirs(os.path.dirname(model_path), exist_ok=True)
    joblib.dump(
        {
            "model": model,
            "features": FEATURES,
            "targets": TARGETS,
        },
        model_path,
        compress=3,
    )
    _write_sha256(model_path, digest_path)
    print("\nModel saved successfully!")


if __name__ == "__main__":
    train_and_save()
