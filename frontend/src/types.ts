// Type contracts for the Stockya UI.
// Pick shape mirrors backend/stages/hypothesis.py:build_pick_payload — the
// gates-based spine. Legacy fields are kept optional so the StockDetailPage
// can still render older cached picks without crashing during transition.

export type Confidence = 'low' | 'medium' | 'high'

// --------------------------------------------------------------------------
// New-spine sub-shapes
// --------------------------------------------------------------------------

export interface PricePlan {
  account_value: number
  entry: number
  stop: number
  t1: number
  t2: number
  shares_total: number
  shares_at_t1: number
  shares_at_t2: number
  risk_amount: number
  risk_pct_of_account: number
  notes?: string[]
}

export interface ExitStep {
  milestone_days: number
  action: string
  trigger: string
  new_stop?: number | null
  note?: string
}

export interface ExitSchedule {
  day_45: ExitStep
  day_90: ExitStep
  day_180: ExitStep
}

export interface Confirmation {
  score: number
  gate_margin_sum?: number
  bonus_count?: number
  bonus_weight?: number
  bonuses_fired?: string[]
}

export interface GatesEvidence {
  CS?: string[]
  VD?: string[]
  BR?: string[]
}

export interface GateConfirmationStatus {
  // "hard_confirmed" = every listed soft leg passed on its own boolean check.
  // "composite_qualified" = the weighted composite S >= tau, but at least one
  // listed leg failed its own terms. UI must not claim "all gates passed" in
  // the composite-qualified case — that reads as a bug when a leg's own row
  // shows failing evidence.
  status: 'hard_confirmed' | 'composite_qualified'
  passed: string[]
  failed: string[]
  counts: { passed: number; total: number }
}

export interface VolumeEvent {
  kind: string
  direction: 'bullish' | 'bearish' | 'neutral'
  score: number
  label: string
  detail: string
  is_spike: boolean
  vol_ratio_50?: number | null
  quiet_ratio_5_50?: number | null
  close_location?: number | null
  price_change_pct?: number | null
  break_pct?: number | null
  breakdown_pct?: number | null
  close_vs_ma50_pct?: number | null
  ret_30d_pct?: number | null
  obv_20d_slope_pct?: number | null
  base_days?: number
}

// --------------------------------------------------------------------------
// Pick — new + legacy fields all coexist; new shape is canonical.
// --------------------------------------------------------------------------

// ---- Volume-based dynamic horizon (2026-07-15) ----
export interface HoldingHorizon {
  days: number                   // one of 30 | 60 | 90 | 120 | 180
  basis: string                  // audit string for how this bucket was chosen
  source: 'entry_estimate' | 'revalidation_extension' | string
}

// ---- Reconciliation annotation on picks whose symbol is already held ----
export interface AlreadyHeld {
  pick_id?: string
  ownership?: 'suggested' | 'paper' | 'live'
  entry_date?: string
  days_held?: number
  portfolio_action?: string          // hold | tighten_stop_45 | extend_horizon | ...
  portfolio_action_note?: string
  pnl_pct?: number | null
}

// ---- Consecutive-pick diff vs. the last time this symbol was picked ----
export interface PickDelta<T> {
  was: T
  now: T
  delta?: T
  delta_pct?: number | null
}
export interface BonusDiff {
  added: string[]
  removed: string[]
}
export interface RankChange {
  was: number
  now: number
  delta: number                  // negative = climbed
}
export interface ChangeSincePrevPick {
  prev_date: string
  days_ago: number | null
  confirmation_score?: PickDelta<number>
  bonuses?: BonusDiff
  entry_timing?: PickDelta<string>
  weinstein_stage?: PickDelta<string>
  headline_changed?: boolean
  price_plan_delta?: Record<string, PickDelta<number>>
  rank_change?: RankChange
}

// ---- Multi-day trail: one snapshot per prior day this symbol was picked ----
export type PickHistoryDirection =
  | 'positive'
  | 'negative'
  | 'neutral'
  | 'first_appearance'

export interface PickHistoryEntry {
  date: string
  rank: number | null
  score: number                  // confirmation.score, rounded
  entry: number                  // price_plan.entry, rounded
  bonus_count: number
  headline: string
  direction: PickHistoryDirection
  score_delta: number | null     // vs the older entry immediately below
}

// Entry-readiness badge (2026-08-25). With STOCKYA_MAIN_SHOW_ALL on, the main
// list shows every selected pick; this badge separates enter-today from
// watch/avoid. Presentation-only — the router still owns the classification.
export interface Readiness {
  enterable: boolean
  category:
    | 'enterable'
    | 'late_entry'
    | 'extended_breakout'
    | 'timing_unclear'
    | 'stale_base'
    | 'distribution'
    | 'setup_unconfirmed'
    | 'lead_watch'
    | 'data_integrity'
    | string
  timing?: string | null
  label: string
  tone: 'enter' | 'watch' | 'avoid' | string
  why?: string | null
}

export interface Pick {
  symbol: string
  rank?: number | null
  // Entry-readiness badge (see Readiness). Absent on older payloads.
  readiness?: Readiness | null
  // Selection confidence tier (2026-08-13). 'confirmed' = cleared every strict
  // guard; 'lead_watch' = guaranteed daily pre-breakout lead surfaced just under
  // the confirmation threshold (lead_note explains it). Absent on older payloads.
  selection_tier?: 'confirmed' | 'lead_watch' | null
  lead_note?: string | null
  volatility_lane?: 'core' | 'high_vol' | string | null
  high_vol_note?: string | null
  regime_caution_note?: string | null
  watchlist_origin?: WatchlistOrigin | null
  trace_id?: string | null
  company?: string | null
  sector?: string | null
  industry?: string | null
  current_price?: number | null
  headline?: string
  confirmation?: Confirmation
  price_plan?: PricePlan
  exit_schedule?: ExitSchedule
  distribution_flip_exit?: string
  gates_evidence?: GatesEvidence
  gate_confirmation_status?: GateConfirmationStatus
  volume_event?: VolumeEvent | null

