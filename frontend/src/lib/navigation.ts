export interface NavItem {
  id: string;
  label: string;
  path: string;
  phase: number;
  capabilitySummary: string;
}

export const NAV_ITEMS: NavItem[] = [
  {
    id: "briefing",
    label: "The Briefing",
    path: "/",
    phase: 1,
    capabilitySummary: "Executive knowledge health overview, critical contradictions, and pending reviews.",
  },
  {
    id: "documents",
    label: "Documents",
    path: "/documents",
    phase: 2,
    capabilitySummary: "Feature 1: Intelligent Document Ingestion (PDF, DOCX, TXT, SHA-256 dedup, chunking).",
  },
  {
    id: "claims",
    label: "Claim Ledger",
    path: "/claims",
    phase: 3,
    capabilitySummary: "Features 2 & 9: Structured Claim Ledger & Claim Lifecycle Intelligence.",
  },
  {
    id: "contradictions",
    label: "Contradiction Court",
    path: "/contradictions",
    phase: 4,
    capabilitySummary: "Features 3 & 11: Contradiction Court, The Case Desk & Human Feedback Learning.",
  },
  {
    id: "blast-radius",
    label: "Blast Radius",
    path: "/blast-radius",
    phase: 6,
    capabilitySummary: "Feature 4: Explainable downstream dependency and impact graph.",
  },
  {
    id: "answers",
    label: "Knowledge Answers",
    path: "/answers",
    phase: 5,
    capabilitySummary: "Features 5 & 11: Dispute-Aware Knowledge Answers with citations & feedback.",
  },
  {
    id: "time-machine",
    label: "Time Machine",
    path: "/time-machine",
    phase: 7,
    capabilitySummary: "Feature 6: Point-in-time historical knowledge queries and version diffs.",
  },
  {
    id: "decisions",
    label: "Decision Lineage",
    path: "/decisions",
    phase: 6,
    capabilitySummary: "Feature 7: Connect business decisions to claims, documents, and reviews.",
  },
  {
    id: "simulations",
    label: "Policy Simulation Lab",
    path: "/simulations",
    phase: 8,
    capabilitySummary: "Feature 8: Deterministic + AI-assisted what-if policy impact simulations.",
  },
  {
    id: "evidence",
    label: "Evidence Integrity",
    path: "/evidence",
    phase: 9,
    capabilitySummary: "Feature 10: SHA-256 span integrity, missing sources, and reverification queue.",
  },
  {
    id: "knowledge-debt",
    label: "Knowledge Debt",
    path: "/knowledge-debt",
    phase: 10,
    capabilitySummary: "Feature 12: Transparent Knowledge Debt Score and historical trends.",
  },
  {
    id: "gap-interviews",
    label: "Gap Interviews",
    path: "/gap-interviews",
    phase: 10,
    capabilitySummary: "Feature 13: Identify missing knowledge and convert approved interviews into claims.",
  },
  {
    id: "reviews",
    label: "Reviews & Tasks",
    path: "/reviews",
    phase: 4,
    capabilitySummary: "Features 9 & 11: Claim lifecycle approvals, contradiction reviews & feedback queue.",
  },
  {
    id: "settings",
    label: "Settings",
    path: "/settings",
    phase: 1,
    capabilitySummary: "Organization management, invitations, RBAC roles, and append-only audit logs.",
  },
];
