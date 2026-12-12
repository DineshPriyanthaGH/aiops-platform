# Intelligent Cloud Operations & Automated Incident Management Platform (AIOps)

> **Status:** In active development\
> **Focus:** DevOps · Cloud Operations · AIOps · MLOps · Incident
> Management

An AI-assisted infrastructure operations platform designed to bring
infrastructure monitoring, anomaly detection, incident management, and
controlled remediation into one unified workflow.

The project explores how machine learning and automation can help
operational teams identify abnormal infrastructure behaviour,
investigate incidents using collected evidence, and perform safe,
auditable responses.

------------------------------------------------------------------------

## Table of Contents

-   [Overview](#overview)
-   [Objectives](#objectives)
-   [Key Capabilities](#key-capabilities)
-   [Technology Stack](#technology-stack)
-   [Architecture](#architecture)
-   [Machine Learning Approach](#machine-learning-approach)
-   [Monitoring and Data Collection](#monitoring-and-data-collection)
-   [Repository Structure](#repository-structure)
-   [Getting Started](#getting-started)
-   [Development Status](#development-status)
-   [Planned Improvements](#planned-improvements)
-   [Disclaimer](#disclaimer)

## Overview

Modern infrastructure environments generate large volumes of metrics and
operational events. Detecting unusual behaviour early and responding
consistently can be challenging when monitoring, incident tracking, and
operational actions are spread across separate tools.

This project aims to address that challenge through a modular AIOps
platform that:

1.  Collects infrastructure metrics from monitored environments.
2.  Analyses metric behaviour using rule-based checks and machine
    learning.
3.  Supports incident creation and evidence tracking.
4.  Provides actionable recommendations for investigation.
5.  Introduces controlled remediation workflows with human approval and
    auditability.

The platform is under active development. Planned capabilities are
clearly distinguished from implemented components.

## Objectives

-   Build a practical infrastructure monitoring and operations platform.
-   Apply anomaly-detection techniques to infrastructure time-series
    data.
-   Connect detected anomalies with incident records and supporting
    evidence.
-   Keep monitoring data separated by source and environment.
-   Design safe automation with approval, verification, and audit
    trails.
-   Establish a foundation for future cloud and container integrations.

## Key Capabilities

### Infrastructure monitoring

-   Prometheus-based metrics collection and querying.
-   Node Exporter for Linux/WSL2 metrics.
-   Windows Exporter for Windows host metrics.
-   Grafana for monitoring visualisation.

### Backend and incident management

-   FastAPI backend.
-   Infrastructure resource management APIs.
-   Incident management APIs.
-   Incident evidence support.
-   PostgreSQL persistence.

### Machine learning experimentation

-   Scikit-learn-based anomaly detection.
-   Isolation Forest experimentation using the PSM benchmark dataset.
-   Real infrastructure metric collection for further evaluation.
-   Separate handling of benchmark datasets and environment-specific
    metrics.

### Safe remediation --- planned

The intended remediation design includes explicitly allowlisted actions,
human approval before execution, pre- and post-action health checks,
execution results, and audit logging. Unrestricted autonomous command
execution is not an objective.

## Technology Stack

  Area                         Technologies
  ---------------------------- ---------------------------------
  Backend                      Python, FastAPI
  Database                     PostgreSQL
  Monitoring                   Prometheus
  Visualisation                Grafana
  Exporters                    Node Exporter, Windows Exporter
  Machine Learning             Scikit-learn, Isolation Forest
  Data Processing              Pandas, NumPy
  Containers                   Docker, Docker Compose
  Frontend                     Next.js
  Version Control / CI         Git, GitHub Actions
  Future infrastructure work   AWS, Terraform, Kubernetes

Technologies listed under future infrastructure work represent the
intended direction and may not yet be integrated.

## Architecture

``` text
                +-----------------------------+
                |     Monitored Environments  |
                |  Windows Host / Linux WSL2  |
                +--------------+--------------+
                               |
                         Exporter Metrics
                               |
                +--------------v--------------+
                |          Prometheus         |
                +--------------+--------------+
                               |
                      Metrics Queries / API
                               |
                +--------------v--------------+
                |       AIOps Backend         |
                |          FastAPI            |
                +------+----------------------+
                       |
             +---------+----------+
             |                    |
    +--------v--------+  +--------v---------+
    | PostgreSQL      |  | ML / Analytics   |
    | Infrastructure  |  | Isolation Forest |
    | Incidents       |  | Anomaly Analysis |
    | Evidence        |  +------------------+
    +-----------------+
                       |
              +--------v---------+
              | Operations UI    |
              | Next.js          |
              +------------------+

     Planned: Human-approved remediation,
              verification and audit trail
```

This is a conceptual view of the evolving project. Not every component
or integration is complete.

## Machine Learning Approach

The project includes an Isolation Forest experiment using the PSM
(Pattern Recognition and Machine Learning) dataset.

The experimental workflow includes: - Dataset inspection and
preprocessing. - Missing-value handling. - Feature scaling. - Isolation
Forest model training. - Threshold exploration and evaluation. - Saving
preprocessing and model artifacts. - Testing inference with sample
feature inputs.

**Important:** The PSM benchmark model uses its own feature schema. It
is an experimental benchmark and is not directly interchangeable with
metrics collected from Windows or Linux/WSL2 hosts. Real infrastructure
metrics are being collected separately so that suitable features,
labels, baselines, and evaluation methods can be developed.

## Monitoring and Data Collection

The current monitoring setup uses Docker Compose to run Prometheus, Node
Exporter, and Grafana. Windows host metrics are exposed through Windows
Exporter.

Linux metrics currently come from the Docker Desktop / WSL2 environment
used for development. They should not be interpreted as measurements
from an independent remote Linux server.

Current Linux/WSL2 collection work includes: - CPU utilisation
percentage. - Memory utilisation percentage. - Network receive
throughput. - Network transmit throughput.

Filesystem metrics are excluded from the current Linux dataset until a
valid host filesystem mount is configured and verified.

Windows and Linux/WSL2 measurements are kept in separate datasets
because they represent different environments and metric sources.

## Repository Structure

The repository is organised into application, infrastructure,
monitoring, and machine-learning areas. The structure may evolve as
development continues.

``` text
aiops-platform/
├── apps/
│   └── backend/              # FastAPI application
├── infrastructure/
│   └── docker/               # Docker Compose monitoring setup
├── monitoring/
│   └── prometheus/           # Prometheus configuration
├── ml/
│   ├── data/                 # Datasets and collected metrics
│   ├── models/               # Model and preprocessing artifacts
│   ├── inference/            # Model inference utilities
│   └── preprocessing/        # Data collection and preprocessing
└── README.md
```

This is a high-level view; consult the repository for the exact current
file layout.

## Getting Started

### Prerequisites

-   Git
-   Python 3.10 or later (use the version configured by the project)
-   Docker Desktop with Docker Compose
-   Required local ports available for the monitoring services

### 1. Clone the repository

``` bash
git clone url
cd aiops-platform
```

Replace the placeholder with the actual repository URL.

### 2. Start the monitoring stack

From the project root:

``` powershell
docker compose -f infrastructure\docker\monitoring-compose.yml up -d
```

Check service status:

``` powershell
docker compose -f infrastructure\docker\monitoring-compose.yml ps
```

### 3. Access monitoring services

When running locally with the current configuration:

  Service                    URL
  -------------------------- -------------------------------
  Prometheus                 http://localhost:9090
  Grafana                    http://localhost:3000
  Node Exporter metrics      http://localhost:9100/metrics
  Windows Exporter metrics   http://localhost:9182/metrics

Availability depends on the local Docker and exporter configuration.

### 4. Run the backend

Create and activate a virtual environment, install the backend
dependencies, then run from `apps/backend`:

``` powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

API documentation:

``` text
http://localhost:8000/docs
```

The command assumes the backend virtual environment and dependencies
have already been configured.

## Development Status

  -----------------------------------------------------------------------
  Component                           Status
  ----------------------------------- -----------------------------------
  FastAPI backend foundation          Implemented

  Infrastructure and incident APIs    Implemented

  PostgreSQL integration              Implemented

  Prometheus monitoring stack         Implemented for local development

  Windows / Linux-WSL2 metric         Verified in local environment
  visibility                          

  PSM Isolation Forest experiment     Implemented as a benchmark
                                      experiment

  Real Windows metrics collection     Initial collection completed

  Linux/WSL2 metrics collection       Collector under development

  Production-ready anomaly detection  Not yet completed

  ML-powered incident recommendations In progress / planned

  Human-approved remediation workflow Planned

  AWS / Terraform / Kubernetes        Planned
  deployment                          
  -----------------------------------------------------------------------

## Planned Improvements

-   Expand real infrastructure metric collection over longer periods.
-   Add controlled workload scenarios and reliable anomaly labels.
-   Evaluate models using validation data and appropriate anomaly
    metrics.
-   Develop source-aware feature engineering for Windows and Linux.
-   Integrate anomaly results with incident creation and evidence.
-   Add operational dashboards and alerting.
-   Implement allowlisted remediation with human approval and
    post-action verification.
-   Add comprehensive automated tests and CI checks.
-   Explore deployment to AWS and Kubernetes using Infrastructure as
    Code.

## Disclaimer

This repository is an active engineering project for learning,
experimentation, and practical implementation of DevOps and AIOps
concepts. It is not currently presented as a production-ready monitoring
or automated remediation product. Validate operational actions in a safe
test environment before using similar approaches in real infrastructure.

------------------------------------------------------------------------

**Project focus:** Building a practical bridge between DevOps, Cloud
Operations, Machine Learning, and intelligent incident response.
