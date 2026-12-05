import asyncio
import os
import unittest
from unittest.mock import patch

import httpx

from app.main import app
from app.services.monitoring import (
    CPU_USAGE_QUERY,
    DEFAULT_PROMETHEUS_URL,
    MEMORY_USAGE_QUERY,
    TARGET_HEALTH_QUERY,
    WINDOWS_DISK_FREE_QUERY,
    WINDOWS_DISK_SIZE_QUERY,
    PrometheusAPIError,
    PrometheusConnectionError,
    PrometheusHTTPError,
    PrometheusMonitoringService,
    build_windows_disk_usage_query,
    get_monitoring_service,
    get_prometheus_url,
)
from tests.test_infrastructure_api import asgi_request

C_DISK_USAGE_QUERY = build_windows_disk_usage_query("C:")
D_DISK_USAGE_QUERY = build_windows_disk_usage_query("D:")


def _make_mock_service(handler) -> tuple[PrometheusMonitoringService, httpx.AsyncClient]:
    """Create a PrometheusMonitoringService backed by an httpx.MockTransport."""
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(base_url="http://prometheus.test:9090", transport=transport)
    service = PrometheusMonitoringService(
        base_url="http://prometheus.test:9090",
        client=client,
    )
    return service, client


class PrometheusMonitoringServiceTestCase(unittest.TestCase):
    """Unit tests for PrometheusMonitoringService using mocked HTTP transport."""

    def test_get_prometheus_url_default_and_env_override(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PROMETHEUS_URL", None)
            self.assertEqual(get_prometheus_url(), DEFAULT_PROMETHEUS_URL)

        with patch.dict(os.environ, {"PROMETHEUS_URL": "http://10.0.0.5:9090/"}):
            self.assertEqual(get_prometheus_url(), "http://10.0.0.5:9090")

    def test_build_windows_disk_usage_query_matches_expected_promql(self) -> None:
        self.assertEqual(
            build_windows_disk_usage_query("C:"),
            '100 * (1 - (windows_logical_disk_free_bytes{job="windows",volume="C:"} '
            '/ windows_logical_disk_size_bytes{job="windows",volume="C:"}))',
        )
        self.assertEqual(
            build_windows_disk_usage_query("D:"),
            '100 * (1 - (windows_logical_disk_free_bytes{job="windows",volume="D:"} '
            '/ windows_logical_disk_size_bytes{job="windows",volume="D:"}))',
        )

    def test_successful_prometheus_query(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/api/v1/query")
            self.assertEqual(request.url.params.get("query"), "up")
            return httpx.Response(
                200,
                json={
                    "status": "success",
                    "data": {
                        "resultType": "vector",
                        "result": [
                            {
                                "metric": {"job": "prometheus", "instance": "prometheus:9090"},
                                "value": [1733330000, "1"],
                            },
                            {
                                "metric": {
                                    "job": "node-exporter",
                                    "instance": "node-exporter:9100",
                                },
                                "value": [1733330000, "1"],
                            },
                            {
                                "metric": {
                                    "job": "windows",
                                    "instance": "host.docker.internal:9182",
                                },
                                "value": [1733330000, "1"],
                            },
                        ],
                    },
                },
            )

        async def _run() -> list[dict]:
            service, client = _make_mock_service(handler)
            try:
                return await service.query("up")
            finally:
                await client.aclose()

        result = asyncio.run(_run())
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0]["metric"]["job"], "prometheus")
        self.assertEqual(result[1]["metric"]["job"], "node-exporter")
        self.assertEqual(result[2]["metric"]["job"], "windows")

    def test_prometheus_http_error_raises_exception(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, text="Internal Server Error")

        async def _run() -> None:
            service, client = _make_mock_service(handler)
            try:
                with self.assertLogs("app.services.monitoring", level="ERROR"):
                    await service.query("up")
            finally:
                await client.aclose()

        with self.assertRaises(PrometheusHTTPError) as ctx:
            asyncio.run(_run())
        self.assertEqual(ctx.exception.status_code, 500)

    def test_prometheus_api_error_response_raises_exception(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "status": "error",
                    "errorType": "bad_data",
                    "error": "invalid expression",
                },
            )

        async def _run() -> None:
            service, client = _make_mock_service(handler)
            try:
                with self.assertLogs("app.services.monitoring", level="ERROR"):
                    await service.query("invalid((")
            finally:
                await client.aclose()

        with self.assertRaises(PrometheusAPIError) as ctx:
            asyncio.run(_run())
        self.assertIn("bad_data", str(ctx.exception))

    def test_prometheus_invalid_json_raises_api_error(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="not-json")

        async def _run() -> None:
            service, client = _make_mock_service(handler)
            try:
                with self.assertLogs("app.services.monitoring", level="ERROR"):
                    await service.query("up")
            finally:
                await client.aclose()

        with self.assertRaises(PrometheusAPIError):
            asyncio.run(_run())

    def test_prometheus_connection_failure_raises_connection_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        async def _run() -> None:
            service, client = _make_mock_service(handler)
            try:
                with self.assertLogs("app.services.monitoring", level="ERROR"):
                    await service.query("up")
            finally:
                await client.aclose()

        with self.assertRaises(PrometheusConnectionError):
            asyncio.run(_run())

    def test_prometheus_timeout_raises_connection_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Read timed out", request=request)

        async def _run() -> None:
            service, client = _make_mock_service(handler)
            try:
                with self.assertLogs("app.services.monitoring", level="ERROR"):
                    await service.query("up")
            finally:
                await client.aclose()

        with self.assertRaises(PrometheusConnectionError) as ctx:
            asyncio.run(_run())
        self.assertIn("Timed out", str(ctx.exception))

    def test_service_reuses_single_http_client(self) -> None:
        async def _run() -> None:
            service = PrometheusMonitoringService(base_url="http://localhost:9090")
            try:
                first_client = await service._get_client()
                second_client = await service._get_client()
                self.assertIs(first_client, second_client)
            finally:
                await service.aclose()

        asyncio.run(_run())


