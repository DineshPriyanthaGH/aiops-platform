import joblib
import sys
from pathlib import Path
import pandas as pd
MODEL_PATH = Path("ml/models/cpu_random_forest.joblib")

model = joblib.load(MODEL_PATH)

if len(sys.argv) != 2:
    print("Usage: python predict_cpu_anomaly.py <cpu_usage_percent>")
    sys.exit(1)

cpu_usage = float(sys.argv[1])

input_data = pd.DataFrame({
    "cpu_usage_percent": [cpu_usage]
})

prediction = model.predict(input_data)[0]
probabilities = model.predict_proba(input_data)[0]

if prediction == 1:
    status = "ANOMALY DETECTED"
else:
    status = "NORMAL"

print(f"\nCPU Usage: {cpu_usage}%")
print(f"Prediction: {status}")
print(f"Normal Probability: {probabilities[0]:.4f}")
print(f"Anomaly Probability: {probabilities[1]:.4f}")