  // ---- New in schema_version 6 (2026-07-15) ----
  holding_horizon?: HoldingHorizon
  already_held?: AlreadyHeld
  change_since_prev_pick?: ChangeSincePrevPick
  pick_history?: PickHistoryEntry[]
  // Advisory NSE delivery-% (accumulation vs churn)
  delivery?: DeliveryInfo | null
  // `suppressed_from_ui` is only present on picks written to portfolio.csv
  // (not to picks_<date>.json), so the UI shouldn't normally see it.
  suppressed_from_ui?: {
    reason: string
    portfolio_action?: string
    portfolio_action_note?: string
    portfolio_pick_id?: string
  }

  // ---- Legacy aliases (still populated by build_pick_payload) ----
  best_buy_at?: number
  sell_target?: number
  stop_loss?: number
  upside_pct?: number
  downside_pct?: number
  shares_to_buy?: number

  // ---- Old-spine fields (no longer emitted; kept for StockDetailPage compat)
  current?: number
  rationale?: string
  risks?: string
  risk_headline?: string
  confidence?: Confidence
  entry_timing?: 'early' | 'mid' | 'late' | 'missed' | 'unknown'
  wyckoff_phase?:
    | 'accumulation'
    | 'markup'
    | 'distribution'
    | 'markdown'
    | 'indeterminate'
  weinstein_stage?: WeinsteinStage
  target_window?: TargetWindow
  reasoning?: ReasoningPoint[]
  // "Genuine early breakout, slowly accumulating" advisory label. Populated by
  // backend/early_accumulation.py; used to badge the card and float the pick up.
  early_accumulation?: {
    is_match: boolean
    tier: 'early' | 'mid' | null
    score: number
    reasons: string[]
    features?: Record<string, unknown>
  }
  // Pre-breakout TAG eligibility — the coherence guard (backend/pre_breakout_tag.py).
  // Presentation-only: does NOT affect selection. `eligible` says the pick may wear
  // the pre-breakout badge; the three lists explain any disqualification.
  pre_breakout_eligibility?: {
    is_pre_breakout_setup: boolean
    eligible: boolean
    self_veto: string[]
    flow_conflicts: string[]
    demand_conflicts: string[]
    healing_exemption: boolean
    stealth_demand?: {
      ratio: number | null
      in_dryup: boolean
      window: number
    } | null
    stage?: string | null
    reason: string
  }
  // Sequential BUY-readiness verdict (backend/buy_readiness.py, 2026-09-08).
  // Structure -> Money-flow -> Trigger assembled IN ORDER (not averaged), plus a
  // data-integrity gate. `state` drives whether the card presents an actionable
  // buy: only 'buy' shows a live entry; 'watch'/'avoid' are reference-only.
  buy_readiness?: BuyReadiness | null
  composite_score?: number
}

export interface BuyReadinessLayer {
  pass: boolean
  notes: string[]
}

export interface BuyReadiness {
  state: 'buy' | 'watch' | 'avoid'
  category: string
  why: string
  layers: {
    data_integrity: BuyReadinessLayer
    structure: BuyReadinessLayer
    money_flow: BuyReadinessLayer
    trigger: BuyReadinessLayer
  }
}

// --------------------------------------------------------------------------
// Regime + envelope
// --------------------------------------------------------------------------

export interface RegimeCheck {
  symbol: string
  close?: number | null
  ma50?: number | null
  gap_pct?: number | null
  passed: boolean
  reason: string
}

export interface Regime {
  passed: boolean
  summary: string
  checks: RegimeCheck[]
}

// --------------------------------------------------------------------------
// Active positions (open holdings dashboard)
// --------------------------------------------------------------------------

export type PositionAction =
  | 'hold'
  | 'tighten_stop_45'
  | 'exit_t1'
  | 'exit_t2'
  | 'exit_stop'
  | 'exit_time_stop'
  | 'exit_final'
  | 'exit_distribution'
  | 'data_unavailable'

export type SignalState =
  | 'strong'
  | 'stable'
  | 'weakening'
  | 'flipped'
  | 'unknown'

export interface IndicatorDelta {
  name: string
  label: string
  entry_value?: number | null
  current_value?: number | null
  state: SignalState
  description: string
}

export interface Trajectory {
  overall: SignalState
  indicators: IndicatorDelta[]
  headline: string
  exit_recommendation: boolean
}

export interface TimeStops {
  day_45: string
  day_90: string
  day_180: string
}

// 5-color accumulation-strength gauge (advisory). level 1..5 = weak..strong.
// Rendered as a low->high horizontal bar. Mirrors backend/accumulation_gauge.py.
export interface AccumulationGauge {
  level: number            // 1 (red) .. 5 (dark green)
  color: string            // hex for the active level
  label: string            // FLIPPED | WARNING | CAUTION | HEALTHY | STRONG
  message: string          // one-liner incl. cadence-aware buffer text
  buffer_bucket: string    // ACT_NOW | THIS_REVIEW | NEXT_REVIEW | SKIP_ONE | SKIP_SEVERAL
  buffer_text: string      // cadence-aware advisory phrasing
  buffer_sessions: number | null   // ~trading sessions of runway to the stop
  headroom_pct: number | null      // (close - stop) / close * 100
  atr_pct: number | null           // stock's ATR(14)/close — buffer basis
  reviews_per_day: number
  reasons: string[]
  source: 'live' | 'historical' | string
  score: number | null     // 0-100, historical only
  as_of: string | null
}

// GET /api/positions/{symbol}/dates
export interface PositionDatesResponse {
  symbol: string
  dates: string[]          // newest first
}

// Advisory NSE delivery-% block (accumulation vs churn). Attached to picks and
// positions. Mirrors backend/delivery.py delivery_advisory().
export interface DeliveryInfo {
  available: boolean
  latest_pct: number | null
  latest_date: string | null
  avg_5d: number | null
  avg_15d?: number | null
  avg_20d: number | null
  avg_30d?: number | null
  trend: 'rising' | 'falling' | 'flat' | null
  level: 'strong' | 'moderate' | 'weak' | null
  note: string
  days: number
  // Additive quiet-accumulation signals (backend/delivery.py) — presentation-only.
  accum_streak_days?: number
  accum_streak_min_pct?: number
  accum_drift?: 'rising' | 'flat' | 'falling' | null
  accum_signal?: number | null   // [0,1] blendable summary used by DeliveryWeightedPicks
}

