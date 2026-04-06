# Logi-Global Sync Engine

Geo-aware, GDPR-compliant, low-latency hardware profile synchronization system spanning `us-east-1` and `eu-central-1`.

---

## Architecture

```
User Request
    │
    ▼
Route 53 (Geolocation Routing)
    ├── EU continent  ──► eu-central-1 endpoint
    ├── NA continent  ──► us-east-1 endpoint
    └── Default       ──► us-east-1 endpoint
    │
    ▼
Lambda: geo_router.py
    ├── Reads CloudFront-Viewer-Country header
    ├── Classifies EU / US residency
    ├── If misrouted (e.g. VPN) → 307 redirect + compliance log
    └── Attaches residency_context for downstream writes
    │
    ▼
DynamoDB Global Table: logi-hardware-profiles
    ├── Write in correct home region (EU → Frankfurt, US → Virginia)
    └── Automatic bidirectional replication (~100–500ms typical)
    │
    ▼
CloudWatch Dashboard
    ├── US→EU replication latency (avg + p99)
    ├── EU→US replication latency (avg + p99)
    ├── Lambda duration per region
    └── Error rates + active alarms
```

---

## Repository Structure

```
logi-global-sync-engine/
├── terraform/
│   ├── providers.tf              # Aliased AWS providers (us-east-1, eu-central-1)
│   ├── main.tf                   # VPC modules + IAM
│   ├── modules/vpc/main.tf       # Reusable VPC module
│   ├── dynamodb-global/main.tf   # Global Table definition
│   └── route53/main.tf           # Geolocation DNS + health checks
├── lambda/
│   └── geo_router.py             # Country detection + compliance redirect
├── monitoring/
│   └── cloudwatch_dashboard.json # Side-by-side replication latency dashboard
└── README.md
```

---

## Phase 1 — Multi-Region Infrastructure

Two identical VPCs deployed via a reusable module, instantiated with aliased providers:

| Region        | CIDR         | AZs          |
|---------------|--------------|--------------|
| us-east-1     | 10.0.0.0/16  | us-east-1a/b |
| eu-central-1  | 10.1.0.0/16  | eu-central-1a/b |

Each VPC includes: 2 public subnets, internet gateway, route table, and an app security group (443 ingress only).

---

## Phase 2 — DynamoDB Global Table

**Table:** `logi-hardware-profiles`  
**Keys:** `user_id` (PK) + `profile_id` (SK)  
**GSI:** `residency-index` on `data_residency` (EU | US)

**Item schema:**
```json
{
  "user_id":        "usr_abc123",
  "profile_id":     "profile_001",
  "data_residency": "EU",
  "macros":         { "key1": "action1" },
  "lighting":       { "zone": "red", "brightness": 80 },
  "settings":       { "dpi": 1600, "polling_rate": 1000 },
  "updated_at":     "2026-04-06T00:00:00Z"
}
```

**Replication flow:**
1. EU user write hits Frankfurt replica → DynamoDB streams capture the change
2. Global Table engine replicates to Virginia within ~100–500ms
3. Conflict resolution: last-writer-wins (DynamoDB default)
4. `data_residency` attribute is application-enforced — EU writes always originate in Frankfurt

---

## Phase 3 — Geo-Intelligent Router

**Route 53** routes by continent. **Lambda** enforces compliance:

- Reads `CloudFront-Viewer-Country` header (set by CloudFront)
- EU countries (all 30 EEA members) → must be served from `eu-central-1`
- If request lands in wrong region (VPN bypass): logs `COMPLIANCE_MISROUTE` + returns HTTP 307 to correct endpoint
- Passes `residency_context` to downstream services for correct DynamoDB write region

---

## Phase 4 — CloudWatch Dashboard

Dashboard: `logi-global-sync-dashboard`

| Widget | Metric | Purpose |
|--------|--------|---------|
| US→EU Replication | `DynamoDB/ReplicationLatency` (ReceivingRegion=eu-central-1) | Prove EU data freshness |
| EU→US Replication | `DynamoDB/ReplicationLatency` (ReceivingRegion=us-east-1) | Prove US data freshness |
| Lambda Duration US | `Lambda/Duration` p99 | Request latency Virginia |
| Lambda Duration EU | `Lambda/Duration` p99 | Request latency Frankfurt |
| Error Rates | `DynamoDB/SystemErrors`, `Lambda/Errors` | Reliability signal |
| Alarm Panel | CloudWatch Alarms | Operational awareness |

---

## Deployment Workflow

### Prerequisites
- AWS CLI configured with credentials for both regions
- Terraform >= 1.5
- A registered domain in Route 53

### Steps

**1. Initialize Terraform**
```bash
cd terraform
terraform init
```

**2. Deploy VPCs + IAM (both regions)**
```bash
terraform apply -target=module.vpc_us -target=module.vpc_eu -target=aws_iam_role.lambda_exec
```

**3. Deploy DynamoDB Global Table**
```bash
cd dynamodb-global
terraform init && terraform apply
```

**4. Configure DNS routing**
```bash
cd ../route53
terraform apply \
  -var="domain_name=logi-sync.example.com" \
  -var="us_endpoint=us.api.logi-sync.example.com" \
  -var="eu_endpoint=eu.api.logi-sync.example.com"
```

**5. Deploy Lambda (both regions)**
```bash
# Package
zip geo_router.zip lambda/geo_router.py

# Deploy to us-east-1
aws lambda create-function \
  --function-name logi-geo-router \
  --runtime python3.12 \
  --handler geo_router.lambda_handler \
  --role <lambda_role_arn> \
  --zip-file fileb://geo_router.zip \
  --environment "Variables={EU_ENDPOINT=https://eu.api.logi-sync.example.com,US_ENDPOINT=https://us.api.logi-sync.example.com}" \
  --region us-east-1

# Deploy to eu-central-1 (same command, different region)
aws lambda create-function ... --region eu-central-1
```

**6. Create CloudWatch Dashboard**
```bash
aws cloudwatch put-dashboard \
  --dashboard-name logi-global-sync-dashboard \
  --dashboard-body file://monitoring/cloudwatch_dashboard.json \
  --region us-east-1
```

**7. Observe replication metrics**
```bash
aws cloudwatch get-metric-statistics \
  --namespace AWS/DynamoDB \
  --metric-name ReplicationLatency \
  --dimensions Name=TableName,Value=logi-hardware-profiles Name=ReceivingRegion,Value=eu-central-1 \
  --start-time $(date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%SZ) \
  --end-time $(date -u +%Y-%m-%dT%H:%M:%SZ) \
  --period 60 \
  --statistics Average \
  --region us-east-1
```

---

## Engineering Standards

- **Least-privilege IAM** — Lambda role scoped to single table, specific actions only
- **GDPR enforcement** — EU writes always originate in Frankfurt; misroutes are blocked and logged
- **High availability** — Route 53 health checks with automatic failover on both endpoints
- **Encryption** — DynamoDB server-side encryption enabled; PITR enabled for recovery
- **Observability** — p99 latency tracked per region; compliance events logged to CloudWatch Logs
- **Modular Terraform** — VPC logic in reusable module; instantiated per region via aliased providers
