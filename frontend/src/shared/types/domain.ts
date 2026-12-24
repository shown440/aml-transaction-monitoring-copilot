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
  /** Direction unstated by the source system; forms no graph edge. */
  "transfer",
  "transfer_in",
  "transfer_out",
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
  | "pep_exposure"
  | "sanctions_match"
  | "layering_network"
  | "circular_funds"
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

/**
 * Every role ranked at or above `floor`, as an explicit list.
 *
 * `RoleGuard` takes a list of allowed roles rather than a minimum, because
 * an explicit list is readable at the call site — `["admin"]` says what it
 * means without the reader having to know the rank order. But the backend
 * guards are ranked (`RequireSupervisor` admits supervisors, compliance
 * officers and admins), so writing those lists out by hand would be four
 * chances to omit a role and hide a screen from someone entitled to it.
 * This derives the list from the same rank table the backend mirrors.
 */
export function rolesAtLeast(floor: UserRole): readonly UserRole[] {
  return USER_ROLES.filter((role) => roleAtLeast(role, floor));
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
  /**
   * Somebody other than this user has seen the current password — it was
   * generated at account creation or reset by an administrator. The
   * backend admits the session but refuses every role-guarded endpoint
   * until the password is changed, so the UI must route such a session
   * straight to the change-password screen.
   */
  readonly must_change_password: boolean;
  /** Too many failed sign-ins. Only an administrator can clear it. */
  readonly is_locked: boolean;
}

/** Response of the two endpoints that mint a password: create and reset. */
export interface TemporaryPassword {
  readonly user: User;
  /**
   * Shown once and never retrievable again — the backend stores only the
   * Argon2id hash. The UI must therefore make the single display
   * deliberate rather than a toast that can be missed.
   */
  readonly temporary_password: string;
  readonly note: string;
}