// Scoring-neutral institutional-flow strength (bulk deals + delivery %).
// Never affects selection/scoring — indicator + presentation only.
export interface FlowInterest {
  available: boolean
  score: number
  level: 'strong' | 'moderate' | 'low' | 'none'
  label?: string
  analyze?: boolean
  suppressed?: boolean
  reasons?: string[]
  vs_normal?: {
    delivery_percentile: number | null
    delivery_band?: string | null
    cohort_n?: number
  } | null
  picked_reason?: string
  components?: { deal?: unknown; delivery?: unknown }
}

// GET /api/positions/{symbol}/as_of/{date}
// "If I'd entered on `date`, is it safe or risky as of today?"
export interface PositionAsOf {
  available: boolean
  symbol: string
  date: string                       // selected hypothetical entry day
  as_of_date?: string | null         // "today" = latest data on file
  entry_price?: number | null        // that day's close
  current_price?: number | null      // latest close on file
  stop_price?: number | null
  pnl_pct?: number | null            // since the selected day
  verdict?: 'safe' | 'caution' | 'risky' | string | null
  safe?: boolean | null
  headline?: string | null
  trajectory_overall?: string | null
  accumulation_gauge?: AccumulationGauge | null
}

export type PositionOwnership = 'suggested' | 'paper' | 'live'

export interface Position {
  pick_id: string
  trace_id: string
  symbol: string
  company: string
  entry_date: string
  days_held: number
  entry_price: number
  stop_price: number
  t1_price: number
  t2_price: number
  current_price?: number | null
  pnl_pct?: number | null
  status: 'open' | 'partial_t1' | string
  hit_t1: boolean
  hit_t1_date?: string
  shares_total: number
  shares_at_t1: number
  shares_at_t2: number
  confirmation_score?: number
  headline?: string
  action: PositionAction
  action_note: string
  new_stop?: number | null
  time_stops: TimeStops
  // Q1 — expected T1 day
  expected_t1_date?: string
  expected_t1_trading_days?: number
  t1_status?: 'on_track' | 'overdue' | 'hit'
  days_to_expected_t1?: number
  // Q2 — signal trajectory since entry
  trajectory?: Trajectory | null
  // 5-color accumulation-strength gauge (advisory, additive)
  accumulation_gauge?: AccumulationGauge | null
  // Advisory NSE delivery-% (accumulation vs churn)
  delivery?: DeliveryInfo | null
  // Scoring-neutral institutional-flow interest (bulk deals + delivery %)
  flow_interest?: FlowInterest | null
  presentation_rank?: number
  // V1 — ownership + user-actual fill.
  // `entry_date` / `entry_price` / `shares_total` above are the *effective*
  // values (user's if given, scanner's otherwise); scanner_* fields carry
  // the raw scanner numbers so the UI can show both.
  ownership: PositionOwnership
  scanner_entry_date?: string
  scanner_entry_price?: number
  scanner_shares?: number
  user_entry_date?: string
  user_entry_price?: number | null
  user_shares?: number | null
  user_notes?: string
}

export interface TakePositionRequest {
  ownership: 'paper' | 'live'
  user_entry_date?: string
  user_entry_price?: number | null
  user_shares?: number | null
  user_notes?: string
}

export interface PositionsResponse {
  date_ist: string
  count: number
  positions: Position[]
  // 2026-07-18 — surfaced from middleware so the UI can render a visible
  // "synthetic data, do not trade" banner. Optional here for forward-
  // compatibility with older backend builds that don't set the field.
  demo_mode?: boolean
}

// Closest-to-firing empty-state panel: one tabbed panel replaces the old
// NearMiss / EarlyVolumeSignal / ReadyToBreak trio. Four fields per row —
// every column earns its place.

export interface PulledDownBy {
  stage_id: string | null
  label: string
  current_margin: number
  weight: number
  reason: string
}

export interface ClosestRow {
  symbol: string
  company: string
  composite_score: number
  gap_to_tau: number
  pulled_down_by: PulledDownBy
  delivery?: DeliveryInfo | null
  flow_interest?: FlowInterest | null
}

export interface ClosestToFiring {
  accumulation: ClosestRow[]
  breakout: ClosestRow[]
  overall: ClosestRow[]
}

// One row of the fresh, delivery-led analysis (backend/delivery_weighted.py).
// SCORING-NEUTRAL — its own ranking over the day's eligible field.
export interface DeliveryAnalysisRow {
  symbol: string
  company: string
  base_score: number          // raw composite S
  base_norm: number           // S scaled to the day's strongest survivor
  delivery_signal: number | null   // [0,1]; null when no delivery data
  fresh_score: number         // the ranking key = w·delivery + (1−w)·base_norm
  delivery?: DeliveryInfo | null
  in_picks: boolean           // also a volume pick today?
}

// Why a pick was moved out of the main (enter-today) buy list.
export interface NotActionableReason {
  category: string          // late_entry | extended_breakout | distribution | timing_unclear | data_integrity | setup_unconfirmed | lead_watch
  entry_timing: string
  broke_out?: boolean
  weinstein_stage?: string | null
  why: string
  // Present when the sequential BUY-readiness verdict routed this pick out.
  buy_state?: 'watch' | 'avoid'
  buy_layers?: BuyReadiness['layers']
}

export interface NotActionableRow {
  symbol: string
  company?: string | null
  rank?: number | null
  reason: NotActionableReason
}

// Coiled Accumulators — the "loaded spring" watch cohort: coiling bases still
// absorbing volume that have NOT broken out yet. Monitoring only, never a buy.
export interface CoiledAccumulatorFlow {
  obv_90d_norm_slope_pct?: number | null
  obv_180d_norm_slope_pct?: number | null
  up_down_vol_ratio_90d?: number | null
  obv_10d_norm_slope_pct?: number | null
  inflection?: string | null
  stealth_ratio?: number | null
  in_dryup?: boolean
}

export interface CoiledAccumulatorPrior {
  prior_appearances: number
  appearances_incl_today: number
  first_seen?: string | null
}

export interface CoiledAccumulatorRow {
  symbol: string
  company?: string | null
  rank?: number | null
  coil_age_days?: number | null
  flow: CoiledAccumulatorFlow
  flow_strengthening: boolean
  // Support point to enter on or before (coil floor), the top of the buy zone,
  // and the volume condition that keeps the level live.
  support_point?: number | null
  support_basis?: string | null
  entry_reference?: number | null
  volume_gate?: string | null
  also_pre_breakout: boolean
  source_section: 'main' | 'awareness'
  also_flagged?: string | null   // e.g. stale_base / late_entry when re-surfaced
  prior: CoiledAccumulatorPrior
  why: string
}

