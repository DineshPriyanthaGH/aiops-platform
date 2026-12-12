# Intelligent Cloud Operations & Automated Incident Management Platform (AIOps)

> **Status:** In Active Development  
> **Focus:** DevOps | Cloud Operations | AIOps | MLOps | Incident Management

An AI-assisted infrastructure operations platform designed to bring infrastructure monitoring, anomaly detection, incident management, and controlled remediation into one unified workflow.

The project explores how machine learning and automation can help operational teams identify abnormal infrastructure behaviour, investigate incidents using collected evidence, and perform safe, auditable responses.

---

##  Table of Contents

- [Overview](#overview)
- [Objectives](#objectives)
- [Key Features](#key-features)
- [Technology Stack](#technology-stack)
- [System Architecture](#system-architecture)
- [Machine Learning Approach](#machine-learning-approach)
- [Monitoring and Data Collection](#monitoring-and-data-collection)
- [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
- [Development Status](#development-status)
- [Roadmap](#roadmap)
- [Disclaimer](#disclaimer)

---

## Overview

Modern infrastructure environments generate large volumes of metrics and operational events. Detecting unusual behaviour early and responding consistently can be challenging when monitoring, incident tracking, and operational actions are spread across separate tools.

This project aims to address that challenge through a modular AIOps platform that:

1. Collects infrastructure metrics from monitored environments.
2. Analyses metric behaviour using rule-based checks and machine learning.
3. Supports incident creation and evidence tracking.
4. Provides actionable recommendations for investigation.
5. Introduces controlled remediation workflows with human approval and auditability.

The platform is currently under active development.

---

##  Objectives

- Build a practical infrastructure monitoring and operations platform.
- Apply anomaly-detection techniques to infrastructure time-series data.
- Connect detected anomalies with incident records and supporting evidence.
- Keep monitoring data separated by source and environment.
- Design safe automation with approval, verification, and audit trails.
- Establish a foundation for future cloud and container integrations.

---

##  Key Features

### 1. Infrastructure Monitoring

- Prometheus-based metrics collection and querying.
- Node Exporter for Linux/WSL2 metrics.
- Windows Exporter for Windows host metrics.
- Grafana for monitoring visualisation.

### 2. Backend and Incident Management

- REST API development using FastAPI.
- Infrastructure resource management APIs.
- Incident management APIs.
- Incident evidence support.
- PostgreSQL persistence.

### 3. Machine Learning-Based Anomaly Detection

- Scikit-learn-based anomaly detection.
- Isolation Forest experimentation using the PSM benchmark dataset.
- Real infrastructure metric collection for further evaluation.
- Separate handling of benchmark datasets and environment-specific metrics.

### 4. Intelligent Incident Response

Planned capabilities:

- Anomaly-based incident identification.
- Evidence-based incident investigation.
- Intelligent remediation recommendations.
- Allowlisted remediation actions.
- Human approval before execution.
- Post-remediation health verification.
- Execution history and audit logging.

---

##  Technology Stack

| Category | Technologies |
|---|---|
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| Monitoring | Prometheus |
| Visualisation | Grafana |
| Infrastructure Exporters | Node Exporter, Windows Exporter |
| Machine Learning | Scikit-learn, Isolation Forest |
| Data Processing | Pandas, NumPy |
| Containerisation | Docker, Docker Compose |
| Frontend | Next.js |
| Version Control | Git, GitHub |
| CI/CD | GitHub Actions |
| Future Cloud Infrastructure | AWS, Terraform, Kubernetes |

*Technologies listed under future infrastructure work represent the intended direction and may not yet be integrated.*

---

## System Architecture

```text
                +-----------------------------+
                |     Monitored Environments  |
                |                             |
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
