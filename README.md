# AIOps – Intelligent Cloud Operations & Automated Incident Management Platform

FastAPI-based backend and Docker-based observability stack for managing infrastructure inventory, operational incidents, incident evidence, and live infrastructure monitoring metrics via Prometheus.

## Current Components

- **FastAPI Backend (`apps/backend`)**:
  - Infrastructure Management API (`/infrastructure`)
  - Incident Management API (`/incidents`)
  - Incident Evidence API (`/incidents/{incident_id}/evidence`, `/evidence/{evidence_id}`)
  - Prometheus Monitoring API (`/monitoring/metrics`)
  - PostgreSQL integration via SQLAlchemy
- **Monitoring Stack (`infrastructure/docker/monitoring-compose.yml`)**:
  - Prometheus (`http://localhost:9090`)
  - Node Exporter (`http://localhost:9100`) — CPU and memory metrics
  - Windows Exporter (`host.docker.internal:9182`, `job="windows"`) — Windows logical disk metrics (`C:` and `D:`)
  - Grafana (`http://localhost:3000`)

---

## Monitoring Service Architecture

The monitoring integration follows the backend's layered architecture, keeping HTTP routing separate from Prometheus query logic:

```text
Client / Dashboard
        │
        ▼
GET /monitoring/metrics  (apps/backend/app/api/monitoring.py)
        │  FastAPI Depends(get_monitoring_service)
        ▼
PrometheusMonitoringService  (apps/backend/app/services/monitoring.py)
        │  Shared httpx.AsyncClient (closed on FastAPI lifespan shutdown)
        │  Concurrent PromQL queries via asyncio.gather
        ▼
Prometheus HTTP API (/api/v1/query)  ──▶  Node Exporter, Windows Exporter & Prometheus targets
```

### Key Design Details

- **Reusable Async HTTP Client**: `PrometheusMonitoringService` maintains a single reusable `httpx.AsyncClient` configured with a timeout instead of creating a new client for every query. The client is closed cleanly during FastAPI shutdown (`lifespan` in `apps/backend/app/main.py`).
- **Response Validation & Error Handling**:
  - Network failures and timeouts raise `PrometheusConnectionError` → mapped to HTTP `503 Service Unavailable`.
  - Non-2xx HTTP status codes raise `PrometheusHTTPError` → mapped to HTTP `502 Bad Gateway`.
  - Invalid JSON or Prometheus `"status": "error"` payloads raise `PrometheusAPIError` → mapped to HTTP `502 Bad Gateway`.
- **Graceful Handling of Missing Metrics**: If Prometheus is reachable but an individual metric returns no samples (for example, right after startup before two scrapes complete, or when Node Exporter is down), the endpoint still returns HTTP `200` with `status: "degraded"`, `available: false`, `value: null`, and a clear explanation in `warnings`.

---

## Prometheus Integration

Prometheus scrapes itself (`prometheus:9090`), Node Exporter (`node-exporter:9100`), and Windows Exporter (`host.docker.internal:9182`, `job="windows"`) as configured in `monitoring/prometheus/prometheus.yml`.

CPU and memory metrics are collected from Node Exporter, while Windows logical disk metrics (`C:` and `D:`) are collected from Windows Exporter using `windows_logical_disk_free_bytes` and `windows_logical_disk_size_bytes`.

The monitoring service queries the following PromQL expressions via `/api/v1/query`:

| Metric | Exporter | PromQL Query |
| :--- | :--- | :--- |
| **CPU Usage (%)** | Node Exporter | `100 - (avg(rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)` |
| **Memory Usage (%)** | Node Exporter | `(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100` |
| **Disk Usage — C: (%)** | Windows Exporter | `100 * (1 - (windows_logical_disk_free_bytes{job="windows",volume="C:"} / windows_logical_disk_size_bytes{job="windows",volume="C:"}))` |
| **Disk Usage — D: (%)** | Windows Exporter | `100 * (1 - (windows_logical_disk_free_bytes{job="windows",volume="D:"} / windows_logical_disk_size_bytes{job="windows",volume="D:"}))` |
| **Disk Total / Free Bytes** | Windows Exporter | `windows_logical_disk_size_bytes{job="windows",volume=~"C:\|D:"}` / `windows_logical_disk_free_bytes{job="windows",volume=~"C:\|D:"}` |
| **Target Health** | Prometheus | `up` |