// Persistent pick FOLLOW-UP tracker — a continuous eye on previous picks (the
// open portfolio cohort), ranked by accumulation strength, each with a
// day-by-day strength trajectory from the day it was suggested to today.
export interface AccumStrength {
  score: number          // 0-100
  level: number          // 1 (weak) .. 5 (strong)
  color: string          // hex, matches the accumulation gauge palette
  label: string          // FLIPPED | WARNING | CAUTION | HEALTHY | STRONG
}

export interface AccumTrajectoryPoint {
  date: string
  score: number
  level: number
  color: string
  label: string
  close?: number | null
  obv90?: number | null   // continuous OBV-90d slope % — the volume-accumulation figure
  ud90?: number | null    // up/down volume ratio (90d)
}

export interface PickFollowupConsolidation {
  size?: 'small' | 'big' | null   // tight coil vs wide/deep base (best-effort)
  range_pct?: number | null
  days?: number
}

// Scoring-neutral conviction context (US correlation/tailwind, sector
// leadership, export exposure). CONTEXT-ONLY — never changes the coil ranking.
export interface PickContextUS {
  sp500_corr?: number | null
  nasdaq_corr?: number | null
  regime?: 'tailwind' | 'headwind' | 'neutral' | null
  note?: string
}

export interface PickContextLeadership {
  stock_return_pct: number
  bench_return_pct: number
  rel_pct: number
  label: 'leader' | 'inline' | 'laggard'
}

export interface PickContextExport {
  exposure: 'high' | 'medium' | 'low' | 'unknown'
  basis?: string | null
}

export interface PickContext {
  us?: PickContextUS
  leadership?: PickContextLeadership | null
  sector?: string | null
  export?: PickContextExport
  disclaimer?: string
}

// Leading clues that a loaded coil is starting to fire (distance to the 20d
// pivot, flow turning up, volume expanding, closing strong, recent spikes).
export type TractionLevel = 'breaking_out' | 'building' | 'early' | 'quiet' | 'unknown'

export interface PickTraction {
  level: TractionLevel
  distance_to_pivot_pct?: number | null
  pivot_price?: number | null
  clues: string[]
  note: string
}

// VPA smart-money read (Anna Coulling): structural accumulation (moderate volume
// + high delivery), quiet accumulation, no-supply dry-up, and the honest
// distribution warning. `confirmation` is the bounded volume-quality tilt already
// applied to coil_score on the backend; here it is display context only.
export interface SmartMoneySignal {
  key: string
  label: string
  kind: 'bullish' | 'bearish' | 'neutral'
  strength: number         // 0-1
  note: string
}

export interface SmartMoneyRead {
  signals: SmartMoneySignal[]
  headline: string         // dominant read for the badge ('—' when nothing)
  kind: 'bullish' | 'bearish' | 'neutral'
  confirmation: number     // 0-1 bullish confidence (0 when a warning fired)
  warning: boolean         // distribution risk flagged
}

// coiling = volume still accumulating while price stayed flat (loaded spring);
// firing = price moving off the base; weakening = accumulation faded;
// broke_down = price fell through the base; watch / no-data otherwise.
export type PickFollowupStatus =
  | 'coiling' | 'firing' | 'weakening' | 'broke_down' | 'watch' | 'no-data'

export interface PickFollowupRow {
  symbol: string
  company?: string | null
  pick_id?: string
  suggested_date: string
  days_tracked: number
  entry_price?: number | null
  stop_price?: number | null
  expected_price?: number | null      // planned target — "the expected" move
  reached_expected?: boolean | null
  current_price?: number | null
  price_change_pct?: number | null
  // Continuous coil-quality ranking metric — VOLUME-LED (volume-add is the
  // primary driver; a tight, low-variance price range is the secondary factor).
  // This, not the saturating gauge, orders the table.
  coil_score?: number | null           // 0-100, higher = better coil
  volume_add?: number | null           // 0-1, how strongly volume is still accumulating (primary)
  price_containment?: number | null    // 0-1, how TIGHT the range is (low variance; drift-tolerant)
  price_variance_pct?: number | null   // CV(%) of closes the containment is derived from
  obv90_now?: number | null            // latest OBV-90d slope %
  obv90_start?: number | null          // OBV-90d slope % at suggestion
  ud90_now?: number | null             // latest up/down volume ratio (90d)
  is_top_pick?: boolean                // the single best live coil to act on
  traction?: PickTraction              // leading clues the coil is starting to fire
  smart_money?: SmartMoneyRead         // VPA smart-money read (delivery %, no-supply, distribution)
  context?: PickContext | null         // scoring-neutral conviction context (US/sector/export)
  accum_now?: AccumStrength | null
  accum_at_suggest?: AccumStrength | null
  strength_change?: number | null
  volume_still_building?: boolean      // OBV-90d positive and not falling since suggestion
  status: PickFollowupStatus
  consolidation: PickFollowupConsolidation
  support1?: number | null
  support1_basis?: string | null
  support2?: number | null
  support2_basis?: string | null
  trajectory: AccumTrajectoryPoint[]
  why: string
}

export interface WatchlistOrigin {
  added_date: string
  added_price: number
  days_watched: number
  trigger_kind: 'breakout' | 'pocket_pivot' | string
  support_floor: number
  pivot_high?: number | null
  added_pos52?: number | null
  added_vs_ma150?: number | null
  vol_ratio_50?: number | null
  watch_score?: number | null
}

