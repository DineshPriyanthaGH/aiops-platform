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
from app.models.infrastructure import Infrastructure
from tests.test_infrastructure_api import asgi_request


class IncidentAPITestCase(unittest.TestCase):
    """Isolated tests for the Incident Management API using in-memory SQLite."""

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
            infra_1 = Infrastructure(
                name="prod-api-01",
                ip_address="10.0.1.10",
                environment="production",
                status="active",
            )
            infra_2 = Infrastructure(
                name="prod-db-01",
                ip_address="10.0.1.20",
                environment="production",
                status="active",
            )
            db.add_all([infra_1, infra_2])
            db.flush()

            db.add_all(
                [
                    Incident(
                        infrastructure_id=infra_1.id,
                        title="High CPU utilization",
                        description="CPU sustained above 95% for 10 minutes",
                        severity="critical",
                        status="open",
                    ),
                    Incident(
                        infrastructure_id=infra_1.id,
                        title="Elevated API latency",
                        description="P99 latency exceeded 2 seconds",
                        severity="high",
                        status="investigating",
                    ),
                    Incident(
                        infrastructure_id=infra_2.id,
                        title="Disk space warning",
                        description="Root volume reached 85% usage",
                        severity="medium",
                        status="resolved",
                    ),
                ]
            )
            db.commit()

    def test_create_incident_successfully(self) -> None:
        payload = {
            "infrastructure_id": 1,
            "title": "Memory leak detected",
            "description": "Worker RSS growing continuously",
            "severity": "critical",
        }
        response = asgi_request("POST", "/incidents", json_body=payload)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["id"], 4)
        self.assertEqual(data["infrastructure_id"], 1)
        self.assertEqual(data["title"], "Memory leak detected")
        self.assertEqual(data["description"], "Worker RSS growing continuously")
        self.assertEqual(data["severity"], "critical")
        self.assertEqual(data["status"], "open")
        self.assertIsNotNone(data["detected_at"])

        verify = asgi_request("GET", f"/incidents/{data['id']}")
        self.assertEqual(verify.status_code, 200)
        self.assertEqual(verify.json()["title"], "Memory leak detected")

    def test_create_incident_with_invalid_infrastructure_id_returns_404(self) -> None:
        payload = {
            "infrastructure_id": 9999,
            "title": "Unreachable host",
            "description": "Health probe timed out",
            "severity": "high",
        }
        response = asgi_request("POST", "/incidents", json_body=payload)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Infrastructure not found")

    def test_list_all_incidents_ordered_by_id(self) -> None:
        response = asgi_request("GET", "/incidents")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 3)
        self.assertEqual([item["id"] for item in data], [1, 2, 3])
        self.assertEqual(data[0]["title"], "High CPU utilization")

    def test_list_incidents_with_pagination(self) -> None:
        response = asgi_request("GET", "/incidents", params={"skip": 1, "limit": 1})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], 2)

    def test_filter_incidents_by_status(self) -> None:
        response = asgi_request("GET", "/incidents", params={"status": "investigating"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], 2)
        self.assertEqual(data[0]["status"], "investigating")

    def test_filter_incidents_by_severity(self) -> None:
        response = asgi_request("GET", "/incidents", params={"severity": "critical"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], 1)
        self.assertEqual(data[0]["severity"], "critical")

        combined = asgi_request(
            "GET",
            "/incidents",
            params={"skip": 0, "limit": 10, "status": "open", "severity": "critical"},
        )
        self.assertEqual(combined.status_code, 200)
        self.assertEqual(len(combined.json()), 1)
        self.assertEqual(combined.json()[0]["id"], 1)

    def test_retrieve_existing_incident(self) -> None:
        response = asgi_request("GET", "/incidents/1")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], 1)
        self.assertEqual(data["infrastructure_id"], 1)
        self.assertEqual(data["title"], "High CPU utilization")
        self.assertEqual(data["severity"], "critical")
        self.assertEqual(data["status"], "open")
        self.assertIn("detected_at", data)

    def test_missing_incident_returns_404(self) -> None:
        get_resp = asgi_request("GET", "/incidents/9999")
        self.assertEqual(get_resp.status_code, 404)
        self.assertEqual(get_resp.json()["detail"], "Incident not found")

        put_resp = asgi_request(
            "PUT",
            "/incidents/9999",
            json_body={"title": "Updated title"},
        )
        self.assertEqual(put_resp.status_code, 404)

        patch_resp = asgi_request(
            "PATCH",
            "/incidents/9999/status",
            json_body={"status": "resolved"},
        )
        self.assertEqual(patch_resp.status_code, 404)

        delete_resp = asgi_request("DELETE", "/incidents/9999")
        self.assertEqual(delete_resp.status_code, 404)

    def test_update_incident_details(self) -> None:
        payload = {
            "title": "High CPU utilization on API tier",
            "description": "Autoscaling triggered after sustained CPU spike",
            "severity": "high",
        }
        response = asgi_request("PUT", "/incidents/1", json_body=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], 1)
        self.assertEqual(data["title"], "High CPU utilization on API tier")
        self.assertEqual(
            data["description"], "Autoscaling triggered after sustained CPU spike"
        )
        self.assertEqual(data["severity"], "high")
        self.assertEqual(data["status"], "open")

    def test_update_incident_status(self) -> None:
        for next_status in ("investigating", "resolved", "closed"):
            response = asgi_request(
                "PATCH",
                "/incidents/1/status",
                json_body={"status": next_status},
            )
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["id"], 1)
            self.assertEqual(data["status"], next_status)
            self.assertEqual(data["title"], "High CPU utilization")

    def test_delete_incident(self) -> None:
        response = asgi_request("DELETE", "/incidents/2")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.body, b"")

        follow_up = asgi_request("GET", "/incidents/2")
        self.assertEqual(follow_up.status_code, 404)

    def test_invalid_request_validation(self) -> None:
        # Invalid infrastructure_id (must be > 0)
        r1 = asgi_request(
            "POST",
            "/incidents",
            json_body={"infrastructure_id": 0, "title": "Valid title", "severity": "low"},
        )
        self.assertEqual(r1.status_code, 422)

        # Title too short (< 3 chars)
        r2 = asgi_request(
            "POST",
            "/incidents",
            json_body={"infrastructure_id": 1, "title": "ab", "severity": "low"},
        )
        self.assertEqual(r2.status_code, 422)

        # Invalid severity
        r3 = asgi_request(
            "POST",
            "/incidents",
            json_body={"infrastructure_id": 1, "title": "Valid title", "severity": "extreme"},
        )
        self.assertEqual(r3.status_code, 422)

        # Invalid status on PATCH
        r4 = asgi_request(
            "PATCH",
            "/incidents/1/status",
            json_body={"status": "cancelled"},
        )
        self.assertEqual(r4.status_code, 422)

        # Invalid pagination and filter query parameters
        r5 = asgi_request("GET", "/incidents", params={"skip": -1})
        self.assertEqual(r5.status_code, 422)

        r6 = asgi_request("GET", "/incidents", params={"limit": 0})
        self.assertEqual(r6.status_code, 422)

        r7 = asgi_request("GET", "/incidents", params={"status": "unknown"})
        self.assertEqual(r7.status_code, 422)

    def test_database_error_does_not_leak_internals(self) -> None:
        with (
            self.assertLogs("app.services.incident", level="ERROR"),
            patch.object(
                Session,
                "scalars",
                side_effect=OperationalError("SELECT 1", {}, Exception("secret db credentials")),
            ),
        ):
            response = asgi_request("GET", "/incidents")
        self.assertEqual(response.status_code, 500)
        body = response.json()
        self.assertEqual(body["detail"], "An internal database error occurred.")
        self.assertNotIn("secret db credentials", response.body.decode("utf-8"))

    def test_openapi_documentation_contains_incident_endpoints(self) -> None:
        response = asgi_request("GET", "/openapi.json")
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        paths = schema["paths"]

        self.assertIn("/incidents", paths)
        self.assertIn("post", paths["/incidents"])
        self.assertIn("get", paths["/incidents"])
        self.assertEqual(paths["/incidents"]["get"]["tags"], ["Incident Management"])

        self.assertIn("/incidents/{incident_id}", paths)
        self.assertIn("get", paths["/incidents/{incident_id}"])
        self.assertIn("put", paths["/incidents/{incident_id}"])
        self.assertIn("delete", paths["/incidents/{incident_id}"])

        self.assertIn("/incidents/{incident_id}/status", paths)
        self.assertIn("patch", paths["/incidents/{incident_id}/status"])


if __name__ == "__main__":
    unittest.main()
