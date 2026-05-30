# StreamFlow — Real-time Event Pipeline on AWS

> A production-grade cloud engineering project demonstrating end-to-end infrastructure automation, containerised microservices, and observability on AWS.

[![CI/CD](https://github.com/YOUR_USERNAME/streamflow/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/YOUR_USERNAME/streamflow/actions)
[![Terraform](https://img.shields.io/badge/Terraform-1.7-purple?logo=terraform)](https://terraform.io)
[![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python)](https://python.org)
[![Kubernetes](https://img.shields.io/badge/Kubernetes-1.29-blue?logo=kubernetes)](https://kubernetes.io)

---

## Architecture

```
API Gateway / SDK
      │
      ▼
Kinesis Data Streams  ──────────────────────────────────────┐
      │                                                      │
      ▼                                                      ▼
Lambda (pre-filter)         EKS Worker Pods (consumer)     DLQ
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
               RDS Postgres    S3 (raw)        ElastiCache
                               S3 (processed)    Redis
                    │
                    ▼
            Prometheus + Grafana
```

**Key design decisions:**
- **Kinesis over SQS** — ordered, replayable event stream with configurable retention
- **EKS with HPA** — worker pods scale horizontally based on CPU/memory pressure
- **IRSA** — no static AWS credentials; pods use IAM roles via service account annotations
- **S3 partitioned by date/event-type** — Athena/Glue compatible for ad-hoc analytics
- **Secrets Manager** — database credentials auto-rotated, injected at runtime

---

## Tech Stack

| Layer | Technology |
|---|---|
| Infrastructure as Code | Terraform 1.7, modular layout |
| Container orchestration | AWS EKS 1.29, Helm 3 |
| Event streaming | AWS Kinesis Data Streams |
| Application | Python 3.12, boto3, psycopg2, redis-py |
| Database | AWS RDS PostgreSQL 15 |
| Cache | AWS ElastiCache Redis 7 |
| Object storage | AWS S3 with lifecycle policies |
| Observability | Prometheus, Grafana, CloudWatch |
| CI/CD | GitHub Actions (lint → plan → apply → deploy) |

---

## Project Structure

```
streamflow/
├── terraform/
│   ├── main.tf                   # Root module: Kinesis, module calls
│   ├── variables.tf
│   ├── outputs.tf
│   ├── modules/
│   │   ├── vpc/                  # VPC, subnets, NAT gateways
│   │   ├── eks/                  # EKS cluster, node groups, IAM roles
│   │   ├── rds/                  # PostgreSQL with Secrets Manager
│   │   ├── elasticache/          # Redis cluster
│   │   └── s3/                   # Buckets with encryption + lifecycle
│   └── environments/
│       ├── dev/terraform.tfvars
│       └── prod/terraform.tfvars
│
├── app/
│   ├── producer/                 # Generates synthetic events → Kinesis
│   │   ├── producer.py
│   │   ├── Dockerfile
│   │   └── requirements.txt
│   └── consumer/                 # Reads Kinesis → enriches → RDS + S3
│       ├── consumer.py           # Exposes /metrics for Prometheus
│       ├── Dockerfile
│       └── requirements.txt
│
├── kubernetes/
│   └── helm/
│       └── streamflow-worker/    # Helm chart: Deployment + HPA + ServiceAccount
│
├── monitoring/
│   └── prometheus/
│       ├── prometheus.yml        # Scrape config with pod auto-discovery
│       └── rules/alerts.yaml    # Throughput, error rate, latency alerts
│
└── .github/
    └── workflows/ci-cd.yml       # Full pipeline: test → build → tf plan/apply → deploy
```

---

## Getting Started

### Prerequisites

- AWS CLI v2, configured with a profile that has AdministratorAccess (for initial setup)
- Terraform ≥ 1.7
- kubectl
- Helm ≥ 3.12
- Docker
- Python 3.12+

### 1. Bootstrap remote state

```bash
# Create the S3 bucket and DynamoDB table for Terraform state
aws s3api create-bucket \
  --bucket streamflow-tfstate \
  --region us-east-1

aws dynamodb create-table \
  --table-name streamflow-tfstate-lock \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST
```

### 2. Deploy infrastructure

```bash
cd terraform
terraform init
terraform plan -var-file=environments/dev/terraform.tfvars
terraform apply -var-file=environments/dev/terraform.tfvars
```

### 3. Connect kubectl to EKS

```bash
aws eks update-kubeconfig \
  --name streamflow-dev \
  --region us-east-1
kubectl get nodes   # verify
```

### 4. Deploy the worker with Helm

```bash
helm upgrade --install streamflow-worker \
  kubernetes/helm/streamflow-worker \
  --namespace streamflow \
  --create-namespace \
  --set image.tag=latest
```

### 5. Run locally (no AWS needed) with LocalStack

```bash
# Start LocalStack
pip install localstack awscli-local
localstack start -d

# Create local Kinesis stream
awslocal kinesis create-stream \
  --stream-name streamflow-events-dev \
  --shard-count 1

# Run producer
export KINESIS_STREAM_NAME=streamflow-events-dev
export AWS_ENDPOINT_URL=http://localhost:4566
python app/producer/producer.py
```

---

## CI/CD Pipeline

Every push to `main` runs:

1. **Lint & Test** — `ruff` + `pytest` with coverage report
2. **Terraform Validate** — `fmt`, `init`, `validate`
3. **Docker Build & Push** — multi-stage build → ECR (SHA-tagged)
4. **Terraform Plan** — posts diff as a PR comment
5. **Terraform Apply** — requires Environment approval in GitHub
6. **Helm Deploy** — rolls out new image tag to EKS, verifies rollout

---

## Observability

Consumer pods expose Prometheus metrics at `:9090/metrics`:

| Metric | Type | Description |
|---|---|---|
| `streamflow_events_processed_total` | Counter | Events processed, by type and status |
| `streamflow_event_processing_seconds` | Histogram | Per-event processing latency |

Alerts fire for:
- Throughput < 1 event/s for 5 minutes
- Error rate > 5% for 2 minutes
- p99 latency > 1 second for 5 minutes
- Worker pod crash-looping

---

## Cost Estimate (dev environment)

| Resource | Monthly cost |
|---|---|
| EKS cluster | ~$73 |
| 2× t3.medium nodes | ~$60 |
| RDS db.t3.micro | ~$15 |
| ElastiCache cache.t3.micro | ~$12 |
| Kinesis (1 shard) | ~$11 |
| S3 + data transfer | ~$2 |
| **Total** | **~$173/month** |

> Use LocalStack for local development to avoid AWS costs entirely.

---

## What I Built / Learnt

- Authored **5 reusable Terraform modules** covering networking, compute, storage, and caching
- Configured **EKS with IRSA** for secretless pod-level AWS authentication
- Implemented **Kinesis consumer with checkpointing** and dead-letter queue pattern
- Built a **multi-stage GitHub Actions pipeline** with plan-on-PR and approval gates
- Exposed **Prometheus metrics** from a Python service with custom counters and histograms
- Applied **security best practices**: encrypted storage, non-root containers, read-only root FS

---

## License

MIT