export interface TechnicalMetrics {
  close?: number | null
  ma20?: number | null
  ma50?: number | null
  ma50_slope_pct?: number | null
  ma150?: number | null
  vs_ma50_pct?: number | null
  vs_ma150_pct?: number | null
  ma150_slope_pct?: number | null
  pos_52w_pct?: number | null
  ret_30d_pct?: number | null
  ret_180d_pct?: number | null
  range_20d_pct?: number | null
  base60_depth_pct?: number | null
  lo60?: number | null
  higher_low_60d?: boolean | null
  atr_pct?: number | null
  hi20?: number | null
  lo20?: number | null
  off_hi20_pct?: number | null
  vol_ratio_50?: number | null
  vol_pctile_120?: number | null
  vol_5_50?: number | null
  ut_ratio?: number | null
  obv_20d?: number | null
  obv_90d?: number | null
  ud_20d?: number | null
  cmf_21d?: number | null
  ad_30d?: number | null
  ewm_10?: number | null
  avwap_90?: number | null
  avwap_90_slope?: number | null
  rs_60d?: number | null
  rs_120d?: number | null
  delivery_pct?: number | null
  delivery_trend?: string | null
  vol_regime?: 'accumulating' | 'stable' | 'distributing' | 'unknown' | null
  intraday_buy_pct?: number | null
  llorente_c2?: number | null
  dturn_ratio?: number | null
  flags?: {
    hr: boolean
    dv: boolean
    ltv: boolean
    mf: boolean
    ac: boolean
    cs: boolean
    br: boolean
    pp: boolean
    sb?: boolean
  }
}

export interface WeeklyExitAlert {
  tier: 'intact' | 'weakening' | 'exit_alert' | string
  reason?: string | null
  reason_label: string
  week_ending?: string | null
  weak_below_10w_streak?: number
  below_30w_streak?: number
  dist_weeks_6w?: number
}

export interface WeeklyMetrics {
  close?: number | null
  ma10?: number | null
  ma30?: number | null
  vs_ma10_pct?: number | null
  vs_ma30_pct?: number | null
  ma10_slope_pct?: number | null
  ma30_slope_pct?: number | null
  hi13w_prev?: number | null
  off_hi13w_pct?: number | null
  off_hi52w_pct?: number | null
  base12_depth_pct?: number | null
  higher_low_12w?: boolean | null
  wks_above_ma30_8?: number | null
  rs_13w?: number | null
  rs_26w?: number | null
  prior_rng4w_pct?: number | null
  rng4w_pctile?: number | null
  rng4w_over_watr?: number | null
  watr_pct?: number | null
  vol_ratio_med10?: number | null
  vol_pctile52?: number | null
  w_cloc?: number | null
  weekly_pp?: boolean
  ud_10w?: number | null
  cmf_10w?: number | null
  obv_10w?: number | null
  obv_20w?: number | null
  avwap_26w?: number | null
  avwap_26w_sl?: number | null
  dist_weeks_6w?: number
  med_turn_cr?: number | null
  weekly_delivery_pct?: number | null
  weekly_delivery_prior_med?: number | null
  weekly_delivery_sessions?: number | null
}

export interface WeeklyActiveBuyRow {
  symbol: string
  cap_category?: 'LARGE' | 'MID' | 'SMALL' | 'OTHER' | string | null
  mcap_rank?: number | null
  company?: string | null
  sector?: string | null
  promoted_week: string
  trigger_price: number
  current_price: number
  pct_from_trigger: number
  peak_pct?: number | null
  weeks_active: number
  support_floor: number
  ceiling_13w?: number | null
  review_zone_20?: number | null
  review_zone_25?: number | null
  review_zone_30?: number | null
  review_zone_50?: number | null
  stale?: boolean
  entry_status: 'safe_entry' | 'missed_early_entry' | 'review' | 'stale' | string
  alert?: WeeklyExitAlert | null
  exit_alert_week?: string | null
  score?: number | null
  last_week_ending?: string | null
  metrics?: WeeklyMetrics | null
}

export interface WeeklyWatchRow {
  symbol: string
  cap_category?: 'LARGE' | 'MID' | 'SMALL' | 'OTHER' | string | null
  mcap_rank?: number | null
  company?: string | null
  sector?: string | null
  week_ending: string
  current_price: number
  ceiling_13w?: number | null
  off_ceiling_pct?: number | null
  support_floor?: number | null
  rng4w_pctile?: number | null
  ud_10w?: number | null
  score?: number | null
  metrics?: WeeklyMetrics | null
}

export interface WeeklyExitRecord {
  symbol: string
  cap_category?: 'LARGE' | 'MID' | 'SMALL' | 'OTHER' | string | null
  mcap_rank?: number | null
  company?: string | null
  sector?: string | null
  promoted_week?: string | null
  exit_week: string
  weeks_held: number
  trigger_price?: number | null
  exit_price?: number | null
  return_pct?: number | null
  reason?: string | null
  reason_label?: string | null
}

export interface WeeklyAccumulationSnapshot {
  completed_week_ending?: string | null
  current_week_in_progress?: boolean
  pocket_pivot_enabled?: boolean
  base_floor_guard_enabled?: boolean
  exit_model?: 'stage4_e3' | 'legacy_e2' | string
  max_hold_weeks?: number
  safe_entry_band_pct?: number
  active_buys: WeeklyActiveBuyRow[]
  watch: WeeklyWatchRow[]
  recent_exits: WeeklyExitRecord[]
  replayed_weeks?: string[]
  stats: {
    active_buys_total: number
    safe_entry_count?: number
    review_count?: number
    stale_count?: number
    intact_count: number
    weakening_count: number
    exit_alert_count: number
    watch_total: number
    new_buys_this_week: number
  }
}

export interface PersistentActiveBuyRow {
  symbol: string
  cap_category?: 'LARGE' | 'MID' | 'SMALL' | 'OTHER' | string | null
  mcap_rank?: number | null
  company?: string | null
  sector?: string | null
  promoted_date: string
  trigger_price: number
  trigger_kind: 'breakout' | 'pocket_pivot' | string
  added_date: string
  added_price: number
  days_watched: number
  days_since_promotion: number
  current_price: number
  pct_from_trigger: number
  peak_pct_since_trigger?: number | null
  stale?: boolean
  entry_status: 'safe_entry' | 'missed_early_entry' | 'review' | 'stale' | string
  flow_status: 'intact' | 'selling_warning' | string
  support_floor: number
  base60_floor?: number | null
  base60_depth_pct?: number | null
  invalidation_floor?: number | null
  safe_entry_max?: number | null
  review_zone_20?: number | null
  review_zone_25?: number | null
  review_zone_30?: number | null
  review_zone_50?: number | null
  pivot_high?: number | null
  watch_score?: number | null
  avwap_90?: number | null
  rs_60d?: number | null
  rs_120d?: number | null
  obv_20d?: number | null
  obv_90d?: number | null
  cmf_21d?: number | null
  delivery_pct?: number | null
  delivery_trend?: string | null
  weekly_exit_alert?: WeeklyExitAlert | null
  metrics?: TechnicalMetrics | null
}

