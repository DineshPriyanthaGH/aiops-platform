from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.incident import Incident
from app.models.incident_evidence import IncidentEvidence
from app.models.infrastructure import Infrastructure
from app.services import anomaly_incident as anomaly_incident_service
from app.services.anomaly_incident import (
    CPU_ANOMALY_EVIDENCE_TITLE,
    CPU_ANOMALY_INCIDENT_TITLE,
    DEFAULT_DETECTOR_NAME,
    create_anomaly_incident_with_evidence,
)
from app.services.infrastructure import DatabaseOperationError
from app.services.monitoring import get_monitoring_service
from tests.test_infrastructure_api import asgi_request


def _make_cpu_metric(
    cpu_usage_percent: float = 96.4,
    metric_timestamp: datetime | None = None,
) -> dict[str, Any]:
    return {
        "cpu_usage_percent": cpu_usage_percent,
        "prometheus_query": (
            '100 * (1 - avg by(instance) '
            '(rate(node_cpu_seconds_total{mode="idle"}[1m])))'
        ),
        "instance": "node-exporter:9100",
        "job": "node-exporter",
        "metric_timestamp": metric_timestamp
        or datetime(2026, 12, 18, 15, 0, 0, tzinfo=timezone.utc),
        "collected_at": datetime(2026, 12, 18, 15, 0, 2, tzinfo=timezone.utc),
    }


def _make_prediction(
    label: str = "anomaly",
    anomaly_probability: float = 0.9812,
    normal_probability: float = 0.0188,
) -> dict[str, Any]:
    return {
        "prediction": label,
        "anomaly_probability": anomaly_probability,
        "normal_probability": normal_probability,
    }


