from collections.abc import Generator
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import anyio
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.infrastructure import Infrastructure


@dataclass
class ASGIResponse:
    status_code: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


def asgi_request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> ASGIResponse:
    """Invoke the FastAPI ASGI app in-process without external HTTP dependencies."""
    raw_body = b""
    headers: list[tuple[bytes, bytes]] = []
    if json_body is not None:
        raw_body = json.dumps(json_body).encode("utf-8")
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(raw_body)).encode("ascii")))

    query_string = urlencode(params).encode("ascii") if params else b""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query_string,
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    sent = False
    status_code = 500
    response_headers: dict[str, str] = {}
    body_chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
            for key, value in message.get("headers", []):
                response_headers[key.decode("latin-1").lower()] = value.decode("latin-1")
        elif message["type"] == "http.response.body":
            body_chunks.append(message.get("body", b""))

    anyio.run(app, scope, receive, send)
    return ASGIResponse(
        status_code=status_code,
        headers=response_headers,
        body=b"".join(body_chunks),
    )


class InfrastructureAPITestCase(unittest.TestCase):
    """Isolated tests for the Infrastructure Management API using in-memory SQLite."""

    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def _register_sqlite_now(dbapi_connection: Any, _connection_record: Any) -> None:
            dbapi_connection.create_function(
                "NOW",
                0,
                lambda: datetime.now(timezone.utc).isoformat(),
            )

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
            db.add_all(
                [
                    Infrastructure(
                        name="prod-web-01",
                        ip_address="10.0.1.10",
                        environment="production",
                        status="active",
                    ),
                    Infrastructure(
                        name="prod-db-01",
                        ip_address="10.0.1.20",
                        environment="production",
                        status="maintenance",
                    ),
                    Infrastructure(
                        name="staging-api-01",
                        ip_address="10.0.2.10",
                        environment="staging",
                        status="registered",
                    ),
                ]
            )
            db.commit()

    def test_list_infrastructure_ordered_by_id(self) -> None:
        response = asgi_request("GET", "/infrastructure")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 3)
        self.assertEqual([item["id"] for item in data], [1, 2, 3])
        self.assertEqual(data[0]["name"], "prod-web-01")

    def test_list_infrastructure_pagination_and_filters(self) -> None:
        paginated = asgi_request("GET", "/infrastructure", params={"skip": 1, "limit": 1})
        self.assertEqual(paginated.status_code, 200)
        paginated_data = paginated.json()
        self.assertEqual(len(paginated_data), 1)
        self.assertEqual(paginated_data[0]["id"], 2)

        env_filtered = asgi_request(
            "GET", "/infrastructure", params={"environment": "production"}
        )
        self.assertEqual(env_filtered.status_code, 200)
        self.assertEqual(len(env_filtered.json()), 2)

        status_filtered = asgi_request(
            "GET", "/infrastructure", params={"status": "registered"}
        )
        self.assertEqual(status_filtered.status_code, 200)
        self.assertEqual(len(status_filtered.json()), 1)
        self.assertEqual(status_filtered.json()[0]["name"], "staging-api-01")

        combined = asgi_request(
            "GET",
            "/infrastructure",
            params={"environment": "production", "status": "active"},
        )
        self.assertEqual(combined.status_code, 200)
        self.assertEqual(len(combined.json()), 1)
        self.assertEqual(combined.json()[0]["name"], "prod-web-01")

    def test_get_existing_infrastructure_record(self) -> None:
        response = asgi_request("GET", "/infrastructure/1")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], 1)
        self.assertEqual(data["name"], "prod-web-01")
        self.assertEqual(data["ip_address"], "10.0.1.10")
        self.assertEqual(data["environment"], "production")
        self.assertEqual(data["status"], "active")
        self.assertIn("created_at", data)

    def test_missing_infrastructure_record_returns_404(self) -> None:
        get_resp = asgi_request("GET", "/infrastructure/9999")
        self.assertEqual(get_resp.status_code, 404)
        self.assertEqual(get_resp.json()["detail"], "Infrastructure not found")

        put_resp = asgi_request(
            "PUT",
            "/infrastructure/9999",
            json_body={"name": "ghost-node", "ip_address": "10.0.9.9"},
        )
        self.assertEqual(put_resp.status_code, 404)

        patch_resp = asgi_request(
            "PATCH",
            "/infrastructure/9999/status",
            json_body={"status": "active"},
        )
        self.assertEqual(patch_resp.status_code, 404)

        delete_resp = asgi_request("DELETE", "/infrastructure/9999")
        self.assertEqual(delete_resp.status_code, 404)

    def test_create_infrastructure_record(self) -> None:
        payload = {
            "name": "  dev-worker-01  ",
            "ip_address": "10.0.3.15",
            "environment": "development",
        }
        response = asgi_request("POST", "/infrastructure", json_body=payload)
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["id"], 4)
        self.assertEqual(data["name"], "dev-worker-01")
        self.assertEqual(data["ip_address"], "10.0.3.15")
        self.assertEqual(data["environment"], "development")
        self.assertEqual(data["status"], "registered")
        self.assertIsNotNone(data["created_at"])

        verify = asgi_request("GET", f"/infrastructure/{data['id']}")
        self.assertEqual(verify.status_code, 200)
        self.assertEqual(verify.json()["name"], "dev-worker-01")

    def test_update_infrastructure_record(self) -> None:
        payload = {
            "name": "prod-web-01-updated",
            "ip_address": "10.0.1.99",
            "environment": "production",
        }
        response = asgi_request("PUT", "/infrastructure/1", json_body=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["name"], "prod-web-01-updated")
        self.assertEqual(data["ip_address"], "10.0.1.99")
        # Omitting status preserves existing status
        self.assertEqual(data["status"], "active")

        payload_with_status = {
            "name": "prod-web-01-updated",
            "ip_address": "2001:db8::1",
            "environment": "staging",
            "status": "degraded",
        }
        response2 = asgi_request("PUT", "/infrastructure/1", json_body=payload_with_status)
        self.assertEqual(response2.status_code, 200)
        self.assertEqual(response2.json()["ip_address"], "2001:db8::1")
        self.assertEqual(response2.json()["status"], "degraded")

    def test_patch_infrastructure_status(self) -> None:
        response = asgi_request(
            "PATCH",
            "/infrastructure/3/status",
            json_body={"status": "maintenance"},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["id"], 3)
        self.assertEqual(data["status"], "maintenance")
        # Other fields remain unchanged
        self.assertEqual(data["name"], "staging-api-01")
        self.assertEqual(data["ip_address"], "10.0.2.10")

    def test_delete_infrastructure_record(self) -> None:
        response = asgi_request("DELETE", "/infrastructure/2")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.body, b"")

        follow_up = asgi_request("GET", "/infrastructure/2")
        self.assertEqual(follow_up.status_code, 404)

    def test_invalid_request_validation(self) -> None:
        # Blank name
        r1 = asgi_request("POST", "/infrastructure", json_body={"name": "   "})
        self.assertEqual(r1.status_code, 422)

        # Missing required name
        r2 = asgi_request("POST", "/infrastructure", json_body={"environment": "prod"})
        self.assertEqual(r2.status_code, 422)

        # Invalid IP address
        r3 = asgi_request(
            "POST",
            "/infrastructure",
            json_body={"name": "node-1", "ip_address": "999.999.999.999"},
        )
        self.assertEqual(r3.status_code, 422)

        # Invalid status on PATCH
        r4 = asgi_request(
            "PATCH",
            "/infrastructure/1/status",
            json_body={"status": "exploded"},
        )
        self.assertEqual(r4.status_code, 422)

        # Invalid pagination parameters
        r5 = asgi_request("GET", "/infrastructure", params={"skip": -1})
        self.assertEqual(r5.status_code, 422)

        r6 = asgi_request("GET", "/infrastructure", params={"limit": 0})
        self.assertEqual(r6.status_code, 422)

    def test_database_error_does_not_leak_internals(self) -> None:
        with (
            self.assertLogs("app.services.infrastructure", level="ERROR"),
            patch.object(
                Session,
                "scalars",
                side_effect=OperationalError("SELECT 1", {}, Exception("sensitive pg password")),
            ),
        ):
            response = asgi_request("GET", "/infrastructure")
        self.assertEqual(response.status_code, 500)
        body = response.json()
        self.assertEqual(body["detail"], "An internal database error occurred.")
        self.assertNotIn("sensitive pg password", response.body.decode("utf-8"))

    def test_openapi_documentation_contains_infrastructure_endpoints(self) -> None:
        response = asgi_request("GET", "/openapi.json")
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        paths = schema["paths"]
        self.assertIn("/infrastructure", paths)
        self.assertIn("get", paths["/infrastructure"])
        self.assertIn("post", paths["/infrastructure"])
        self.assertIn("/infrastructure/{infrastructure_id}", paths)
        self.assertIn("get", paths["/infrastructure/{infrastructure_id}"])
        self.assertIn("put", paths["/infrastructure/{infrastructure_id}"])
        self.assertIn("delete", paths["/infrastructure/{infrastructure_id}"])
        self.assertIn("/infrastructure/{infrastructure_id}/status", paths)
        self.assertIn("patch", paths["/infrastructure/{infrastructure_id}/status"])


if __name__ == "__main__":
    unittest.main()