export interface WatchlistActiveRow {
  symbol: string
  cap_category?: 'LARGE' | 'MID' | 'SMALL' | 'OTHER' | string | null
  mcap_rank?: number | null
  company?: string | null
  sector?: string | null
  added_date: string
  added_price: number
  current_price?: number | null
  since_added_pct?: number | null
  days_watched: number
  armed?: boolean
  pivot_high?: number | null
  distance_to_pivot_pct?: number | null
  support_floor: number
  pos_52w_pct?: number | null
  vs_ma150_pct?: number | null
  atr_pct?: number | null
  range_20d_pct?: number | null
  base60_depth_pct?: number | null
  higher_low_60d?: boolean | null
  obv_20d?: number | null
  obv_90d?: number | null
  cmf_21d?: number | null
  avwap_90?: number | null
  rs_60d?: number | null
  rs_120d?: number | null
  higher_low?: boolean
  delivery_pct?: number | null
  delivery_trend?: string | null
  watch_score?: number | null
  metrics?: TechnicalMetrics | null
}

export interface WatchlistDropRow {
  symbol: string
  cap_category?: 'LARGE' | 'MID' | 'SMALL' | 'OTHER' | string | null
  mcap_rank?: number | null
  company?: string | null
  sector?: string | null
  source?: 'watchlist' | 'active_buy' | string
  added_date?: string | null
  promoted_date?: string | null
  dropped_date: string
  days_watched: number
  added_price?: number | null
  drop_price?: number | null
  change_pct?: number | null
  reason: string
  reason_label: string
}

export interface AccumulationWatchlistSnapshot {
  date: string
  min_watch_days: number
  max_watch_days: number
  max_hold_days?: number
  strong_base_guard_enabled?: boolean
  safe_entry_band_pct?: number
  active_buys?: PersistentActiveBuyRow[]
  active: WatchlistActiveRow[]
  promoted_today: (WatchlistOrigin & {
    symbol: string
    company?: string | null
    sector?: string | null
    promoted_date: string
    entry_price: number
  })[]
  dropped_today: WatchlistDropRow[]
  failed_buys_today?: WatchlistDropRow[]
  recent_drops: WatchlistDropRow[]
  recent_failed_buys?: WatchlistDropRow[]
  replayed_dates?: string[]
  stats: {
    active_buys_total?: number
    safe_entry_count?: number
    missed_entry_count?: number
    review_count?: number
    stale_count?: number
    failed_buys_today?: number
    replayed_sessions?: number
    active_total: number
    armed_for_breakout: number
    building_base: number
    added_today: number
    dropped_today: number
    promoted_today: number
    closest_to_pivot?: {
      symbol: string
      distance_to_pivot_pct?: number | null
      pivot_high?: number | null
    } | null
  }
}

export interface MyHoldingRow {
  symbol: string
  cap_category?: 'LARGE' | 'MID' | 'SMALL' | 'OTHER' | string | null
  mcap_rank?: number | null
  company?: string | null
  sector?: string | null
  in_universe: boolean
  bar_date?: string | null
  data_status: 'ok' | 'stale' | 'short_history' | 'pending_refresh' | 'no_data' | string
  stale: boolean
  status_note?: string | null
  board_status:
    | 'both_buys'
    | 'daily_buy'
    | 'weekly_buy'
    | 'watchlist_armed'
    | 'watchlist_building'
    | 'weekly_watch'
    | 'none'
    | string
  daily_entry_status?: string | null
  weekly_entry_status?: string | null
  current_price?: number | null
  day_change_pct?: number | null
  ret_30d_pct?: number | null
  ret_180d_pct?: number | null
  vs_ma50_pct?: number | null
  vs_ma150_pct?: number | null
  pos_52w_pct?: number | null
  support_20d?: number | null
  base60_floor?: number | null
  base60_depth_pct?: number | null
  flow_status?: 'intact' | 'selling_warning' | string | null
  weekly_alert?: WeeklyExitAlert | null
  obv_20d?: number | null
  obv_90d?: number | null
  cmf_21d?: number | null
  delivery_pct?: number | null
  delivery_trend?: string | null
  rs_60d?: number | null
  rs_120d?: number | null
  metrics?: TechnicalMetrics | null
  weekly_metrics?: WeeklyMetrics | null
}

export interface HoldingMutationResponse {
  symbol: string
  removed?: boolean
  symbols: string[]
  row?: MyHoldingRow
  my_holdings: MyHoldingRow[]
}

export interface PicksResponse {
  date: string
  generated_at: string
  source: 'pipeline'
  demo_mode: boolean
  regime?: Regime
  message?: string
  picks: Pick[]
  closest_to_firing?: ClosestToFiring
  delivery_analysis?: DeliveryAnalysisRow[]
  // Picks moved out of the main (enter-today) buy list into the awareness section.
  not_actionable?: NotActionableRow[]
  // "Loaded spring" watch cohort — coiling bases still absorbing, no breakout yet.
  coiled_accumulators?: CoiledAccumulatorRow[]
  // Persistent follow-up tracker over previous picks, ranked by accumulation strength.
  pick_followup?: PickFollowupRow[]
  // Section 2 — Pullback Re-Entry Setups on previous picks with persisted interest.
  pullback_setups?: PullbackSetupRow[]
  // Stateful Early-Accumulation Watchlist (Qualify -> Track -> Drop -> Promote to BUY).
  accumulation_watchlist?: AccumulationWatchlistSnapshot | null
  // Parallel Weekly Self-Normalized Accumulation Engine + 2-Tier E2 Alert Pilot.
  weekly_accumulation?: WeeklyAccumulationSnapshot | null
  // User's invested holdings always checked in the same single run (config/my_holdings.txt).
  my_holdings?: MyHoldingRow[] | null
  // Section 2 — tiled monitoring dashboard over the recent-picks cohort.
  section2_dashboard?: Section2Dashboard
}

// Section 2 dashboard — a grid of top-5 leaderboard tiles + past-learnings tiles
// over the recent-picks cohort. Monitoring only. Built in backend/section2_dashboard.py.
export interface Section2TileRow {
  symbol: string
  display: string
  company: string
  value: string
  extra: string | null
  status: string | null
}
export interface Section2Tile {
  id: string
  title: string
  subtitle: string
  rows: Section2TileRow[]
}
export interface Section2Learning {
  id: string
  badge: string
  label: string
  why: string
  names: { symbol: string; display: string }[]
}
export interface Section2Dashboard {
  window_days: number
  cohort_size: number
  evaluated?: number
  tiles: Section2Tile[]
  learnings: Section2Learning[]
  setups: PullbackSetupRow[]
}