class MonitoringAPITestCase(unittest.TestCase):
    """API tests for GET /monitoring/metrics without requiring a live Prometheus server."""

    def tearDown(self) -> None:
        app.dependency_overrides.clear()

    def test_get_monitoring_metrics_success_with_windows_disks_c_and_d(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            promql = request.url.params.get("query")
            if promql == CPU_USAGE_QUERY:
                result = [{"metric": {}, "value": [1733330000, "23.456"]}]
            elif promql == MEMORY_USAGE_QUERY:
                result = [{"metric": {}, "value": [1733330000, "61.234"]}]
            elif promql == C_DISK_USAGE_QUERY:
                result = [
                    {
                        "metric": {
                            "job": "windows",
                            "instance": "host.docker.internal:9182",
                            "volume": "C:",
                        },
                        "value": [1733330000, "68.421"],
                    }
                ]
            elif promql == D_DISK_USAGE_QUERY:
                result = [
                    {
                        "metric": {
                            "job": "windows",
                            "instance": "host.docker.internal:9182",
                            "volume": "D:",
                        },
                        "value": [1733330000, "41.875"],
                    }
                ]
            elif promql == WINDOWS_DISK_SIZE_QUERY:
                result = [
                    {
                        "metric": {"job": "windows", "volume": "C:"},
                        "value": [1733330000, "512110190592"],
                    },
                    {
                        "metric": {"job": "windows", "volume": "D:"},
                        "value": [1733330000, "1000204886016"],
                    },
                ]
            elif promql == WINDOWS_DISK_FREE_QUERY:
                result = [
                    {
                        "metric": {"job": "windows", "volume": "C:"},
                        "value": [1733330000, "161719402496"],
                    },
                    {
                        "metric": {"job": "windows", "volume": "D:"},
                        "value": [1733330000, "581369085952"],
                    },
                ]
            elif promql == TARGET_HEALTH_QUERY:
                result = [
                    {
                        "metric": {"job": "prometheus", "instance": "prometheus:9090"},
                        "value": [1733330000, "1"],
                    },
                    {
                        "metric": {"job": "node-exporter", "instance": "node-exporter:9100"},
                        "value": [1733330000, "1"],
                    },
                    {
                        "metric": {
                            "job": "windows",
                            "instance": "host.docker.internal:9182",
                        },
                        "value": [1733330000, "1"],
                    },
                ]
            else:
                result = []

            return httpx.Response(
                200,
                json={"status": "success", "data": {"resultType": "vector", "result": result}},
            )

        service, client = _make_mock_service(handler)
        app.dependency_overrides[get_monitoring_service] = lambda: service
        try:
            response = asgi_request("GET", "/monitoring/metrics")
        finally:
            asyncio.run(client.aclose())

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["source"], "prometheus")
        self.assertIn("collected_at", data)

        # CPU and Memory from Node Exporter remain intact
        self.assertTrue(data["cpu_usage"]["available"])
        self.assertEqual(data["cpu_usage"]["value"], 23.46)
        self.assertEqual(data["cpu_usage"]["unit"], "percent")

        self.assertTrue(data["memory_usage"]["available"])
        self.assertEqual(data["memory_usage"]["value"], 61.23)

        # Backward-compatible disk_usage mirrors C:
        self.assertTrue(data["disk_usage"]["available"])
        self.assertEqual(data["disk_usage"]["value"], 68.42)
        self.assertEqual(data["disk_usage"]["query"], C_DISK_USAGE_QUERY)

        # Structured per-volume Windows disk readings for C: and D:
        self.assertEqual(len(data["disks"]), 2)

        c_disk = data["disks"][0]
        self.assertEqual(c_disk["volume"], "C:")
        self.assertTrue(c_disk["available"])
        self.assertEqual(c_disk["total_bytes"], 512110190592)
        self.assertEqual(c_disk["free_bytes"], 161719402496)
        self.assertEqual(c_disk["usage_percent"], 68.42)
        self.assertEqual(c_disk["unit"], "percent")
        self.assertIsNone(c_disk["message"])

        d_disk = data["disks"][1]
        self.assertEqual(d_disk["volume"], "D:")
        self.assertTrue(d_disk["available"])
        self.assertEqual(d_disk["total_bytes"], 1000204886016)
        self.assertEqual(d_disk["free_bytes"], 581369085952)
        self.assertEqual(d_disk["usage_percent"], 41.88)
        self.assertEqual(d_disk["unit"], "percent")
        self.assertIsNone(d_disk["message"])

        # Targets include Prometheus, Node Exporter, and Windows Exporter
        self.assertEqual(len(data["targets"]), 3)
        windows_target = next(t for t in data["targets"] if t["job"] == "windows")
        self.assertEqual(windows_target["instance"], "host.docker.internal:9182")
        self.assertEqual(windows_target["status"], "up")
        self.assertEqual(windows_target["value"], 1)
        self.assertEqual(data["warnings"], [])

    def test_get_monitoring_metrics_handles_missing_disk_metrics_gracefully(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            promql = request.url.params.get("query")
            if promql == CPU_USAGE_QUERY:
                result = [{"metric": {}, "value": [1733330000, "15.0"]}]
            elif promql == MEMORY_USAGE_QUERY:
                result = [{"metric": {}, "value": [1733330000, "55.0"]}]
            elif promql == C_DISK_USAGE_QUERY:
                result = [{"metric": {"volume": "C:"}, "value": [1733330000, "70.5"]}]
            elif promql == WINDOWS_DISK_SIZE_QUERY:
                result = [{"metric": {"volume": "C:"}, "value": [1733330000, "256000000000"]}]
            elif promql == WINDOWS_DISK_FREE_QUERY:
                result = [{"metric": {"volume": "C:"}, "value": [1733330000, "75520000000"]}]
            elif promql == TARGET_HEALTH_QUERY:
                result = [
                    {
                        "metric": {"job": "prometheus", "instance": "prometheus:9090"},
                        "value": [1733330000, "1"],
                    },
                    {
                        "metric": {"job": "node-exporter", "instance": "node-exporter:9100"},
                        "value": [1733330000, "1"],
                    },
                    {
                        "metric": {"job": "windows", "instance": "host.docker.internal:9182"},
                        "value": [1733330000, "1"],
                    },
                ]
            else:
                # D: disk usage returns empty
                result = []

            return httpx.Response(
                200,
                json={"status": "success", "data": {"resultType": "vector", "result": result}},
            )

        service, client = _make_mock_service(handler)
        app.dependency_overrides[get_monitoring_service] = lambda: service
        try:
            response = asgi_request("GET", "/monitoring/metrics")
        finally:
            asyncio.run(client.aclose())

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "degraded")

        self.assertTrue(data["disk_usage"]["available"])
        self.assertEqual(data["disk_usage"]["value"], 70.5)

        c_disk, d_disk = data["disks"]
        self.assertTrue(c_disk["available"])
        self.assertEqual(c_disk["usage_percent"], 70.5)

        self.assertFalse(d_disk["available"])
        self.assertIsNone(d_disk["usage_percent"])
        self.assertIsNone(d_disk["total_bytes"])
        self.assertIsNone(d_disk["free_bytes"])
        self.assertIn("D:", d_disk["message"])
        self.assertEqual(len(data["warnings"]), 1)
        self.assertIn("D:", data["warnings"][0])

    def test_get_monitoring_metrics_reports_down_windows_exporter_and_missing_disks(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            promql = request.url.params.get("query")
            if promql == CPU_USAGE_QUERY:
                result = [{"metric": {}, "value": [1733330000, "10.0"]}]
            elif promql == MEMORY_USAGE_QUERY:
                result = [{"metric": {}, "value": [1733330000, "40.0"]}]
            elif promql == TARGET_HEALTH_QUERY:
                result = [
                    {
                        "metric": {"job": "prometheus", "instance": "prometheus:9090"},
                        "value": [1733330000, "1"],
                    },
                    {
                        "metric": {"job": "node-exporter", "instance": "node-exporter:9100"},
                        "value": [1733330000, "1"],
                    },
                    {
                        "metric": {"job": "windows", "instance": "host.docker.internal:9182"},
                        "value": [1733330000, "0"],
                    },
                ]
            else:
                result = []

            return httpx.Response(
                200,
                json={"status": "success", "data": {"resultType": "vector", "result": result}},
            )

        service, client = _make_mock_service(handler)
        app.dependency_overrides[get_monitoring_service] = lambda: service
        try:
            response = asgi_request("GET", "/monitoring/metrics")
        finally:
            asyncio.run(client.aclose())

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "degraded")

        self.assertFalse(data["disk_usage"]["available"])
        self.assertIsNone(data["disk_usage"]["value"])
        self.assertTrue(all(not d["available"] for d in data["disks"]))

        windows_target = next(t for t in data["targets"] if t["job"] == "windows")
        self.assertEqual(windows_target["status"], "down")
        self.assertEqual(windows_target["value"], 0)

        # Warnings for C:, D:, and down windows target (no duplicate C: warning)
        self.assertEqual(len(data["warnings"]), 3)
        self.assertTrue(any("windows" in w and "down" in w for w in data["warnings"]))

    def test_get_monitoring_metrics_returns_503_on_connection_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        service, client = _make_mock_service(handler)
        app.dependency_overrides[get_monitoring_service] = lambda: service
        try:
            with self.assertLogs("app.services.monitoring", level="ERROR"):
                response = asgi_request("GET", "/monitoring/metrics")
        finally:
            asyncio.run(client.aclose())

        self.assertEqual(response.status_code, 503)
        self.assertIn("Unable to connect to Prometheus", response.json()["detail"])

    def test_get_monitoring_metrics_returns_502_on_prometheus_http_error(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="Service Unavailable")

        service, client = _make_mock_service(handler)
        app.dependency_overrides[get_monitoring_service] = lambda: service
        try:
            with self.assertLogs("app.services.monitoring", level="ERROR"):
                response = asgi_request("GET", "/monitoring/metrics")
        finally:
            asyncio.run(client.aclose())

        self.assertEqual(response.status_code, 502)
        self.assertIn("503", response.json()["detail"])

    def test_get_monitoring_metrics_returns_502_on_prometheus_api_error(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "status": "error",
                    "errorType": "execution",
                    "error": "query processing failed",
                },
            )

        service, client = _make_mock_service(handler)
        app.dependency_overrides[get_monitoring_service] = lambda: service
        try:
            with self.assertLogs("app.services.monitoring", level="ERROR"):
                response = asgi_request("GET", "/monitoring/metrics")
        finally:
            asyncio.run(client.aclose())

        self.assertEqual(response.status_code, 502)
        self.assertIn("execution", response.json()["detail"])

    def test_openapi_documentation_contains_monitoring_endpoint(self) -> None:
        response = asgi_request("GET", "/openapi.json")
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        paths = schema["paths"]
        self.assertIn("/monitoring/metrics", paths)
        self.assertIn("get", paths["/monitoring/metrics"])


if __name__ == "__main__":
    unittest.main()
