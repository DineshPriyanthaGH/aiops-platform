from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.incident import Incident
from app.models.incident_evidence import IncidentEvidence
from app.models.infrastructure import Infrastructure
from tests.test_infrastructure_api import asgi_request


class IncidentEvidenceAPITestCase(unittest.TestCase):
    """Isolated tests for the Incident Evidence Management API using in-memory SQLite."""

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

        app.dependency_overrides[get_db] = override_get_db
        self._seed_test_records()

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _seed_test_records(self) -> None:
        with self.TestingSessionLocal() as db:
            infra = Infrastructure(
                name="prod-api-01",
                ip_address="10.0.1.10",
                environment="production",
                status="active",
            )
            db.add(infra)
            db.flush()

            incident_1 = Incident(
                infrastructure_id=infra.id,
                title="High CPU utilization",
                description="CPU above 95%",
                severity="critical",
                status="open",
            )
            incident_2 = Incident(
                infrastructure_id=infra.id,
                title="Elevated latency",
                description="P99 latency > 2s",
                severity="high",
                status="investigating",
            )
            db.add_all([incident_1, incident_2])
            db.flush()

            db.add_all(
                [
                    IncidentEvidence(
                        incident_id=incident_1.id,
                        evidence_type="metric",
                        title="CPU usage spike",
                        description="Sustained 98% CPU across all cores",
                        source="prometheus",
                        observed_at=datetime(2026, 11, 30, 10, 0, 0, tzinfo=timezone.utc),
                        data={"cpu_percent": 98.2, "cores": 8},
                    ),
                    IncidentEvidence(
                        incident_id=incident_1.id,
                        evidence_type="log",
                        title="Worker OOM warning",
                        description="Kernel logged memory pressure",
                        source="loki",
                        observed_at=datetime(2026, 11, 30, 10, 5, 0, tzinfo=timezone.utc),
                        data={"level": "WARN", "service": "api-worker"},
                    ),
                    IncidentEvidence(
                        incident_id=incident_2.id,
                        evidence_type="trace",
                        title="Slow database span",
                        description="Query took 2450ms",
                        source="tempo",
                        observed_at=datetime(2026, 11, 30, 10, 10, 0, tzinfo=timezone.utc),
                        data={"trace_id": "abc-123", "duration_ms": 2450},
                    ),
                ]
            )
            db.commit()

    def test_create_evidence_successfully(self) -> None:
        payload = {
            "evidence_type": "snapshot",
            "title": "  Process table snapshot  ",
            "description": "Captured top 10 processes by CPU",
            "source": "node-exporter",
            "observed_at": "2026-11-30T11:00:00Z",
            "data": {"top_process": "python3", "rss_mb": 1024},
        }
        response = asgi_request("POST", "/incidents/1/evidence", json_body=payload)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["id"], 4)
        self.assertEqual(data["incident_id"], 1)
        self.assertEqual(data["evidence_type"], "snapshot")
        self.assertEqual(data["title"], "Process table snapshot")
        self.assertEqual(data["source"], "node-exporter")
        self.assertEqual(data["data"], {"top_process": "python3", "rss_mb": 1024})
        self.assertIsNotNone(data["observed_at"])
        self.assertIsNotNone(data["created_at"])

    def test_create_evidence_for_nonexistent_incident_returns_404(self) -> None:
        payload = {
            "evidence_type": "event",
            "title": "Pod restarted",
        }
        response = asgi_request("POST", "/incidents/9999/evidence", json_body=payload)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Incident not found")

    def test_list_evidence_for_incident_ordered_by_id(self) -> None:
        response = asgi_request("GET", "/incidents/1/evidence")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 2)
        self.assertEqual([item["id"] for item in data], [1, 2])
        self.assertTrue(all(item["incident_id"] == 1 for item in data))

    def test_list_evidence_with_pagination(self) -> None:
        response = asgi_request(
            "GET",
            "/incidents/1/evidence",
            params={"skip": 1, "limit": 1},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], 2)

    def test_evidence_belongs_only_to_requested_incident(self) -> None:
        response = asgi_request("GET", "/incidents/2/evidence")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], 3)
        self.assertEqual(data[0]["incident_id"], 2)
        self.assertEqual(data[0]["evidence_type"], "trace")

    def test_list_evidence_for_nonexistent_incident_returns_404(self) -> None:
        response = asgi_request("GET", "/incidents/9999/evidence")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Incident not found")

    def test_retrieve_existing_evidence(self) -> None:
        response = asgi_request("GET", "/evidence/1")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], 1)
        self.assertEqual(data["incident_id"], 1)
        self.assertEqual(data["evidence_type"], "metric")
        self.assertEqual(data["title"], "CPU usage spike")
        self.assertEqual(data["data"]["cpu_percent"], 98.2)

    def test_nonexistent_evidence_returns_404(self) -> None:
        get_resp = asgi_request("GET", "/evidence/9999")
        self.assertEqual(get_resp.status_code, 404)
        self.assertEqual(get_resp.json()["detail"], "Evidence not found")

        put_resp = asgi_request("PUT", "/evidence/9999", json_body={"title": "Updated"})
        self.assertEqual(put_resp.status_code, 404)

        del_resp = asgi_request("DELETE", "/evidence/9999")
        self.assertEqual(del_resp.status_code, 404)

    def test_update_evidence_successfully(self) -> None:
        payload = {
            "evidence_type": "event",
            "title": "Confirmed CPU throttling event",
            "description": "Updated after reviewing cgroup metrics",
            "source": "kubernetes",
            "observed_at": "2026-11-30T10:02:00+00:00",
            "data": {"throttled_periods": 420},
        }
        response = asgi_request("PUT", "/evidence/1", json_body=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], 1)
        self.assertEqual(data["evidence_type"], "event")
        self.assertEqual(data["title"], "Confirmed CPU throttling event")
        self.assertEqual(data["source"], "kubernetes")
        self.assertEqual(data["data"], {"throttled_periods": 420})

    def test_partial_update_preserves_omitted_fields(self) -> None:
        response = asgi_request(
            "PUT",
            "/evidence/1",
            json_body={"title": "CPU usage spike (verified)"},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["title"], "CPU usage spike (verified)")
        # All omitted fields remain intact
        self.assertEqual(data["evidence_type"], "metric")
        self.assertEqual(data["description"], "Sustained 98% CPU across all cores")
        self.assertEqual(data["source"], "prometheus")
        self.assertEqual(data["data"], {"cpu_percent": 98.2, "cores": 8})

    def test_delete_evidence_and_subsequent_get_returns_404(self) -> None:
        response = asgi_request("DELETE", "/evidence/2")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.body, b"")

        follow_up = asgi_request("GET", "/evidence/2")
        self.assertEqual(follow_up.status_code, 404)

    def test_invalid_evidence_type_returns_422(self) -> None:
        response = asgi_request(
            "POST",
            "/incidents/1/evidence",
            json_body={"evidence_type": "screenshot", "title": "Invalid type"},
        )
        self.assertEqual(response.status_code, 422)

    def test_invalid_title_validation_returns_422(self) -> None:
        r_empty = asgi_request(
            "POST",
            "/incidents/1/evidence",
            json_body={"evidence_type": "log", "title": "   "},
        )
        self.assertEqual(r_empty.status_code, 422)

        r_too_long = asgi_request(
            "POST",
            "/incidents/1/evidence",
            json_body={"evidence_type": "log", "title": "x" * 201},
        )
        self.assertEqual(r_too_long.status_code, 422)

    def test_invalid_request_data_returns_422(self) -> None:
        # Naive datetime (missing timezone)
        r_naive_dt = asgi_request(
            "POST",
            "/incidents/1/evidence",
            json_body={
                "evidence_type": "metric",
                "title": "Naive timestamp",
                "observed_at": "2026-11-30T10:00:00",
            },
        )
        self.assertEqual(r_naive_dt.status_code, 422)

        # Source exceeds max length (100)
        r_source = asgi_request(
            "POST",
            "/incidents/1/evidence",
            json_body={
                "evidence_type": "metric",
                "title": "Valid title",
                "source": "s" * 101,
            },
        )
        self.assertEqual(r_source.status_code, 422)

        # Invalid data type (must be JSON object / dict)
        r_data = asgi_request(
            "POST",
            "/incidents/1/evidence",
            json_body={
                "evidence_type": "metric",
                "title": "Valid title",
                "data": "not-a-json-object",
            },
        )
        self.assertEqual(r_data.status_code, 422)

        # Invalid pagination parameters
        r_skip = asgi_request("GET", "/incidents/1/evidence", params={"skip": -1})
        self.assertEqual(r_skip.status_code, 422)

        r_limit = asgi_request("GET", "/incidents/1/evidence", params={"limit": 0})
        self.assertEqual(r_limit.status_code, 422)

    def test_database_error_does_not_leak_internals(self) -> None:
        with (
            self.assertLogs("app.services.incident_evidence", level="ERROR"),
            patch.object(
                Session,
                "get",
                side_effect=OperationalError("SELECT 1", {}, Exception("internal pg secret")),
            ),
        ):
            response = asgi_request("GET", "/evidence/1")
        self.assertEqual(response.status_code, 500)
        body = response.json()
        self.assertEqual(body["detail"], "An internal database error occurred.")
        self.assertNotIn("internal pg secret", response.body.decode("utf-8"))

    def test_openapi_documentation_contains_evidence_endpoints(self) -> None:
        response = asgi_request("GET", "/openapi.json")
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        paths = schema["paths"]

        self.assertIn("/incidents/{incident_id}/evidence", paths)
        self.assertIn("post", paths["/incidents/{incident_id}/evidence"])
        self.assertIn("get", paths["/incidents/{incident_id}/evidence"])
        self.assertEqual(
            paths["/incidents/{incident_id}/evidence"]["post"]["tags"],
            ["Incident Evidence Management"],
        )

        self.assertIn("/evidence/{evidence_id}", paths)
        self.assertIn("get", paths["/evidence/{evidence_id}"])
        self.assertIn("put", paths["/evidence/{evidence_id}"])
        self.assertIn("delete", paths["/evidence/{evidence_id}"])


if __name__ == "__main__":
    unittest.main()
