/**
 * Domain types mirroring the backend's Pydantic contracts.
 *
 * The string-literal unions match the backend's `StrEnum` values exactly,
 * so a status the API could return but the UI has not handled is a
 * compile error rather than a blank cell.
 *
 * Monetary fields follow the API's two-form convention: `*_amount` is an
 * exact decimal **string** for display, `*_amount_minor` is integer paisa
 * for arithmetic. See `@/shared/utils/money`.
 */

// ── Closed vocabularies ──────────────────────────────────────────────

export const RISK_LEVELS = ["low", "medium", "high", "critical"] as const;
export type RiskLevel = (typeof RISK_LEVELS)[number];

export const USER_ROLES = ["analyst", "supervisor", "compliance_officer", "admin"] as const;
export type UserRole = (typeof USER_ROLES)[number];

export const ALERT_STATUSES = [
  "open",
  "in_review",
  "escalated",
  "pending_approval",
  "filed",
  "closed_false_positive",
  "closed_no_action",
] as const;
export type AlertStatus = (typeof ALERT_STATUSES)[number];

export const TXN_TYPES = [
  "cash_deposit",
  "cash_withdrawal",
  "wire_in",
  "wire_out",
  "atm",
  "transfer",
] as const;
export type TxnType = (typeof TXN_TYPES)[number];

export type Channel = "branch" | "atm" | "online" | "agent" | "mobile";

export type Typology =
  | "structuring"
  | "rapid_movement"
  | "high_risk_jurisdiction"
  | "round_amount"
  | "dormant_reactivation"
  | "velocity_spike"
  | "threshold_breach"
  | "income_mismatch"
  | "none";

export type NarrativeStatus =
  | "pending"
  | "generated"
  | "fallback"
  | "guardrail_rejected"
  | "failed";

export type DispositionOutcome = "true_positive" | "false_positive" | "needs_more_info";

/** Role ranks, mirroring the backend. Used for UX gating only. */
const ROLE_RANK: Record<UserRole, number> = {
  analyst: 0,
  supervisor: 1,
  compliance_officer: 2,
  admin: 3,
};

/**
 * Is `role` at least as privileged as `floor`?
 *
 * Presentation only — it decides what to render, never what is allowed.
 * Every endpoint enforces its own role requirement server-side, so a user
 * who bypasses the UI gains nothing.
 */
export function roleAtLeast(role: UserRole, floor: UserRole): boolean {
  return ROLE_RANK[role] >= ROLE_RANK[floor];
}

const SEVERITY_ORDER: Record<RiskLevel, number> = { low: 0, medium: 1, high: 2, critical: 3 };

/** Sort comparator for a severity column. */
export function compareRiskLevel(left: RiskLevel, right: RiskLevel): number {
  return SEVERITY_ORDER[left] - SEVERITY_ORDER[right];
}

// ── Entities ─────────────────────────────────────────────────────────

export interface User {
  readonly user_id: string;
  readonly email: string;
  readonly full_name: string;
  readonly role: UserRole;
  readonly is_active: boolean;
  readonly created_at: string;
  readonly last_login_at: string | null;
}

export interface LoginResponse {
  readonly access_token: string;
  readonly token_type: string;
  readonly expires_in_seconds: number;
  readonly user: User;
}

export interface RuleHit {
  readonly rule_id: string;
  readonly rule_name: string;
  readonly severity: RiskLevel;
  readonly score: number;
  readonly typology: Typology;
  readonly regulation_ref: string;
  /** Structured, rule-specific. Rendered generically — see EvidenceTable. */
  readonly evidence: Record<string, unknown>;
}

/** Queue row. Excludes evidence payloads, which the list view never shows. */
export interface AlertSummary {
  readonly alert_id: string;
  readonly account_no: string;
  readonly customer_id: string;
  readonly created_at: string;
  readonly as_of: string;
  readonly total_score: number;
  readonly risk_level: RiskLevel;
  readonly rule_ids: readonly string[];
  /** Mandatory cash threshold report — a fact, not a suspicion. */
  readonly requires_ctr: boolean;
  /** Suspicion judgement warranting a report. Independent of CTR. */
  readonly requires_str: boolean;
  readonly status: AlertStatus;
  readonly assigned_to: string | null;
  readonly txn_count: number;
}

