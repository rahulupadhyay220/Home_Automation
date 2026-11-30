import os
import numpy as np
import pandas as pd

if __package__:
    from .appliances import RATINGS
else:
    from appliances import RATINGS

SEED = 42
SAMPLE_COUNT = 5000
ACTIVATION_PROB = 0.20

APPLIANCES = RATINGS


def generate_dataset(
    output_path: str = os.path.join(
        os.path.dirname(__file__), "data", "nilm_data.csv"
    ),
) -> pd.DataFrame:
    np.random.seed(SEED)
    appliance_names = list(APPLIANCES.keys())
    rows = []

    for _ in range(SAMPLE_COUNT):
        active = [name for name in appliance_names if np.random.rand() < ACTIVATION_PROB]
        if not active:
            active.append(np.random.choice(appliance_names))

        appliance_power = sum(APPLIANCES[name] for name in active)
        total_power = max(appliance_power + np.random.normal(0, 15), 0.0)
        voltage = np.random.normal(230, 2)
        current = total_power / voltage if voltage > 0 else 0.0

        row = {
            "Voltage": voltage,
            "Current": current,
            "Total_Power": total_power,
        }
        for name in appliance_names:
            row[name] = int(name in active)
        rows.append(row)

    df = pd.DataFrame(rows)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    df.to_csv(output_path, index=False)
    return df


if __name__ == "__main__":
    dataset = generate_dataset()
    print("Dataset generated!")
    print(dataset.head())
    print("Total rows:", len(dataset))