---

## Configuration

Configure environment variables in `.env` (see `.env.example`):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `PROMETHEUS_URL` | `http://localhost:9090` | Base URL of the Prometheus server queried by the FastAPI backend. |
| `POSTGRES_DB` | — | PostgreSQL database name. |
| `POSTGRES_USER` | — | PostgreSQL username. |
| `POSTGRES_PASSWORD` | — | PostgreSQL password. |
| `POSTGRES_PORT` | — | PostgreSQL port. |

---

## Monitoring API Endpoint

### `GET /monitoring/metrics`

Returns current CPU and memory usage (Node Exporter), Windows `C:` and `D:` logical disk metrics (Windows Exporter), backward-compatible `disk_usage` (mirroring `C:`), and Prometheus scrape target health (including the `windows` target).

#### Sample Response (`200 OK`)

```json
{
  "status": "ok",
  "source": "prometheus",
  "collected_at": "2026-12-04T16:45:00.123456Z",
  "cpu_usage": {
    "available": true,
    "value": 12.45,
    "unit": "percent",
    "query": "100 - (avg(rate(node_cpu_seconds_total{mode=\"idle\"}[5m])) * 100)",
    "message": null
  },
  "memory_usage": {
    "available": true,
    "value": 48.32,
    "unit": "percent",
    "query": "(1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)) * 100",
    "message": null
  },
  "disk_usage": {
    "available": true,
    "value": 68.42,
    "unit": "percent",
    "query": "100 * (1 - (windows_logical_disk_free_bytes{job=\"windows\",volume=\"C:\"} / windows_logical_disk_size_bytes{job=\"windows\",volume=\"C:\"}))",
    "message": null
  },
  "disks": [
    {
      "volume": "C:",
      "available": true,
      "total_bytes": 512110190592,
      "free_bytes": 161719402496,
      "usage_percent": 68.42,
      "unit": "percent",
      "query": "100 * (1 - (windows_logical_disk_free_bytes{job=\"windows\",volume=\"C:\"} / windows_logical_disk_size_bytes{job=\"windows\",volume=\"C:\"}))",
      "message": null
    },
    {
      "volume": "D:",
      "available": true,
      "total_bytes": 1000204886016,
      "free_bytes": 581369085952,
      "usage_percent": 41.88,
      "unit": "percent",
      "query": "100 * (1 - (windows_logical_disk_free_bytes{job=\"windows\",volume=\"D:\"} / windows_logical_disk_size_bytes{job=\"windows\",volume=\"D:\"}))",
      "message": null
    }
  ],
  "targets": [
    {
      "job": "prometheus",
      "instance": "prometheus:9090",
      "status": "up",
      "value": 1
    },
    {
      "job": "node-exporter",
      "instance": "node-exporter:9100",
      "status": "up",
      "value": 1
    },
    {
      "job": "windows",
      "instance": "host.docker.internal:9182",
      "status": "up",
      "value": 1
    }
  ],
  "warnings": []
}
```

#### Error Responses

- `503 Service Unavailable`: Prometheus is unreachable or timed out.
- `502 Bad Gateway`: Prometheus returned an HTTP error or an invalid/error API response.

---

## Running Locally (Windows)

### 1. Start the Monitoring Stack (Docker)

From the repository root:

```powershell
docker compose -f infrastructure/docker/monitoring-compose.yml up -d
```

Verify Prometheus targets are up:

```powershell
Invoke-RestMethod "http://localhost:9090/api/v1/query?query=up" | ConvertTo-Json -Depth 5
```

### 2. Start the FastAPI Backend

```powershell
cd apps\backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

### 3. Test the Monitoring API

Using PowerShell:

```powershell
Invoke-RestMethod "http://localhost:8000/monitoring/metrics" | ConvertTo-Json -Depth 5
```

Or open interactive Swagger UI at `http://localhost:8000/docs` and execute `GET /monitoring/metrics` under the **Monitoring** section.

### 4. Run the Backend Test Suite

All monitoring tests use mocked HTTP responses and do not require a live Prometheus server:

```powershell
cd apps\backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
