# Logi-Global Sync Engine: Architectural Showcase

**A Geo-aware, GDPR-compliant, Zero-Trust Peripheral Synchronization Framework.**

---

## 📑 1. The Logitech Challenge: Problem vs. Solution

This project is a high-fidelity simulation of a global synchronization backend for hardware peripherals (**G HUB**, **Logi Options+**). It addresses four critical business challenges:

| **Business Challenge** | **Technical Solution** | **User Impact** |
| :--- | :--- | :--- |
| **Data Residency (GDPR):** Users travel globally, but data laws (EU/CH vs US) require strict physical residency. | **Geo-aware Edge Routing:** 307-Redirects ensure data is always processed in the legally compliant region. | Seamless global roaming for pro-gamers without legal risk for Logitech. |
| **The "Settings Reset" Bug:** Syncing across multiple PCs often causes race conditions where new settings are overwritten by old ones. | **Optimistic Locking:** Version-check logic in DynamoDB prevents accidental overwrites during concurrent syncs. | Users never lose their custom DPI or Lighting profiles when switching machines. |
| **Enterprise Security (Shadow IT):** Corporate IT blocks sync tools because macros can contain passwords/secrets. | **Enterprise Privacy Filter:** Automatically redacts the `macros` field for corporate IDs while allowing lighting/DPI sync. | Safe, IT-approved usage of Logitech hardware in professional corporate environments. |
| **Unstable Connectivity:** Hardware is often used in offline or high-latency environments (LAN parties/Tournaments). | **Failover Sync Queue:** Local-first queuing with automated background "replay" once connectivity is restored. | Zero-loss sync experience even in the most demanding network environments. |

---

## 🏗️ 2. System Architecture Deep-Dive

```mermaid
graph TD
    subgraph "Global Edge (Route 53)"
        DNS[User Request] -->|Geolocation| R53{Route 53}
    end

    subgraph "Regional Endpoint (US / EU)"
        R53 -->|HTTPS| GR[Geo-Router Lambda]
        GR -->|1. Fetch HMAC Key| SM[(AWS Secrets Manager)]
        GR -->|2. Verify Logi ID| SSO[SSO Simulation]
        GR -->|3. Check Residency| COMP{Compliance Logic}
    end

    COMP -->|Misrouted| REDIR[307 Redirect to Correct Region]
    COMP -->|Compliant| SYNC[Sync Profile Lambda]

    subgraph "Data Storage Layer"
        SYNC -->|Enterprise| PRIV[Privacy Filter: Redact Macros]
        SYNC -->|Standard User| GDB[(DynamoDB Global Table)]
        SYNC -->|Sovereign User| SDB[(Regional Sovereign Silo)]
        SYNC -->|Offline/Fail| Q[SQS Failover Queue]
    end

    GDB <-->|Bidirectional Replication| GDB_EU[(DynamoDB Global Table - EU)]
    
    subgraph "Observability"
        SYNC --> CW[CloudWatch Metrics]
        CW --> DASH[LIGHTSYNC Dashboard]
    end
```

### **ASCII Architecture Overview**
```text
                                  +-----------------------+
                                  |    Global Edge        |
                                  |    (Route 53)         |
                                  +-----------+-----------+
                                              |
                                     [ Geolocation DNS ]
                                              v
      +---------------------------------------+---------------------------------------+
      |                               Regional Endpoint                               |
      |                            (us-east-1 / eu-central-1)                         |
      +---------------------------------------+---------------------------------------+
                                              |
                                              v
      +---------------------------------------+---------------------------------------+
      |                           Geo-Router Lambda (WAF/Auth)                        |
      |  +-----------------------+    +-----------------------+    +---------------+  |
      |  | Fetch HMAC Secret Key |<---| AWS Secrets Manager   |    | Verify Logi ID |  |
      |  +-----------------------+    +-----------------------+    +---------------+  |
      +---------------------------------------+---------------------------------------+
                                              |
                                              v
                              +---------------+---------------+
                              |      Compliance Logic         |
                              +---------------+---------------+
                                      |               |
                         [ Misrouted ]|               |[ Compliant ]
                                      v               v
                        +-------------+-----+   +-----+-------------+
                        |  307 Redirect to  |   |    Sync Profile   |
                        |  Correct Region   |   |       Lambda      |
                        +-------------------+   +-----+-------------+
                                                      |
                                                      v
      +---------------------------------------+---------------------------------------+
      |                              Data Storage Layer                               |
      +-------+-----------------------+-----------------------+-----------------------+
              |                       |                       |                       |
      [ Enterprise ]          [ Standard User ]        [ Sovereign User ]      [ Offline/Fail ]
              v                       v                       v                       v
      +-------+-------+       +-------+-------+       +-------+-------+       +-------+-------+
      | Privacy Filter|       | DynamoDB      |       | Regional      |       | SQS Failover  |
      | (Redact Macros)       | Global Table  |       | Sovereign Silo|       | Sync Queue    |
      +---------------+       +-------+-------+       +---------------+       +---------------+
                                      ^
                                      | [ Bi-directional Replication ]
                                      v
                              +-------+-------+
                              | DynamoDB      |
                              | (Other Region)|
                              +---------------+
```