/** The admin user list. Paged server-side, like every other list here. */
export interface UserPage {
  readonly users: readonly User[];
  readonly total: number;
  readonly limit: number;
  readonly offset: number;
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
  /** The other side's account, where the source system knows it. Null for cash. */
  readonly counterparty_account_no: string | null;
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

// ── Rule administration ──────────────────────────────────────────────

/**
 * One editable parameter of a rule template.
 *
 * Served with its own bounds, unit and direction so the form is built
 * from the server's description rather than from a second copy of the
 * same limits here. A UI carrying its own copy drifts the first time a
 * bound changes, and the administrator is then told a value is fine right
 * up until it is refused.
 */
/**
 * How a tunable parameter is typed, validated and rendered.
 *
 * Named rather than inlined because the tuning screens read the same
 * vocabulary: a proposal about a `money` parameter has to be formatted as
 * money, and a second copy of this union is a second thing to forget.
 */
export type ParameterKind =
  | "money"
  | "integer"
  | "ratio"
  | "similarity"
  | "hours"
  /**
   * A factor applied to a measured figure, such as "five times this
   * account's median day". Separate from `ratio`, which is capped at one
   * and rendered as a percentage: a multiplier of 5 shown as "500%" reads
   * plausibly and means nothing.
   */
  | "multiplier"
  | "country_list";

export interface RuleParameterSpec {
  readonly name: string;
  readonly label: string;
  /** `money` values are exact decimal strings and never JavaScript numbers. */
  /**
   * `similarity` is a name-match threshold, 0–1, to four decimal places.
   * Distinct from `ratio` because the server holds it as an exact decimal
   * and compares it against a score that lands in hashed evidence, so it
   * is submitted as a string like money rather than as a JSON number.
   */
  readonly kind: ParameterKind;
  /** Which way this parameter has to move to *reduce* detection. */
  readonly direction: "higher_is_looser" | "lower_is_looser";
  readonly minimum: string | null;
  readonly maximum: string | null;
  readonly unit: string;
  readonly help_text: string;
  /** The value currently configured, as a string. */
  readonly current: string | null;
}

export interface RuleTemplate {
  readonly template_id: string;
  readonly rule_id: string;
  readonly rule_name: string;
  readonly description: string;
  readonly severity: RiskLevel;
  readonly typology: Typology;
  readonly regulation_ref: string;
  readonly parameters: readonly RuleParameterSpec[];
}

/**
 * A stored rule definition.
 *
 * `parameters` holds strings for money and ratios on purpose — they are
 * hashed into the audit chain, and a float that serialises differently on
 * another machine would break it.
 */
export interface RuleDefinition {
  readonly rule_id: string;
  readonly template_id: string;
  readonly rule_name: string;
  readonly description: string;
  readonly regulation_ref: string;
  readonly severity: RiskLevel;
  readonly typology: Typology;
  readonly score: number;
  readonly parameters: Readonly<Record<string, string | number | boolean>>;
  readonly is_enabled: boolean;
  /** True for the seven rules shipped in code; `false` for R100 upward. */
  readonly is_builtin: boolean;
  readonly version: number;
  readonly current_version: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RuleDefinitionPage {
  readonly count: number;
  readonly definitions: readonly RuleDefinition[];
}

export interface RuleTemplatePage {
  readonly count: number;
  readonly templates: readonly RuleTemplate[];
}

/** One generated assertion and how it went. */
export interface CheckOutcome {
  readonly name: string;
  readonly passed: boolean;
  readonly detail: string;
  readonly category: "conformance" | "boundary" | "backtest";
}

export interface RuleBacktest {
  readonly accounts_screened: number;
  readonly transactions_screened: number;
  readonly accounts_flagged: number;
  readonly hits_total: number;
  /** An exact decimal string, because this figure is hashed. */
  readonly flag_rate_pct: string;
  readonly samples: readonly {
    readonly account_no: string;
    readonly hits: number;
    readonly evidence: Readonly<Record<string, unknown>>;
  }[];
  readonly portfolio: string;
}

export interface CheckReport {
  readonly rule_id: string;
  readonly template_id: string;
  readonly checked_at: string;
  readonly passed: boolean;
  readonly outcomes: readonly CheckOutcome[];
  readonly backtest: RuleBacktest;
}

/** A parameter moving in the direction that produces fewer alerts. */
export interface Loosening {
  readonly parameter: string;
  readonly label: string;
  readonly before: string | boolean;
  readonly after: string | boolean;
  readonly effect: string;
}

export type ChangeRequestKind = "create" | "update" | "enable" | "disable";
export type ChangeRequestStatus = "pending" | "approved" | "rejected";

export interface RuleChangeRequest {
  readonly id: string;
  readonly rule_id: string;
  readonly kind: ChangeRequestKind;
  readonly status: ChangeRequestStatus;
  readonly proposed: Readonly<Record<string, unknown>>;
  readonly current: Readonly<Record<string, unknown>> | null;
  readonly loosenings: readonly Loosening[];
  readonly check_report: CheckReport | null;
  readonly requested_by: string;
  readonly request_reason: string;
  readonly decided_by: string | null;
  readonly decided_at: string | null;
  readonly decision_reason: string;
  readonly created_at: string;
}

export interface RuleChangeRequestPage {
  readonly total: number;
  readonly limit: number;
  readonly offset: number;
  readonly change_requests: readonly RuleChangeRequest[];
}

export interface RuleVersion {
  readonly version: number;
  readonly snapshot: Readonly<Record<string, unknown>>;
  readonly valid_from: string;
  /** `null` marks the version in force now. */
  readonly valid_to: string | null;
  readonly changed_by: string | null;
  readonly change_reason: string;
  readonly approved_by: string | null;
  readonly approved_at: string | null;
  readonly check_report: CheckReport | null;
}

export interface RuleVersionPage {
  readonly rule_id: string;
  readonly count: number;
  readonly versions: readonly RuleVersion[];
}

/**
 * What a write returns: either it took effect, or it is waiting for a
 * second person. The two must never be confused — an administrator who
 * reads "applied" while a threshold is still pending would quote the
 * wrong figure to a regulator.
 */
export interface RuleWriteResult {
  readonly applied: boolean;
  readonly awaiting_approval: boolean;
  readonly definition?: RuleDefinition;
  readonly change_request?: RuleChangeRequest;
  readonly loosenings?: readonly Loosening[];
  readonly check_report?: CheckReport;
}

export interface RuleCreateResult {
  readonly definition: RuleDefinition;
  readonly check_report: CheckReport;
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

// ── Audit checkpoints ────────────────────────────────────────────────

/**
 * A signed commitment to the audit chain's head at one instant.
 *
 * The chain makes tampering evident; it cannot tell an untouched chain
 * from one that was rewritten and recomputed, because it has no memory of
 * what the head used to be. A checkpoint is that memory: the head's
 * sequence and hash, signed with a key held outside the database.
 */
export interface AuditCheckpoint {
  readonly checkpoint_id: string;
  readonly head_sequence: number;
  readonly chain_head_hash: string;
  readonly signed_at: string;
  readonly environment: string;
  readonly algorithm: string;
  readonly signature: string;
  readonly public_key_fingerprint: string;
}

/**
 * What one stored checkpoint says when it is checked again.
 *
 * Three booleans rather than one verdict, because they fail for different
 * reasons and the response differs. A valid signature made by an
 * untrusted key is not a corrupt row — it is what a re-signed chain looks
 * like.
 */
export interface CheckpointVerdict {
  readonly checkpoint_id: string;
  readonly head_sequence: number;
  readonly signed_at: string;
  readonly public_key_fingerprint: string;
  readonly signature_valid: boolean;
  readonly key_is_trusted: boolean;
  /** `null` when the audit entry this pins no longer exists. */
  readonly chain_matches: boolean | null;
  readonly is_sound: boolean;
  readonly message: string;
}

/** Whether the chain's head is anchored, and how wide the gap is. */
export interface CheckpointStatus {
  readonly is_configured: boolean;
  readonly trusted_public_key_fingerprint: string | null;
  readonly total_checkpoints: number;
  readonly latest: AuditCheckpoint | null;
  /**
   * Audit entries written since the last checkpoint — the window in which
   * a rewrite would currently go unanchored. Reported rather than hidden:
   * the honest claim is "anchored up to here", not "anchored".
   */
  readonly entries_since_latest: number | null;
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

/**
 * An alert exactly as the screening endpoints return it.
 *
 * Distinct from `AlertSummary`, which is the *queue row*: the alert
 * router adds `txn_count` for the table and leaves out the evidence, and
 * the screening routes do the reverse — they carry `txn_ids`, the rule
 * hits and the `evidence_hash`, because a caller screening a batch has no
 * queue to look the case up in afterwards.
 *
 * Typing the screening response as a queue row, as this file previously
 * did, promised a `txn_count` that those endpoints never send.
 */
export interface ScreenedAlert {
  readonly alert_id: string;
  readonly account_no: string;
  readonly customer_id: string;
  readonly created_at: string;
  /** Screening reference time. Replay this value to reproduce the verdict. */
  readonly as_of: string;
  readonly txn_ids: readonly string[];
  readonly rule_hits: readonly RuleHit[];
  readonly rule_ids: readonly string[];
  readonly total_score: number;
  /** Score as named per-rule contributions, keyed by rule id. */
  readonly score_breakdown: Readonly<Record<string, number>>;
  /** How many times each rule fired. Multiplicity does not inflate the score. */
  readonly hit_counts: Readonly<Record<string, number>>;
  readonly risk_level: RiskLevel;
  readonly requires_ctr: boolean;
  readonly requires_str: boolean;
  /** SHA-256 over the canonical rule verdict. Identical inputs, identical hash. */
  readonly evidence_hash: string;
  readonly status: AlertStatus;
  readonly assigned_to: string | null;
}

export interface ScreeningResult {
  readonly run_id: string;
  readonly transactions_screened: number;
  readonly accounts_screened: number;
  readonly alerts_raised: number;
  readonly alerts: readonly ScreenedAlert[];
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

// ── Watchlists ───────────────────────────────────────────────────────

export type WatchlistSource = "ofac" | "un" | "eu" | "domestic" | "internal";
export type WatchlistEntityType = "person" | "organisation" | "vessel" | "aircraft" | "unknown";
/**
 * A version is `pending` until a second person activates it, and
 * `superseded` rather than deleted once replaced — an alert raised last
 * month has to stay able to name the list that raised it.
 */
export type WatchlistVersionStatus = "pending" | "active" | "superseded" | "rejected";
/** Why two names were considered the same, weakest last. */
export type MatchBasis = "exact" | "token_set" | "fuzzy" | "phonetic";

export interface Watchlist {
  readonly id: string;
  readonly code: string;
  readonly name: string;
  readonly source: WatchlistSource;
  readonly description: string;
  readonly is_enabled: boolean;
  /** 0 until a version has been activated: the list screens nothing. */
  readonly current_version: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface WatchlistPage {
  readonly count: number;
  readonly max_upload_bytes: number;
  readonly watchlists: readonly Watchlist[];
}

export interface WatchlistVersion {
  readonly id: string;
  readonly watchlist_id: string;
  readonly version: number;
  readonly status: WatchlistVersionStatus;
  readonly entry_count: number;
  /** The diff against what was live when this file was uploaded. */
  readonly added_count: number;
  readonly removed_count: number;
  readonly checksum: string;
  readonly source_filename: string;
  readonly source_format: string;
  readonly uploaded_by: string | null;
  readonly activated_by: string | null;
  readonly decided_at: string | null;
  readonly decision_reason: string;
  readonly upload_notes: string;
  /** Null while pending: resolution is by interval, not by status. */
  readonly valid_from: string | null;
  readonly valid_to: string | null;
  readonly created_at: string;
}

export interface WatchlistVersionPage {
  readonly code: string;
  readonly count: number;
  readonly versions: readonly WatchlistVersion[];
}

export interface WatchlistEntry {
  readonly id: string;
  readonly version_id: string;
  readonly external_id: string;
  readonly full_name: string;
  readonly normalised_name: string;
  readonly entity_type: WatchlistEntityType;
  readonly country: string | null;
  readonly date_of_birth: string | null;
  readonly programs: readonly string[];
  readonly aliases: readonly string[];
  readonly remarks: string;
}

export interface WatchlistEntryPage {
  readonly version_id: string;
  readonly total: number;
  readonly limit: number;
  readonly offset: number;
  readonly entries: readonly WatchlistEntry[];
}

/**
 * What an upload produced, as the approval screen reads it.
 *
 * The counts are exact; the samples are capped at fifty. A diff of nine
 * thousand names is not something anybody reads in a browser, and sending
 * it all would pretend otherwise.
 */
export interface WatchlistUploadResult {
  readonly version: WatchlistVersion;
  /** Removes more than it adds — a truncated feed looks exactly like this. */
  readonly is_shrinking: boolean;
  readonly added_sample: readonly string[];
  readonly removed_sample: readonly string[];
  readonly skipped: readonly string[];
  readonly skipped_count: number;
  readonly duplicate_ids: readonly string[];
  readonly duplicate_count: number;
}

/** One scored pairing, exactly as it appears in a rule hit's evidence. */
export interface WatchlistMatch {
  readonly entry_id: string;
  readonly watchlist: string;
  readonly watchlist_name: string;
  readonly list_version: number;
  readonly listed_name: string;
  readonly listed_id: string;
  readonly entity_type: WatchlistEntityType;
  readonly listed_country: string;
  readonly programs: readonly string[];
  /** A decimal string, never a number: this payload is hashed. */
  readonly score: string;
  readonly basis: MatchBasis;
  readonly shared_tokens: readonly string[];
}

export interface NameTestResult {
  readonly name: string;
  readonly match_count: number;
  readonly matches: readonly WatchlistMatch[];
}

export interface WatchlistExemption {
  readonly id: string;
  readonly customer_id: string;
  readonly watchlist_code: string;
  readonly entry_external_id: string;
  readonly listed_name: string;
  readonly reason: string;
  /** False until a second person approves it; the match keeps alerting. */
  readonly is_active: boolean;
  readonly requested_by: string | null;
  readonly approved_by: string | null;
  readonly approved_at: string | null;
  readonly expires_at: string | null;
  readonly created_at: string;
}

export interface WatchlistExemptionPage {
  readonly count: number;
  readonly exemptions: readonly WatchlistExemption[];
}

// ── Filings and their exported documents ─────────────────────────────

/**
 * A CTR reports a threshold breach; an STR reports a judgement. They are
 * independent, and the backend refuses a CTR on an alert that never
 * breached the threshold rather than quietly producing an obligation
 * that does not exist.
 */
export type FilingType = "ctr" | "str";

/**
 * `rejected` is terminal but not final: it is the one state that does
 * not occupy the (alert, type) pair, so a rejected filing is how a
 * filing gets corrected rather than how it gets lost.
 */
export type FilingStatus = "draft" | "pending_approval" | "approved" | "rejected" | "submitted";

export type ExportFormat = "xml" | "csv" | "pdf";

/** The same lifecycle a watchlist version has, for the same reason. */
export type FilingTemplateStatus = "pending" | "active" | "superseded" | "rejected";

/** What the renderer may do to a value on its way into the document. */
export type FieldTransform =
  | "none"
  | "upper"
  | "date"
  | "datetime"
  | "money_grouped"
  | "truncate_200"
  | "one_line";

export interface Filing {
  readonly id: string;
  readonly filing_ref: string;
  readonly alert_id: string;
  readonly filing_type: FilingType;
  readonly status: FilingStatus;
  readonly narrative_text: string;
  /** The evidence hash as it stood when the filing was drafted. */
  readonly evidence_hash: string;
  readonly narrative_id: string | null;
  readonly drafted_by: string | null;
  readonly drafted_at: string;
  readonly approved_by: string | null;
  readonly approved_at: string | null;
  readonly submitted_at: string | null;
  readonly regulator_ack_ref: string | null;
  readonly rejection_reason: string | null;
  /** Approved and not yet transmitted. Computed by the server. */
  readonly is_submittable: boolean;
  /**
   * The regulator's position on this filing.
   *
   * `null` until the filing is submitted — an unsent filing is not
   * awaiting anything, which is how the console tells "not yet sent" from
   * "sent and waiting". Deliberately a different axis from `status`:
   * `status: "rejected"` means our own checker refused a draft that never
   * reached anybody, while `ack_state: "rejected"` means the regulator
   * refused a filing that *was* transmitted.
   */
  readonly ack_state: AcknowledgementState | null;
  readonly ack_state_label: string | null;
  /** When a response is expected by, stored at submission. */
  readonly ack_due_at: string | null;
  /** The regulator's own confirmation date. Null unless acknowledged. */
  readonly acknowledged_at: string | null;
  /** Sent, and still awaiting or queried. Computed by the server. */
  readonly is_outstanding: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export type AcknowledgementState = "awaiting" | "acknowledged" | "queried" | "rejected";

/** One logged response from the regulator. Append-only. */
export interface FilingAcknowledgement {
  readonly id: string;
  readonly filing_id: string;
  readonly state: AcknowledgementState;
  readonly state_label: string;
  readonly reference: string | null;
  readonly note: string;
  /** Theirs — the date on the letter, not the date it was logged. */
  readonly received_at: string;
  /** Ours. The gap between the two is itself worth seeing. */
  readonly recorded_at: string;
  readonly recorded_by: string;
}

/** What the console submits when logging a response. */
export interface AcknowledgementDraft {
  readonly state: Exclude<AcknowledgementState, "awaiting">;
  readonly received_at: string;
  readonly reference: string;
  readonly note: string;
}

/** One row of "what have we reported and heard nothing about?". */
export interface OutstandingFiling {
  readonly filing: Filing;
  readonly days_waiting: number;
  readonly overdue: boolean;
}

export interface OutstandingFilingPage {
  readonly total: number;
  readonly overdue: number;
  readonly filings: readonly OutstandingFiling[];
}

export interface FilingPage {
  readonly total: number;
  readonly limit: number;
  readonly offset: number;
  readonly filings: readonly Filing[];
}

/**
 * A produced document's metadata. Never its bytes — those have their own
 * route, and loading a megabyte of PDF into a table would serve nobody.
 */
export interface FilingExportRecord {
  readonly id: string;
  readonly filing_id: string;
  readonly template_version_id: string;
  readonly export_format: ExportFormat;
  readonly byte_size: number;
  readonly content_sha256: string;
  /** Fields the format could not represent. Only ever non-empty for PDF. */
  readonly substitutions: readonly string[];
  readonly rendered_by: string | null;
  readonly rendered_at: string;
}

export interface FilingDetail {
  readonly filing: Filing;
  readonly exports: readonly FilingExportRecord[];
}

export interface FilingDraftResult {
  readonly filing: Filing;
  /** True when the narrative is the model's draft rather than typed text. */
  readonly narrative_from_model: boolean;
}

// ── Export templates ─────────────────────────────────────────────────

export interface FilingTemplate {
  readonly id: string;
  readonly code: string;
  readonly name: string;
  readonly description: string;
  readonly filing_type: FilingType;
  readonly export_format: ExportFormat;
  readonly is_enabled: boolean;
  readonly current_version: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface FilingTemplatePage {
  readonly count: number;
  readonly templates: readonly FilingTemplate[];
}

/** One element, column or labelled line in the rendered document. */
export interface TemplateField {
  /** The XML element name or CSV column header. */
  readonly key: string;
  readonly label: string;
  /** A catalogue key, or the literal source. */
  readonly source: string;
  readonly literal: string;
  readonly transform: FieldTransform;
  /** When true, an empty value blocks the export and names this field. */
  readonly required: boolean;
}

export interface TemplateOptions {
  readonly xml_root: string;
  readonly xml_header_element: string;
  readonly xml_record_element: string;
  readonly xml_namespace: string;
  readonly csv_delimiter: string;
  readonly csv_include_header: boolean;
  readonly pdf_page_size: string;
  readonly pdf_title: string;
  readonly pdf_footer: string;
}

/**
 * Two sections, because all three formats need the same two: `header`
 * resolves once per filing, `rows` once per transaction in the alert's
 * scope.
 */
export interface TemplateBody {
  readonly header: readonly TemplateField[];
  readonly rows: readonly TemplateField[];
  readonly options: TemplateOptions;
}

export interface FilingTemplateVersion {
  readonly id: string;
  readonly template_id: string;
  readonly version: number;
  readonly status: FilingTemplateStatus;
  readonly body: TemplateBody;
  readonly checksum: string;
  readonly notes: string;
  readonly authored_by: string | null;
  readonly activated_by: string | null;
  readonly decided_at: string | null;
  readonly decision_reason: string;
  /** Null while pending: which version is in force is resolved by time. */
  readonly valid_from: string | null;
  readonly valid_to: string | null;
  readonly created_at: string;
}

export interface FilingTemplateVersionPage {
  readonly code: string;
  readonly count: number;
  readonly versions: readonly FilingTemplateVersion[];
}

/** What a field resolves to, so the editor can refuse a bad transform. */
export type FieldValueType = "text" | "money" | "timestamp" | "integer" | "boolean" | "list";

export interface FilingFieldDescriptor {
  readonly key: string;
  readonly label: string;
  readonly scope: "report" | "transaction";
  readonly value_type: FieldValueType;
  readonly help_text: string;
}

/**
 * The catalogue is served from the code that resolves the fields, so the
 * editor's list and the renderer's capability cannot drift apart.
 */
export interface FilingFieldCatalogue {
  readonly literal_source: string;
  readonly report_fields: readonly FilingFieldDescriptor[];
  readonly transaction_fields: readonly FilingFieldDescriptor[];
}

// ── Threshold tuning ─────────────────────────────────────────────────
//
// A recommendation is evidence arranged into a proposal, never a change.
// Applying one goes through rule administration, so the response of the
// apply call is the same two-outcome shape every rule write has: applied
// at once, or staged for a second person.

export type RecommendationStatus = "open" | "applied" | "dismissed" | "superseded";

/** Why a rule produced no proposal. Reported, never hidden. */
export type NoProposalReason =
  | "too_few_dispositions"
  | "too_few_false_positives"
  | "no_observable_parameter"
  | "no_separating_value"
  | "outside_parameter_bounds"
  | "observation_not_in_evidence";

export interface TuningRefusal {
  readonly parameter: string | null;
  readonly reason: NoProposalReason;
  readonly note?: string;
  readonly dispositioned?: number;
  readonly required?: number;
  readonly false_positives?: number;
  readonly with_this_figure?: number;
  readonly separating_value?: string;
  readonly minimum?: string | null;
  readonly maximum?: string | null;
  readonly false_positive_range?: { readonly lowest: string; readonly highest: string } | null;
  readonly true_positive_range?: { readonly lowest: string; readonly highest: string } | null;
}

/** One proposed parameter value, with the evidence behind it. */
export interface TuningProposal {
  readonly parameter: string;
  readonly label: string;
  readonly kind: ParameterKind;
  /** Exact decimal strings: a threshold never travels as a float. */
  readonly current: string;
  readonly proposed: string;
  /** Declared by the parameter's direction, not inferred from the sign. */
  readonly reduces_detection: boolean;
  readonly hits_excluded: number;
  readonly alerts_losing_the_rule: readonly string[];
  readonly alerts_that_would_not_exist: readonly string[];
  readonly true_positives_retained: number;
  readonly basis: TuningProposalBasis;
}

/**
 * The figures a proposal rests on, as the recommender computed them.
 *
 * Typed rather than `Record<string, unknown>` because every one of these
 * keys is rendered: an untyped bag forces a cast at each read, and a cast
 * is exactly where a renamed server field stops being a compile error and
 * becomes "[object Object]" on an administrator's screen.
 */
export interface TuningProposalBasis {
  readonly evidence_key: string;
  /** What the figure is, in words. */
  readonly observed: string;
  readonly comparison: "at_or_above" | "above" | "at_or_below";
  readonly false_positives_considered: number;
  readonly true_positives_considered: number;
  readonly false_positive_range: { readonly lowest: string; readonly highest: string } | null;
  readonly true_positive_range: { readonly lowest: string; readonly highest: string } | null;
  readonly step: string;
}

export interface RuleTuningReview {
  readonly rule_id: string;
  readonly rule_name: string;
  readonly template_id: string;
  readonly is_enabled: boolean;
  readonly current_version: number;
  readonly alerts: number;
  readonly dispositioned: number;
  readonly true_positives: number;
  readonly false_positives: number;
  readonly needs_more_info: number;
  /** Null when no verdict has been recorded — not zero. */
  readonly precision: string | null;
  readonly is_noisy: boolean;
  readonly proposals: readonly TuningProposal[];
  readonly no_proposal: readonly TuningRefusal[];
  readonly open_recommendation_id: string | null;
}

export interface TuningReviewPage {
  readonly as_of: string;
  /** The window the figures were measured over; a precision without it means nothing. */
  readonly window_days: number;
  readonly precision_floor: string;
  readonly min_dispositions: number;
  readonly count: number;
  readonly rules: readonly RuleTuningReview[];
}

export interface TuningRecommendation {
  readonly id: string;
  readonly rule_id: string;
  readonly status: RecommendationStatus;
  readonly as_of: string;
  readonly window_days: number;
  readonly rule_version: number;
  readonly proposed_parameters: Readonly<Record<string, string>>;
  readonly basis: Readonly<Record<string, unknown>>;
  readonly expected_effect: Readonly<Record<string, unknown>>;
  readonly applied_change_request_id: string | null;
  readonly applied_version: number | null;
  readonly decided_by: string | null;
  readonly decided_at: string | null;
  readonly decision_reason: string;
  readonly created_at: string;
}

export interface TuningRecommendationPage {
  readonly count: number;
  readonly recommendations: readonly TuningRecommendation[];
}

export interface TuningGenerateResult {
  readonly created: number;
  readonly recommendations: readonly TuningRecommendation[];
}

/** The apply call reports which path the change took. */
export interface TuningApplyResult {
  readonly recommendation: TuningRecommendation;
  readonly staged_for_approval: boolean;
  readonly change_request_id: string | null;
  readonly rule_version: number | null;
  readonly detail: string;
}

// ── Notification delivery ────────────────────────────────────────────
//
// Mirrors `src/notifications/` on the backend. Two things in this block
// are shaped by one rule each, and both are worth reading before
// changing them.
//
// `NotificationChannelConfig` has no `secret` or `password` field, and
// cannot gain one: the API never returns either, and a type that claimed
// otherwise would invite a component to render `config.password` and get
// `undefined` on screen. What a channel *has* is reported by
// `has_secret` / `has_password`.
//
// `NotificationEvent` is a union of the six values the server publishes
// at `GET /notifications/events`. The console renders its checkboxes
// from that response rather than from this union, so adding an event
// server-side needs no frontend release — the union exists to type the
// values that come back, not to enumerate them for display.

export type ChannelKind = "webhook" | "email";

export type NotificationEvent =
  | "alert.critical"
  | "filing.pending_approval"
  | "filing.submitted"
  | "rule_change.pending"
  | "watchlist_version.pending"
  | "exemption.pending";

export type DeliveryStatus = "pending" | "delivered" | "dead";

/** One subscribable event, as the server describes it. */
export interface NotificationEventOption {
  readonly event: string;
  readonly label: string;
}

export interface NotificationEventCatalogue {
  readonly count: number;
  readonly events: readonly NotificationEventOption[];
}

/**
 * The non-secret half of a channel's configuration.
 *
 * Every field is optional because the two kinds share this one shape: a
 * webhook has a `url`, an email channel has a `host`, and neither has the
 * other's keys. The backend rejects a key that does not belong to the
 * kind, naming it, so a wrong field is a 422 with a readable message
 * rather than a silently ignored setting.
 */
export interface NotificationChannelConfig {
  readonly url?: string;
  readonly headers?: Readonly<Record<string, string>>;
  readonly host?: string;
  readonly port?: number;
  readonly use_tls?: boolean;
  readonly use_starttls?: boolean;
  readonly username?: string;
  readonly sender?: string;
  readonly recipients?: readonly string[];
}

export interface NotificationChannel {
  readonly id: string;
  readonly name: string;
  readonly kind: ChannelKind;
  readonly enabled: boolean;
  readonly events: readonly string[];
  readonly config: NotificationChannelConfig;
  /** Whether a webhook signing secret is stored. Never the secret itself. */
  readonly has_secret: boolean;
  /** Whether an SMTP password is stored. Never the password itself. */
  readonly has_password: boolean;
  readonly last_success_at: string | null;
  readonly last_failure_at: string | null;
  readonly last_error: string;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface NotificationChannelPage {
  readonly count: number;
  readonly channels: readonly NotificationChannel[];
}

/** What the console submits. Secrets are write-only and may be omitted. */
export interface NotificationChannelDraft {
  readonly name: string;
  readonly kind: ChannelKind;
  readonly events: readonly string[];
  readonly config: NotificationChannelConfig & {
    readonly secret?: string;
    readonly password?: string;
  };
}

/** The inline result of "test this channel". Never stored as a notification. */
export interface ChannelTestResult {
  readonly delivered: boolean;
  readonly detail: string;
  readonly retryable: boolean;
}

export interface NotificationDelivery {
  readonly id: string;
  readonly channel_id: string;
  readonly event: NotificationEvent;
  readonly entity_type: string;
  readonly entity_id: string;
  readonly status: DeliveryStatus;
  readonly attempts: number;
  readonly next_attempt_at: string;
  readonly delivered_at: string | null;
  readonly last_error: string;
  readonly created_at: string;
}

export interface NotificationOutboxPage {
  readonly total: number;
  /** Depth per status, for the header. Keyed by `DeliveryStatus`. */
  readonly counts: Readonly<Record<string, number>>;
  readonly limit: number;
  readonly offset: number;
  readonly deliveries: readonly NotificationDelivery[];
}

// ── Case file ────────────────────────────────────────────────────────
//
// The human record around a decision: notes and documents. Nothing here
// is editable — a note is retracted and a document is withdrawn, and both
// reversals carry a person and a reason, which is why the types have
// three nullable fields rather than a boolean.

export type NoteKind =
  | "observation"
  | "customer_contact"
  | "internal_escalation"
  | "regulator_correspondence";

export type AttachmentKind =
  | "statement"
  | "identity_document"
  | "correspondence"
  | "transaction_extract"
  | "other";

/** One value of a server-supplied vocabulary. */
export interface KindOption {
  readonly value: string;
  readonly label: string;
}

/**
 * The selects, the accepted file types and the per-case ceiling, all
 * from the server. Rendered from this rather than from a copy in the
 * frontend: these are PostgreSQL enums, and a value the console offers
 * that the database refuses is a 500 at submit time.
 */
export interface CaseVocabulary {
  readonly note_kinds: readonly KindOption[];
  readonly attachment_kinds: readonly KindOption[];
  readonly accepted_content_types: readonly string[];
  /** For the file input's `accept` attribute. */
  readonly accepted_extensions: readonly string[];
  readonly max_attachments: number;
}

export interface CaseNote {
  readonly id: string;
  readonly alert_id: string;
  readonly kind: NoteKind;
  readonly kind_label: string;
  readonly body: string;
  readonly author_id: string;
  readonly created_at: string;
  readonly retracted_at: string | null;
  readonly retracted_by: string | null;
  readonly retraction_reason: string | null;
}

/** Document metadata. The bytes are a separate request by design. */
export interface CaseAttachment {
  readonly id: string;
  readonly alert_id: string;
  readonly kind: AttachmentKind;
  readonly kind_label: string;
  readonly filename: string;
  readonly content_type: string;
  readonly byte_size: number;
  readonly content_sha256: string;
  readonly description: string;
  readonly uploaded_by: string;
  readonly created_at: string;
  readonly withdrawn_at: string | null;
  readonly withdrawn_by: string | null;
  readonly withdrawal_reason: string | null;
}

export interface CaseFile {
  readonly alert_id: string;
  readonly notes: readonly CaseNote[];
  readonly attachments: readonly CaseAttachment[];
  /** Documents still holding bytes — withdrawn ones do not occupy a slot. */
  readonly attachments_held: number;
  readonly attachments_limit: number;
  readonly stored_bytes: number;
}

export interface CaseNoteDraft {
  readonly kind: NoteKind;
  readonly body: string;
}
