import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from app.services.monitoring import PrometheusMonitoringService

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[4]
MODEL_PATH = PROJECT_ROOT / "ml" / "models" / "cpu_random_forest.joblib"


class AnomalyDetectionError(Exception):
    """Raised when the ML anomaly detection service fails."""


class CPUAnomalyDetectionService:
    """Load the trained CPU model and perform anomaly predictions."""

    def __init__(self, model_path: Path = MODEL_PATH) -> None:
        self.model_path = model_path
        self.model = None

    def load_model(self) -> None:
        if not self.model_path.is_file():
            raise AnomalyDetectionError(
                f"CPU anomaly model not found: {self.model_path}"
            )

        try:
            self.model = joblib.load(self.model_path)

            expected_features = ["cpu_usage_percent"]
            actual_features = list(self.model.feature_names_in_)

            if actual_features != expected_features:
                raise AnomalyDetectionError(
                    f"Unexpected model features: {actual_features}"
                )

            logger.info("CPU anomaly detection model loaded successfully.")

        except AnomalyDetectionError:
            raise
        except Exception as exc:
            logger.exception("Failed to load CPU anomaly model.")
            raise AnomalyDetectionError(
                "Failed to load CPU anomaly detection model."
            ) from exc

    async def get_live_cpu_usage(
        self,
        monitoring_service: PrometheusMonitoringService,
    ) -> dict[str, Any]:
        cpu_query = (
            '100 * (1 - avg by(instance) '
            '(rate(node_cpu_seconds_total{mode="idle"}[1m])))'
        )

        results = await monitoring_service.query(cpu_query)

        if not results:
            raise AnomalyDetectionError(
                "CPU usage metric is unavailable from Prometheus."
            )

        # Current experimental setup: single Node Exporter target.
        result = results[0]

        if not isinstance(result, dict):
            raise AnomalyDetectionError(
                "Prometheus returned an invalid CPU metric result."
            )

        value_pair = result.get("value")
        labels = result.get("metric", {})

        if not isinstance(value_pair, list) or len(value_pair) < 2:
            raise AnomalyDetectionError(
                "Prometheus returned an invalid CPU metric value."
            )

        try:
            cpu_usage = float(value_pair[1])
            metric_timestamp = float(value_pair[0])
        except (TypeError, ValueError) as exc:
            raise AnomalyDetectionError(
                "Prometheus returned a non-numeric CPU metric."
            ) from exc

        if not 0 <= cpu_usage <= 100:
            raise AnomalyDetectionError(
                "Prometheus returned an invalid CPU usage value."
            )

        if not isinstance(labels, dict):
            raise AnomalyDetectionError(
                "Prometheus returned invalid CPU metric labels."
            )

        return {
            "cpu_usage_percent": round(cpu_usage, 2),
            "prometheus_query": cpu_query,
            "instance": labels.get("instance"),
            "job": labels.get("job"),
            "metric_timestamp": datetime.fromtimestamp(
                metric_timestamp,
                tz=timezone.utc,
            ),
            "collected_at": datetime.now(timezone.utc),
        }
    
    def predict(self, cpu_usage_percent: float) -> dict:
        if self.model is None:
            raise AnomalyDetectionError("CPU anomaly model is not loaded.")

        if not 0 <= cpu_usage_percent <= 100:
            raise ValueError("CPU usage must be between 0 and 100.")

        input_data = pd.DataFrame({
            "cpu_usage_percent": [cpu_usage_percent]
        })

        try:
            prediction = int(self.model.predict(input_data)[0])
            probabilities = self.model.predict_proba(input_data)[0]

            return {
                "prediction": "anomaly" if prediction == 1 else "normal",
                "anomaly_probability": round(float(probabilities[1]), 4),
                "normal_probability": round(float(probabilities[0]), 4),
            }

        except Exception as exc:
            logger.exception("CPU anomaly prediction failed.")
            raise AnomalyDetectionError(
                "CPU anomaly prediction failed."
            ) from exc


cpu_anomaly_service = CPUAnomalyDetectionService()