### **A. Multi-Region Edge Routing**
The system is deployed across `us-east-1` and `eu-central-1`. 
*   **Geolocation Routing:** Uses AWS Route 53 to direct traffic to the nearest regional endpoint.
*   **The Compliance Gatekeeper (`geo_router.py`):** Every request is inspected for its country of origin. If a user is "misrouted," the router issues a **307 Temporary Redirect**.

### **B. Data Residency & Sovereignty**
*   **Global Tables:** Standard user profiles are replicated globally for low-latency access.
*   **Sovereign Silos:** For high-compliance users (`SOVEREIGN` status), data is stored in **Regional-Only Tables** that never cross borders, providing 100% data sovereignty.

### **C. Secure Infrastructure Management**
*   **Terraform Remote State:** Uses an S3 backend with DynamoDB locking to ensure consistent and safe infrastructure deployments.
*   **AWS Secrets Manager Integration:** Cryptographic keys are dynamically fetched at runtime, ensuring no hardcoded secrets exist in the codebase.

---

## 🌟 3. Advanced Feature Set

### **I. Zero-Trust Security Posture**
*   **Logi ID SSO:** Unified identity simulation requiring Bearer tokens.
*   **HMAC Signing:** Every request is signed with an `X-Logi-Signature` (SHA256 HMAC of the token). This ensures that requests originate from verified Logitech hardware and have not been tampered with.
*   **Secrets-Backed Verification:** The signature is verified using a high-entropy secret key managed by **AWS Secrets Manager**.

---

## 🚀 4. CI/CD Pipeline
The project includes a comprehensive automation suite via **GitHub Actions**:
*   **Quality Gate:** Automated `flake8` linting and `Bandit` security scanning.
*   **Infrastructure CI:** `Terraform fmt` and `validate` ensure IaC consistency.
*   **Functional Testing:** Cross-region integration tests running against **Moto** simulations.
*   **Deployment CD:** Automated packaging of Lambda artifacts and S3-backed deployments.

---

## 📊 5. Observability & LIGHTSYNC
The system treats "Style" as a metric.
*   **LIGHTSYNC Metrics:** Emits real-time data on user aesthetics (Brightness, Color Mode) to CloudWatch.
*   **Operational Dashboards:** Tracks p99 latency, compliance redirect rates, and conflict frequency (409 errors) to proactively identify syncing loops.

---

## 🛠️ 6. Operational Playbook: See it in Action

To demonstrate the system's maturity, we have provided an **Offline Integration Harness** that allows for full verification without AWS costs.

### **Step 1: Environment Setup**
```bash
cd tests/local-dev
docker-compose up -d  # Launches Local DynamoDB
```

### **Step 2: Start the API Simulator**
The API Simulator mimics AWS API Gateway and handles the "Logi ID" and "Zero-Trust" verification.
```bash
python3 local_api.py
```

### **Step 3: Run the Master Verification Suite**
This script performs a full end-to-end battery of tests covering every feature.
```bash
python3 verify_all.py
```

---

## 🛠️ 7. Technical Stack
- **Compute:** AWS Lambda (Python 3.12)
- **Database:** DynamoDB (Global Tables & Regional Silos)
- **IAC:** Terraform (S3 Backend + Remote State)
- **Security:** AWS Secrets Manager, HMAC-SHA256, Bandit
- **Testing:** Moto, Flask, Docker, Pytest
- **CI/CD:** GitHub Actions