// Section 2 — one previous pick evaluated by the impulse -> VDU pullback ->
// breakout re-entry strategy. Numeric fields are null until that stage is reached.
export interface PullbackSetupRow {
  symbol: string
  company: string
  status:
    | 'buy_trigger'
    | 'vdu_confirmed_watch_trigger'
    | 'in_pullback_vdu_pending'
    | 'awaiting_pullback'
    | 'no_impulse'
    | 'below_50sma'
    | 'invalidated'
    | 'insufficient_history'
    | 'interest_faded'
  status_label: string
  interest: {
    persisted: boolean
    obv90_slope: number | null
    ud_ratio_90: number | null
    above_50sma: boolean | null
    delivery_pct: number | null
    reasons: string[]
  }
  day0_date: string | null
  day0_pct: number | null
  adv50: number | null
  support_base: number | null
  pullback_low: number | null
  vdu: boolean
  entry: number | null
  stop: number | null
  target1: number | null
  rr: number | null
  notes: string
}

// --------------------------------------------------------------------------
// Backtest / Simulation
// --------------------------------------------------------------------------

export interface ThresholdDeviation {
  value: number
  canonical: number
}

export interface BacktestAssumptions {
  hold_days: number
  top_n: number
  capital: number
  fill_model: string
  stop_pct: number
  t1_pct: number
  t2_pct: number
  costs_modeled: boolean
  survivorship_note: string
  thresholds?: Record<string, number>
  thresholds_deviated?: Record<string, ThresholdDeviation>
}

export interface BacktestOverrides {
  hr_parabolic_30d_max_pct?: number
  hr_extended_vs_ma50_max?: number
  lt_obv_90d_slope_min?: number
  cs_atr_pct_max?: number
  vd_dryup_ratio?: number
  br_volume_mult?: number
}

export interface BacktestGateRow {
  stage_id: string
  label: string
  passed: boolean | null
  score?: number
  features?: Record<string, unknown>
  evidence: string[]
  reason: string
  fix_point?: string
  explanation: string
}

export interface ForwardWalkBar {
  day: number
  date: string
  open: number
  high: number
  low: number
  close: number
  event: string | null
}

export interface ForwardWalk {
  entry_date?: string
  entry_px: number
  stop_px: number
  t1_px: number
  t2_px: number
  exit_reason: string
  exit_day: number
  exit_px_avg: number
  return_pct: number
  hit_t1_day: number | null
  hit_t2_day: number | null
  hit_stop_day: number | null
  daily_path: ForwardWalkBar[]
}

export interface BacktestSymbolBlock {
  symbol: string
  in_universe?: boolean
  passed_all_gates?: boolean
  killing_gate?: string | null
  killing_gate_label?: string | null
  chain?: BacktestGateRow[]
  counterfactual?: Pick & { is_counterfactual?: boolean; error?: string }
  forward?: ForwardWalk | null
  snapshot?: { company?: string | null; sector?: string | null; industry?: string | null }
  error?: string
}

export interface BacktestFunnelRow {
  stage_id: string
  label: string
  eval: number
  pass: number
  fail: number
  top_reason: string
}

export interface BacktestSelected {
  rank: number | null
  symbol: string
  company?: string | null
  confirmation: Confirmation
  payload: Pick
  forward: ForwardWalk | null
}

export interface BacktestSummary {
  n_picks: number
  hit_rate_pct: number | null
  avg_return_pct: number | null
  sum_return_pct: number | null
}

export type ScanGateId = 'U' | 'I' | 'HR' | 'LT' | 'CS' | 'VD' | 'BR'

export interface ScanDay {
  date: string
  gates: Record<ScanGateId, boolean | null>
  killed_at?: string | null
  note?: string
  features?: {
    vol_ratio_5_50?: number | null
    divergence_form?: string | null
  }
}

export interface ScanCounts {
  [gateId: string]: { eval: number; pass: number; fail: number }
}

export interface ScanFullPass {
  as_of: string
  forward: ForwardWalk | null
}

export interface ScanResponse {
  mode: 'C'
  scope: 'symbol'
  symbol: string
  start: string
  end: string
  trading_days: number
  counts: ScanCounts
  timeline: ScanDay[]
  pass_dates_by_gate: Record<string, string[]>
  full_passes: ScanFullPass[]
  vol_ratio_series: Array<{
    date: string
    ratio_5_50: number | null
    vd_passed: boolean | null
  }>
  assumptions: BacktestAssumptions
  error?: string
}

// Mode C universe-scope: historical picks from the strategy over a range.
export interface StrategyPlan {
  t1_expected_days: number
  t2_expected_days: number
  t1_target_pct: number
  t2_target_pct: number
  stop_pct: number
  setup_strength: 'tight' | 'normal' | 'loose'
  rationale: string
}

export interface SetupWindows {
  lt_lookback_start: string | null
  base_start: string | null
  base_days: number
  dryup_start: string | null
  trigger_date: string
}

export interface PickMisses {
  available: boolean
  hit_t1?: boolean
  hit_t2?: boolean
  hit_stop?: boolean
  stopped_before_t1?: boolean
  mfe_pct?: number
  mae_pct?: number
  t1_delta_days?: number
  t2_delta_days?: number
}

export interface PriceBar {
  date: string
  open: number | null
  high: number | null
  low: number | null
  close: number | null
  volume: number | null
  ma50?: number | null
  ma150?: number | null
  ma200?: number | null
  atr14_pct?: number | null
  adv5?: number | null
  adv50?: number | null
  vol_ratio_5_50?: number | null
  obv?: number | null
  obv_30d_slope_pct?: number | null
  pct_above_ma150?: number | null
  ret_5d_pct?: number | null
  ret_30d_pct?: number | null
  rolling_high_20d?: number | null
  up_down?: number
}

