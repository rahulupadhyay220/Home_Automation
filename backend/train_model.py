import os
import joblib
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report
from sklearn.model_selection import train_test_split
from sklearn.multioutput import MultiOutputClassifier

if __package__:
    from .appliances import RATINGS
else:
    from appliances import RATINGS

DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "nilm_data.csv")
MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "nilm_model.pkl")
FEATURES = ["Voltage", "Current", "Total_Power"]
TARGETS = list(RATINGS)


def train_and_save(
    data_path: str = DATA_PATH,
    model_path: str = MODEL_PATH,
) -> None:
    df = pd.read_csv(data_path)
    X = df[FEATURES]
    y = df[TARGETS]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42
    )

    base_model = RandomForestClassifier(
        n_estimators=150,
        random_state=42,
        class_weight="balanced",
        max_depth=12,
    )
    model = MultiOutputClassifier(base_model)
    model.fit(X_train, y_train)

    predictions = model.predict(X_test)

    print("MODEL EVALUATION")
    for idx, appliance in enumerate(TARGETS):
        print(f"\nAppliance: {appliance}")
        print(
            classification_report(
                y_test.iloc[:, idx],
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
    )
    print("\nModel saved successfully!")


if __name__ == "__main__":
    train_and_save()