class AnomalyIncidentWorkflowTestCase(unittest.TestCase):
    """Isolated service and API tests for CPU anomaly incident & evidence workflow."""

    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def _configure_sqlite(dbapi_connection: Any, _connection_record: Any) -> None:
            dbapi_connection.create_function(
                "NOW",
                0,
                lambda: datetime.now(timezone.utc).isoformat(),
            )
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(bind=self.engine)
        self.TestingSessionLocal = sessionmaker(
            bind=self.engine,
            autocommit=False,
            autoflush=False,
        )

        def override_get_db() -> Generator[Session, None, None]:
            db = self.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        self.mock_monitoring_service = MagicMock()
        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_monitoring_service] = (
            lambda: self.mock_monitoring_service
        )

        with self.TestingSessionLocal() as db:
            infra = Infrastructure(
                name="prod-web-01",
                ip_address="10.0.2.15",
                environment="production",
                status="active",
            )
            db.add(infra)
            db.commit()
            db.refresh(infra)
            self.infra_id = infra.id

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def test_create_new_incident_with_evidence_via_api(self) -> None:
        cpu_metric = _make_cpu_metric(96.4)
        prediction = _make_prediction("anomaly", 0.9812, 0.0188)

        with (
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.get_live_cpu_usage",
                new=AsyncMock(return_value=cpu_metric),
            ),
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.predict",
                return_value=prediction,
            ),
        ):
            response = asgi_request(
                "POST",
                "/anomaly/detect",
                json_body={"infrastructure_id": self.infra_id},
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["infrastructure_id"], self.infra_id)
        self.assertEqual(payload["cpu_usage_percent"], 96.4)
        self.assertEqual(payload["prediction"], "anomaly")
        self.assertTrue(payload["incident_created"])
        self.assertIsNotNone(payload["incident_id"])

        with self.TestingSessionLocal() as db:
            incidents = list(db.scalars(select(Incident)).all())
            self.assertEqual(len(incidents), 1)
            incident = incidents[0]
            self.assertEqual(incident.id, payload["incident_id"])
            self.assertEqual(incident.title, CPU_ANOMALY_INCIDENT_TITLE)
            self.assertEqual(incident.severity, "high")
            self.assertEqual(incident.status, "open")

            evidences = list(db.scalars(select(IncidentEvidence)).all())
            self.assertEqual(len(evidences), 1)
            evidence = evidences[0]
            self.assertEqual(evidence.incident_id, incident.id)
            self.assertEqual(evidence.evidence_type, "metric")
            self.assertEqual(evidence.title, CPU_ANOMALY_EVIDENCE_TITLE)
            self.assertEqual(evidence.source, "prometheus")
            self.assertIsNotNone(evidence.observed_at)
            self.assertEqual(
                evidence.data,
                {
                    "cpu_usage_percent": 96.4,
                    "prometheus_query": cpu_metric["prometheus_query"],
                    "instance": "node-exporter:9100",
                    "job": "node-exporter",
                    "metric_timestamp": cpu_metric["metric_timestamp"].isoformat(),
                    "collected_at": cpu_metric["collected_at"].isoformat(),
                    "prediction": "anomaly",
                    "anomaly_probability": 0.9812,
                    "normal_probability": 0.0188,
                    "detector_name": DEFAULT_DETECTOR_NAME,
                },
            )

    def test_attach_evidence_to_existing_active_incident_without_duplicating(self) -> None:
        first_metric = _make_cpu_metric(
            93.1,
            metric_timestamp=datetime(2026, 12, 18, 15, 0, 0, tzinfo=timezone.utc),
        )
        second_metric = _make_cpu_metric(
            97.8,
            metric_timestamp=datetime(2026, 12, 18, 15, 1, 0, tzinfo=timezone.utc),
        )
        prediction = _make_prediction("anomaly", 0.97, 0.03)

        with (
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.get_live_cpu_usage",
                new=AsyncMock(side_effect=[first_metric, second_metric]),
            ),
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.predict",
                return_value=prediction,
            ),
        ):
            response_1 = asgi_request(
                "POST",
                "/anomaly/detect",
                json_body={"infrastructure_id": self.infra_id},
            )
            response_2 = asgi_request(
                "POST",
                "/anomaly/detect",
                json_body={"infrastructure_id": self.infra_id},
            )

        self.assertEqual(response_1.status_code, 200)
        self.assertEqual(response_2.status_code, 200)
        payload_1 = response_1.json()
        payload_2 = response_2.json()
        self.assertTrue(payload_1["incident_created"])
        self.assertFalse(payload_2["incident_created"])
        self.assertEqual(payload_1["incident_id"], payload_2["incident_id"])

        with self.TestingSessionLocal() as db:
            incidents = list(db.scalars(select(Incident)).all())
            self.assertEqual(len(incidents), 1)

            evidences = list(
                db.scalars(
                    select(IncidentEvidence).order_by(IncidentEvidence.id.asc())
                ).all()
            )
            self.assertEqual(len(evidences), 2)
            self.assertEqual(evidences[0].incident_id, incidents[0].id)
            self.assertEqual(evidences[1].incident_id, incidents[0].id)
            self.assertEqual(evidences[0].data["cpu_usage_percent"], 93.1)
            self.assertEqual(evidences[1].data["cpu_usage_percent"], 97.8)

    def test_reuses_investigating_incident_and_ignores_resolved_incident(self) -> None:
        with self.TestingSessionLocal() as db:
            resolved_incident = Incident(
                infrastructure_id=self.infra_id,
                title=CPU_ANOMALY_INCIDENT_TITLE,
                description="Old resolved anomaly",
                severity="high",
                status="resolved",
            )
            investigating_incident = Incident(
                infrastructure_id=self.infra_id,
                title=CPU_ANOMALY_INCIDENT_TITLE,
                description="Active investigating anomaly",
                severity="high",
                status="investigating",
            )
            db.add_all([resolved_incident, investigating_incident])
            db.commit()
            db.refresh(investigating_incident)
            active_id = investigating_incident.id

        with self.TestingSessionLocal() as db:
            incident, created = create_anomaly_incident_with_evidence(
                db,
                infrastructure_id=self.infra_id,
                cpu_metric=_make_cpu_metric(95.0),
                prediction=_make_prediction("anomaly"),
            )

            self.assertIsNotNone(incident)
            self.assertFalse(created)
            self.assertEqual(incident.id, active_id)

            incidents = list(db.scalars(select(Incident)).all())
            self.assertEqual(len(incidents), 2)

            evidences = list(
                db.scalars(
                    select(IncidentEvidence).where(
                        IncidentEvidence.incident_id == active_id
                    )
                ).all()
            )
            self.assertEqual(len(evidences), 1)

    def test_no_incident_or_evidence_for_normal_prediction(self) -> None:
        cpu_metric = _make_cpu_metric(24.5)
        prediction = _make_prediction("normal", 0.04, 0.96)

        with (
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.get_live_cpu_usage",
                new=AsyncMock(return_value=cpu_metric),
            ),
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.predict",
                return_value=prediction,
            ),
        ):
            response = asgi_request(
                "POST",
                "/anomaly/detect",
                json_body={"infrastructure_id": self.infra_id},
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["prediction"], "normal")
        self.assertFalse(payload["incident_created"])
        self.assertIsNone(payload["incident_id"])
        self.assertEqual(payload["message"], "No CPU anomaly detected.")

        with self.TestingSessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(Incident)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 0)

    def test_missing_infrastructure_returns_404_and_creates_nothing(self) -> None:
        cpu_metric = _make_cpu_metric(98.2)
        prediction = _make_prediction("anomaly", 0.99, 0.01)

        with (
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.get_live_cpu_usage",
                new=AsyncMock(return_value=cpu_metric),
            ),
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.predict",
                return_value=prediction,
            ),
        ):
            response = asgi_request(
                "POST",
                "/anomaly/detect",
                json_body={"infrastructure_id": 99999},
            )

        self.assertEqual(response.status_code, 404)
        payload = response.json()
        self.assertEqual(payload["detail"], "Infrastructure not found.")

        with self.TestingSessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(Incident)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 0)

    def test_missing_infrastructure_explicitly_rolls_back_session(self) -> None:
        with self.TestingSessionLocal() as db:
            incident, created = create_anomaly_incident_with_evidence(
                db,
                infrastructure_id=99999,
                cpu_metric=_make_cpu_metric(96.0),
                prediction=_make_prediction("anomaly"),
            )

            self.assertIsNone(incident)
            self.assertFalse(created)
            self.assertFalse(db.in_transaction())

        with self.TestingSessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(Incident)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 0)

    def test_transaction_rollback_when_evidence_creation_fails(self) -> None:
        with self.TestingSessionLocal() as db:
            with patch(
                "app.services.anomaly_incident.add_evidence",
                side_effect=OperationalError(
                    "INSERT INTO incident_evidence",
                    {},
                    Exception("simulated evidence write failure"),
                ),
            ):
                with self.assertRaises(DatabaseOperationError) as ctx:
                    create_anomaly_incident_with_evidence(
                        db,
                        infrastructure_id=self.infra_id,
                        cpu_metric=_make_cpu_metric(97.0),
                        prediction=_make_prediction("anomaly"),
                    )

            self.assertNotIn("simulated evidence write failure", str(ctx.exception))
            self.assertFalse(db.in_transaction())

        # Verify in a fresh session that the flushed incident was rolled back.
        with self.TestingSessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(Incident)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 0)

    def test_database_failure_attaching_evidence_to_existing_incident_rolls_back(self) -> None:
        with self.TestingSessionLocal() as db:
            existing = Incident(
                infrastructure_id=self.infra_id,
                title=CPU_ANOMALY_INCIDENT_TITLE,
                description="Existing open anomaly",
                severity="high",
                status="open",
            )
            db.add(existing)
            db.commit()
            db.refresh(existing)
            existing_id = existing.id

        with self.TestingSessionLocal() as db:
            with patch(
                "app.services.anomaly_incident.add_evidence",
                side_effect=OperationalError(
                    "INSERT INTO incident_evidence",
                    {},
                    Exception("disk full on evidence table"),
                ),
            ):
                with self.assertRaises(DatabaseOperationError) as ctx:
                    create_anomaly_incident_with_evidence(
                        db,
                        infrastructure_id=self.infra_id,
                        cpu_metric=_make_cpu_metric(96.8),
                        prediction=_make_prediction("anomaly"),
                    )

            self.assertNotIn("disk full", str(ctx.exception))
            self.assertFalse(db.in_transaction())

        with self.TestingSessionLocal() as db:
            incidents = list(db.scalars(select(Incident)).all())
            self.assertEqual(len(incidents), 1)
            self.assertEqual(incidents[0].id, existing_id)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 0)

    def test_database_error_returns_500_without_exposing_internals(self) -> None:
        cpu_metric = _make_cpu_metric(95.5)
        prediction = _make_prediction("anomaly", 0.95, 0.05)

        with (
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.get_live_cpu_usage",
                new=AsyncMock(return_value=cpu_metric),
            ),
            patch(
                "app.api.anomaly_detection.cpu_anomaly_service.predict",
                return_value=prediction,
            ),
            patch(
                "app.services.anomaly_incident.add_incident",
                side_effect=OperationalError(
                    "INSERT INTO incidents",
                    {},
                    Exception("sensitive postgres connection detail"),
                ),
            ),
        ):
            response = asgi_request(
                "POST",
                "/anomaly/detect",
                json_body={"infrastructure_id": self.infra_id},
            )

        self.assertEqual(response.status_code, 500)
        payload = response.json()
        self.assertEqual(
            payload["detail"],
            "Failed to record anomaly incident and evidence.",
        )
        self.assertNotIn("sensitive postgres", payload["detail"])

        with self.TestingSessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(Incident)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 0)

    def test_duplicate_evidence_prevented_for_same_metric_timestamp(self) -> None:
        same_ts = datetime(2026, 12, 18, 15, 5, 0, tzinfo=timezone.utc)
        next_ts = datetime(2026, 12, 18, 15, 6, 0, tzinfo=timezone.utc)

        with self.TestingSessionLocal() as db:
            incident_1, created_1 = create_anomaly_incident_with_evidence(
                db,
                infrastructure_id=self.infra_id,
                cpu_metric=_make_cpu_metric(94.2, metric_timestamp=same_ts),
                prediction=_make_prediction("anomaly"),
            )
            incident_2, created_2 = create_anomaly_incident_with_evidence(
                db,
                infrastructure_id=self.infra_id,
                cpu_metric=_make_cpu_metric(94.2, metric_timestamp=same_ts),
                prediction=_make_prediction("anomaly"),
            )
            incident_3, created_3 = create_anomaly_incident_with_evidence(
                db,
                infrastructure_id=self.infra_id,
                cpu_metric=_make_cpu_metric(96.5, metric_timestamp=next_ts),
                prediction=_make_prediction("anomaly"),
            )

            self.assertTrue(created_1)
            self.assertFalse(created_2)
            self.assertFalse(created_3)
            self.assertEqual(incident_1.id, incident_2.id)
            self.assertEqual(incident_1.id, incident_3.id)

        with self.TestingSessionLocal() as db:
            evidences = list(
                db.scalars(
                    select(IncidentEvidence).order_by(IncidentEvidence.id.asc())
                ).all()
            )
            self.assertEqual(len(evidences), 2)
            self.assertEqual(evidences[0].data["cpu_usage_percent"], 94.2)
            self.assertEqual(evidences[1].data["cpu_usage_percent"], 96.5)

    def test_concurrent_incident_creation_recovers_from_unique_index_integrity_error(
        self,
    ) -> None:
        # Simulate another transaction committing an active incident between
        # this request's initial SELECT and its INSERT.
        with self.TestingSessionLocal() as other_db:
            winning_incident = Incident(
                infrastructure_id=self.infra_id,
                title=CPU_ANOMALY_INCIDENT_TITLE,
                description="Created concurrently by another worker",
                severity="high",
                status="open",
            )
            other_db.add(winning_incident)
            other_db.commit()
            other_db.refresh(winning_incident)
            winning_id = winning_incident.id

        real_lookup = anomaly_incident_service._get_active_anomaly_incident
        call_count = {"n": 0}

        def stale_then_fresh_lookup(db: Session, infra_id: int) -> Incident | None:
            call_count["n"] += 1
            if call_count["n"] == 1:
                return None  # Simulates stale pre-check before concurrent commit
            return real_lookup(db, infra_id)

        with self.TestingSessionLocal() as db:
            with patch(
                "app.services.anomaly_incident._get_active_anomaly_incident",
                side_effect=stale_then_fresh_lookup,
            ):
                incident, created = create_anomaly_incident_with_evidence(
                    db,
                    infrastructure_id=self.infra_id,
                    cpu_metric=_make_cpu_metric(
                        98.1,
                        metric_timestamp=datetime(
                            2026, 12, 18, 15, 10, 0, tzinfo=timezone.utc
                        ),
                    ),
                    prediction=_make_prediction("anomaly"),
                )

            self.assertIsNotNone(incident)
            self.assertFalse(created)
            self.assertEqual(incident.id, winning_id)

        with self.TestingSessionLocal() as db:
            incidents = list(db.scalars(select(Incident)).all())
            self.assertEqual(len(incidents), 1)
            self.assertEqual(incidents[0].id, winning_id)

            evidences = list(db.scalars(select(IncidentEvidence)).all())
            self.assertEqual(len(evidences), 1)
            self.assertEqual(evidences[0].incident_id, winning_id)

    def test_concurrent_duplicate_evidence_recovers_from_integrity_error(self) -> None:
        observed_ts = datetime(2026, 12, 18, 15, 15, 0, tzinfo=timezone.utc)

        with self.TestingSessionLocal() as db:
            first_incident, created = create_anomaly_incident_with_evidence(
                db,
                infrastructure_id=self.infra_id,
                cpu_metric=_make_cpu_metric(95.0, metric_timestamp=observed_ts),
                prediction=_make_prediction("anomaly"),
            )
            self.assertTrue(created)
            incident_id = first_incident.id

        real_evidence_exists = anomaly_incident_service._evidence_exists
        call_count = {"n": 0}

        def stale_then_fresh_evidence_exists(
            db: Session,
            inc_id: int,
            payload: Any,
        ) -> bool:
            call_count["n"] += 1
            if call_count["n"] == 1:
                return False  # Force INSERT to hit real DB unique index
            return real_evidence_exists(db, inc_id, payload)

        with self.TestingSessionLocal() as db:
            with patch(
                "app.services.anomaly_incident._evidence_exists",
                side_effect=stale_then_fresh_evidence_exists,
            ):
                incident, created_again = create_anomaly_incident_with_evidence(
                    db,
                    infrastructure_id=self.infra_id,
                    cpu_metric=_make_cpu_metric(95.0, metric_timestamp=observed_ts),
                    prediction=_make_prediction("anomaly"),
                )

            self.assertIsNotNone(incident)
            self.assertFalse(created_again)
            self.assertEqual(incident.id, incident_id)

        with self.TestingSessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(Incident)).all())), 1)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 1)

    def test_unrecoverable_integrity_error_rolls_back_and_raises_database_error(
        self,
    ) -> None:
        with self.TestingSessionLocal() as db:
            with patch(
                "app.services.anomaly_incident.add_incident",
                side_effect=IntegrityError(
                    "INSERT INTO incidents",
                    {},
                    Exception("foreign key constraint violated"),
                ),
            ):
                with self.assertRaises(DatabaseOperationError) as ctx:
                    create_anomaly_incident_with_evidence(
                        db,
                        infrastructure_id=self.infra_id,
                        cpu_metric=_make_cpu_metric(97.5),
                        prediction=_make_prediction("anomaly"),
                    )

            self.assertNotIn("foreign key", str(ctx.exception))
            self.assertFalse(db.in_transaction())

        with self.TestingSessionLocal() as db:
            self.assertEqual(len(list(db.scalars(select(Incident)).all())), 0)
            self.assertEqual(len(list(db.scalars(select(IncidentEvidence)).all())), 0)