export interface UniversePick {
  as_of: string
  entry_date: string | null
  exit_date: string | null
  rank: number | null
  symbol: string
  company: string | null
  sector: string | null
  confirmation_score: number
  confirmation_components?: Record<string, unknown>
  bonuses_fired: string[]
  headline: string | null
  entry_px: number | null
  stop_px: number | null
  target_px: number | null
  plan?: StrategyPlan
  windows?: SetupWindows
  forward: ForwardWalk | null
  gate_inputs?: Record<string, Record<string, unknown>>
  misses?: PickMisses
  price_history?: PriceBar[]
}

export interface UniverseSummary {
  trading_days: number
  regime_halt_days: number
  active_days: number
  days_with_picks: number
  total_picks: number
  unique_symbols_picked: number
  hit_rate_pct: number | null
  avg_return_pct: number | null
  sum_return_pct: number | null
}

export interface UniverseBucket {
  key?: string
  symbol?: string
  company?: string | null
  n: number
  avg_return_pct: number | null
  hit_rate_pct: number | null
}

export interface UniverseScanResponse {
  mode: 'C'
  scope: 'universe'
  symbol: null
  start: string
  end: string
  universe_size: number
  picks: UniversePick[]
  summary: UniverseSummary
  by_symbol: UniverseBucket[]
  by_quarter: UniverseBucket[]
  by_month: UniverseBucket[]
  funnel?: BacktestFunnelRow[]
  assumptions: BacktestAssumptions
  error?: string
}

export interface BacktestResponse {
  mode: 'A' | 'B' | 'C'
  as_of?: string
  regime?: Regime
  assumptions: BacktestAssumptions
  // Mode A/B fields:
  symbols?: BacktestSymbolBlock[]
  funnel?: BacktestFunnelRow[]
  selected?: BacktestSelected[]
  summary?: BacktestSummary | UniverseSummary
  // Mode C fields (single-symbol scope):
  scope?: 'symbol' | 'universe'
  symbol?: string | null
  start?: string
  end?: string
  trading_days?: number
  counts?: ScanCounts
  timeline?: ScanDay[]
  pass_dates_by_gate?: Record<string, string[]>
  full_passes?: ScanFullPass[]
  vol_ratio_series?: Array<{
    date: string
    ratio_5_50: number | null
    vd_passed: boolean | null
  }>
  // Mode C fields (universe scope):
  universe_size?: number
  picks?: UniversePick[]
  by_symbol?: UniverseBucket[]
  by_quarter?: UniverseBucket[]
  by_month?: UniverseBucket[]
  // Re-using `summary` for universe scan too (different shape; component picks)
  error?: string
  unresolved?: string[]
}

export interface BacktestRequest {
  as_of: string
  end?: string
  symbols?: string[]
  hold_days?: number
  top_n?: number
  capital?: number
  overrides?: BacktestOverrides
}

// --------------------------------------------------------------------------
// Stock-detail panel (unchanged; reads from the legacy AccumulationDTO)
// --------------------------------------------------------------------------

export type AccumVerdict = 'accumulating' | 'neutral' | 'distributing' | 'unknown'
export type WyckoffPhase =
  | 'accumulation'
  | 'markup'
  | 'distribution'
  | 'markdown'
  | 'indeterminate'

export type EntryTiming = 'early' | 'mid' | 'late' | 'missed' | 'unknown'

export type WeinsteinStage =
  | 'stage_1_base'
  | 'stage_1_to_2'
  | 'stage_2_advance'
  | 'stage_3_top'
  | 'stage_4_decline'
  | 'undefined'

export interface TargetWindow {
  center_months: number
  tolerance_months: number
  label: string
  rationale: string
}

export interface ReasoningPoint {
  label: string
  value: string
  state: 'bullish' | 'neutral' | 'bearish'
  why: string
  verify: string
}

export interface StrategySignal {
  name: string
  state: 'bullish' | 'neutral' | 'bearish'
  value: number | null
  label: string
  description: string
}

export interface Accumulation {
  days_used: number
  verdict: AccumVerdict
  wyckoff_phase: WyckoffPhase
  entry_timing: EntryTiming
  entry_timing_note: string
  accum_score: number
  one_liner: string

  // Medium-term
  vol_recent_10d: number | null
  vol_avg_30d: number | null
  vol_avg_90d: number | null
  vol_trend_pct: number | null
  up_down_vol_ratio: number | null
  obv_slope_pct: number | null
  ad_line_slope_pct: number | null
  cmf_21d: number | null
  mfi_14d: number | null
  price_tightness_pct: number | null
  price_change_30d_pct: number | null
  vwap_60d: number | null
  price_vs_vwap_pct: number | null

  // Long-term
  weinstein_stage: WeinsteinStage
  weinstein_note: string
  ma_30w: number | null
  ma_30w_slope_pct: number | null
  ma_50d: number | null
  ma_150d: number | null
  ma_200d: number | null
  minervini_template: boolean
  obv_slope_90d_pct: number | null
  obv_slope_180d_pct: number | null
  cmf_60d: number | null
  up_down_vol_ratio_90d: number | null
  base_length_days: number
  vol_qoq_growth_pct: number | null
  price_change_180d_pct: number | null

  // Patterns
  pocket_pivot_count_30d: number
  volume_dry_up: boolean
  canslim_breakout: boolean
  volume_event?: VolumeEvent | null

  // Block + Bulk deals
  block_deal_buy_count_30d: number
  block_deal_sell_count_30d: number
  block_deal_net_qty_ratio: number

  signals: StrategySignal[]
}

export type HealthStatus = 'ok' | 'warn' | 'error'
export type HealthOverall = 'green' | 'yellow' | 'red'

export interface HealthItem {
  id: string
  label: string
  path: string
  status: HealthStatus
  detail: string
  fix: string | null
  last_modified: string | null
}

export interface HealthGroup {
  name: string
  items: HealthItem[]
}

export interface DataHealthReport {
  overall: HealthOverall
  checked_at: string
  summary: { ok: number; warn: number; error: number; total: number }
  groups: HealthGroup[]
}

export interface StockDetail {
  symbol: string
  company: string
  sector: string | null
  industry: string | null
  current: number | null
  day_change_pct: number | null
  fifty_two_w_high: number | null
  fifty_two_w_low: number | null
  ma200: number | null
  return_3m_pct: number | null
  return_1y_pct: number | null
  accumulation: Accumulation
  history_6m: { date: string; close: number }[]
  pick_today: Pick | null
  demo_mode: boolean
}