export interface Narrative {
  readonly id?: string;
  readonly alert_id: string;
  readonly typology: Typology;
  readonly typology_confidence: number;
  readonly summary_en: string;
  readonly summary_bn: string;
  readonly str_draft_en: string;
  readonly recommended_actions: readonly string[];
  readonly status: NarrativeStatus;
  /** Provider and model, or `fallback:template(...)`. Shown to the analyst. */
  readonly model_used: string;
  readonly evidence_hash: string;
  readonly generated_at: string;
  readonly generation_ms: number;
  /** Non-empty means the guardrail rejected the model's draft. */
  readonly guardrail_notes: readonly string[];
}

export interface Disposition {
  readonly id: string;
  readonly outcome: DispositionOutcome;
  readonly rationale: string;
  readonly previous_status: AlertStatus;
  readonly new_status: AlertStatus;
  readonly decided_by: string;
  readonly created_at: string;
}

/** Full case file. */
export interface AlertDetail extends AlertSummary {
  readonly txn_ids: readonly string[];
  /** Fingerprint of the rule verdict. Replay reproduces this exactly. */
  readonly evidence_hash: string;
  readonly rule_hits: readonly RuleHit[];
  readonly narratives: readonly Narrative[];
  readonly dispositions: readonly Disposition[];
  /** What this role may do next — the UI renders exactly these actions. */
  readonly allowed_transitions: readonly AlertStatus[];
}

export interface Transaction {
  readonly txn_id: string;
  readonly account_no: string;
  readonly customer_id: string;
  readonly occurred_at: string;
  /** Exact decimal string. Display only. */
  readonly amount: string;
  /** Integer paisa. Use for arithmetic. */
  readonly amount_minor: number;
  readonly txn_type: TxnType;
  readonly counterparty_country: string;
  readonly counterparty_name: string | null;
  readonly channel: Channel;
  readonly branch_code: string;
  readonly narration: string | null;
}

// ── Rule catalogue ───────────────────────────────────────────────────

export interface RuleDescriptor {
  readonly rule_id: string;
  readonly rule_name: string;
  readonly severity: RiskLevel;
  readonly score: number;
  readonly typology: Typology;
  readonly regulation_ref: string;
  readonly description: string;
  /** Trigger condition in words, with the live threshold values. */
  readonly threshold_summary: string;
  readonly parameters: Readonly<Record<string, string>>;
}

export interface RuleCatalogue {
  readonly jurisdiction: string;
  readonly regulator: string;
  readonly currency: string;
  readonly risk_bands: {
    readonly medium_from: number;
    readonly high_from: number;
    readonly critical_from: number;
    readonly score_cap: number;
  };
  readonly narrate_from_level: RiskLevel;
  readonly rule_count: number;
  readonly rules: readonly RuleDescriptor[];
}

// ── Dashboard ────────────────────────────────────────────────────────

export interface AlertStats {
  readonly total_alerts: number;
  readonly open: number;
  readonly in_review: number;
  readonly pending_approval: number;
  readonly critical: number;
  readonly high: number;
  readonly ctr_required: number;
  readonly str_required: number;
  readonly average_score: number;
}

export interface TransactionSummary {
  readonly transaction_count: number;
  readonly account_count: number;
  readonly total_amount: string | null;
  readonly earliest: string | null;
  readonly latest: string | null;
}

export interface RuleEffectiveness {
  readonly rule_id: string;
  readonly rule_name: string;
  readonly alerts: number;
  readonly true_positives: number;
  readonly false_positives: number;
  /** `null` until dispositions exist — not 0, which would be a made-up stat. */
  readonly precision: number | null;
}

