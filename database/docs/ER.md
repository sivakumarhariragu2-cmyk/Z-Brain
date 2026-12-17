# Entity-relationship diagram

SAMPLE seed data uses fictional companies **Northstar Logistics** and **Cedar Health Clinics**.

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERS : has
    PROFILES ||--o{ ORGANIZATION_MEMBERS : joins
    ORGANIZATIONS ||--o{ DOCUMENTS : owns
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versions
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : splits
    DOCUMENTS ||--o{ INGESTION_JOBS : tracked_by
    ORGANIZATIONS ||--o{ CLAIMS : owns
    CLAIMS ||--o{ CLAIM_VERSIONS : versions
    CLAIMS ||--o{ CLAIM_LIFECYCLE_EVENTS : history
    CLAIM_VERSIONS ||--o{ EVIDENCE_SPANS : cites
    DOCUMENT_VERSIONS ||--o{ EVIDENCE_SPANS : located_in
    CLAIM_VERSIONS ||--o{ CONTRADICTIONS : involved_in
    CONTRADICTIONS ||--o{ CONTRADICTION_REVIEWS : reviewed
    CLAIMS ||--o{ CLAIM_DEPENDENCIES : from
    CLAIMS ||--o{ CLAIM_DEPENDENCIES : to
    ORGANIZATIONS ||--o{ DECISIONS : owns
    DECISIONS ||--o{ DECISION_LINKS : links
    ORGANIZATIONS ||--o{ SIMULATIONS : owns
    SIMULATIONS ||--o{ SIMULATION_CHANGES : proposes
    SIMULATIONS ||--o{ SIMULATION_IMPACTS : reports
    ORGANIZATIONS ||--o{ KNOWLEDGE_QUERIES : asks
    KNOWLEDGE_QUERIES ||--o{ KNOWLEDGE_ANSWERS : answered
    KNOWLEDGE_ANSWERS ||--o{ ANSWER_CITATIONS : cites
    ORGANIZATIONS ||--o{ FEEDBACK_EVENTS : learns_from
    ORGANIZATIONS ||--o{ KNOWLEDGE_GAPS : records
    KNOWLEDGE_GAPS ||--o{ KNOWLEDGE_DEBT_ITEMS : billed_as
    KNOWLEDGE_GAPS ||--o{ GAP_INTERVIEWS : scheduled
    GAP_INTERVIEWS ||--o{ INTERVIEW_QUESTIONS : contains
    INTERVIEW_QUESTIONS ||--o{ INTERVIEW_RESPONSES : answered
    ORGANIZATIONS ||--o{ EMBEDDINGS : indexes

    ORGANIZATIONS {
        uuid id PK
        text slug UK
    }
    CLAIMS {
        uuid id PK
        uuid org_id FK
        text claim_key
        enum lifecycle_status
        uuid current_version_id FK
    }
    CLAIM_VERSIONS {
        uuid id PK
        uuid claim_id FK
        int version_number
        text statement
        timestamptz valid_from
        timestamptz valid_until
    }
    DOCUMENTS {
        uuid id PK
        uuid org_id FK
        text content_sha256
        uuid current_version_id FK
    }
    EVIDENCE_SPANS {
        uuid id PK
        uuid claim_version_id FK
        uuid document_version_id FK
        int char_start
        int char_end
        text excerpt_sha256
        boolean integrity_ok
    }
    CONTRADICTIONS {
        uuid id PK
        uuid claim_version_a_id FK
        uuid claim_version_b_id FK
        enum status
        enum severity
    }
    EMBEDDINGS {
        uuid id PK
        uuid org_id FK
        enum owner_type
        uuid owner_id
        vector embedding
    }
```

## Cardinality (short)

- Organization : members = **1:N**
- Document : versions = **1:N**; at most one `current_version_id`
- Claim : versions = **1:N**; at most one current version
- Claim version : evidence spans = **1:N**
- Claim A / Claim B contradiction = **N:M** via `contradictions` with a canonical unique pair
- Claim : dependencies = **N:M** via `claim_dependencies`
- Answer : claim versions = **N:M** via `answer_citations`