export interface DashboardStats {
  readonly alerts: AlertStats;
  readonly transactions: TransactionSummary;
  readonly rule_effectiveness: readonly RuleEffectiveness[];
}

// ── Audit ────────────────────────────────────────────────────────────

export interface AuditEntry {
  readonly sequence: number;
  readonly actor_id: string | null;
  readonly actor_email: string | null;
  /** Role captured at the time, so the trail survives a role change. */
  readonly actor_role: string | null;
  readonly action: string;
  readonly entity_type: string;
  readonly entity_id: string | null;
  readonly payload: Record<string, unknown>;
  readonly occurred_at: string;
  readonly prev_hash: string;
  readonly row_hash: string;
  readonly ip_address: string | null;
}

export interface ChainVerification {
  readonly rows_checked: number;
  readonly is_intact: boolean;
  /** The earliest altered or deleted row, when the chain is broken. */
  readonly first_broken_sequence: number | null;
  readonly head_hash: string | null;
  readonly message: string;
}

// ── Screening ────────────────────────────────────────────────────────

export interface EngineMetrics {
  readonly injected_suspicious: number;
  readonly alerts_raised: number;
  readonly true_positives: number;
  readonly false_positives: number;
  readonly false_negatives: number;
  readonly precision: number;
  readonly recall: number;
  readonly f1: number;
  readonly per_rule_hits: Readonly<Record<string, number>>;
}

export interface ScreeningResult {
  readonly run_id: string;
  readonly transactions_screened: number;
  readonly accounts_screened: number;
  readonly alerts_raised: number;
  readonly alerts: readonly AlertSummary[];
  readonly narratives: readonly Narrative[];
  readonly rules_duration_ms: number;
  readonly narrative_duration_ms: number;
  readonly llm_calls_made: number;
  /** Transactions that never reached a model — the architectural saving. */
  readonly llm_calls_avoided: number;
  readonly flag_rate_pct: number;
  readonly metrics: EngineMetrics | null;
}

export interface DemoRunResponse {
  readonly disclaimer: string;
  readonly generator: {
    readonly seed: number;
    readonly as_of: string;
    readonly customers: number;
    readonly transactions: number;
    readonly planted_typologies: number;
    readonly near_miss_accounts: number;
  };
  readonly metrics: EngineMetrics | null;
  readonly result: ScreeningResult;
}

export interface ReplayVerification {
  readonly alert_id: string;
  readonly reproducible: boolean;
  readonly stored_evidence_hash: string;
  readonly replayed_evidence_hash: string | null;
  readonly stored_score: number;
  readonly replayed_score: number | null;
  readonly transactions_replayed: number;
  readonly as_of: string;
  readonly message: string;
}

// ── Service metadata ─────────────────────────────────────────────────

export interface ServiceMeta {
  readonly branding: {
    readonly app_name: string;
    readonly app_short_name: string;
    readonly app_tagline: string;
    readonly org_name: string;
    readonly org_short_name: string;
    readonly jurisdiction: string;
    readonly regulator_name: string;
    readonly regulator_long_name: string;
    readonly currency_code: string;
    readonly currency_symbol: string;
    readonly display_timezone: string;
    readonly author_name: string;
    readonly author_github_url: string;
    readonly author_linkedin_url: string;
  };
  readonly locale: {
    readonly currency_code: string;
    readonly currency_symbol: string;
    readonly display_timezone: string;
  };
  readonly capabilities: {
    readonly llm_enabled: boolean;
    readonly maker_checker_enforced: boolean;
    readonly guardrail_enabled: boolean;
  };
  readonly risk_bands: {
    readonly medium_from: number;
    readonly high_from: number;
    readonly critical_from: number;
    readonly score_cap: number;
  };
}

/** A paged list, as every list endpoint returns it. */
export interface Paged<T> {
  readonly items: readonly T[];
  readonly total: number;
  readonly limit: number;
  readonly offset: number;
  readonly has_more: boolean;
}
