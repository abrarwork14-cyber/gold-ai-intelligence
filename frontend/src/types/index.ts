export type PageId =
  | 'overview'
  | 'prediction'
  | 'news'
  | 'institutional'
  | 'sentiment'
  | 'calendar'
  | 'market'
  | 'technical'
  | 'reports'
  | 'performance'
  | 'sources'
  | 'settings';

export type DirectionBias = 'BULLISH' | 'BEARISH' | 'NEUTRAL' | 'NO_PREDICTION';

export interface MarketInstrumentQuote {
  symbol: string;
  label: string;
  instrument_type: string;
  price: number | null;
  change_pct: number | null;
  high_24h: number | null;
  low_24h: number | null;
  volume: number | null;
  timestamp: string | null;
  data_quality: 'live' | 'delayed' | 'historical' | 'unavailable';
  source: string;
  source_symbol?: string | null;
  note?: string | null;
}

export interface CandlePoint {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number | null;
}

export interface NewsItem {
  id: number;
  headline: string;
  summary: string | null;
  source: string;
  source_url: string;
  category: string;
  claim_type: string;
  published_at: string;
  affected_instruments: string[];
  important_facts: string[];
  importance_level: string;
  is_conflicting: boolean;
  duplicate_group_id?: string | null;
  gold_bias: string;
  usd_impact: string;
  sentiment_score: number;
  confidence: number;
  rationale: string;
}

export interface EconomicEventItem {
  id: number;
  title: string;
  country: string;
  currency: string;
  category: string;
  event_time: string;
  impact_level: 'HIGH' | 'MEDIUM' | 'LOW';
  previous_value: string | null;
  forecast_value: string | null;
  actual_value: string | null;
  surprise: number | null;
  surprise_direction: string | null;
  gold_reaction_summary: string | null;
  historical_reaction_avg: number | null;
  pre_event_scenarios?: Record<string, unknown> | null;
  post_event_analysis?: Record<string, unknown> | null;
  source: string;
  source_url: string | null;
  data_quality: string;
}

export interface InstitutionalPositionItem {
  report_date: string;
  release_date: string | null;
  commodity: string;
  managed_money_long: number | null;
  managed_money_short: number | null;
  managed_money_net: number | null;
  commercial_long: number | null;
  commercial_short: number | null;
  commercial_net: number | null;
  non_commercial_long: number | null;
  non_commercial_short: number | null;
  non_commercial_net: number | null;
  open_interest: number | null;
  weekly_change_mm_net: number | null;
  long_short_ratio: number | null;
  crowding_percentile: number | null;
  bias: string;
  source: string;
  source_url: string | null;
  data_quality: string;
}

export interface ETFFlowItem {
  ticker: string;
  fund_name: string;
  as_of_date: string;
  close_price: number | null;
  volume: number | null;
  dollar_volume: number | null;
  estimated_flow_usd_m: number | null;
  holdings_tonnes: number | null;
  holdings_change_tonnes: number | null;
  flow_direction: string;
  source: string;
  source_url: string | null;
  data_quality: string;
}

export interface CentralBankItem {
  country: string;
  central_bank: string;
  period: string;
  reported_date: string;
  net_purchase_tonnes: number | null;
  total_reserves_tonnes: number | null;
  pct_of_reserves: number | null;
  action: string;
  summary: string | null;
  source: string;
  source_url: string | null;
  data_quality: string;
}

export interface SocialPostItem {
  id: number;
  platform: string;
  author: string | null;
  author_type: string;
  title: string | null;
  content: string;
  source_url: string;
  published_at: string;
  engagement_score: number;
  classification: string;
  narrative_tags: string[];
  emotion_flags: string[];
  sentiment_score: number;
  confidence: number;
}

export interface TechnicalSnapshot {
  symbol: string;
  timeframe: string;
  calculated_at: string;
  price: number;
  rsi_14: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_hist: number | null;
  atr_14: number | null;
  sma_20: number | null;
  sma_50: number | null;
  sma_200: number | null;
  ema_20: number | null;
  ema_50: number | null;
  pdh: number | null;
  pdl: number | null;
  pwh: number | null;
  pwl: number | null;
  support_levels: number[];
  resistance_levels: number[];
  structure_bias: string;
  bos_events: Array<Record<string, unknown>>;
  mss_events: Array<Record<string, unknown>>;
  fvg_zones: Array<Record<string, unknown>>;
  order_blocks: Array<Record<string, unknown>>;
  liquidity_sweeps: Array<Record<string, unknown>>;
  session_levels: Record<string, { high: number | null; low: number | null }>;
}

export interface PredictionRecord {
  id: number;
  created_at: string;
  symbol: string;
  timeframe: string;
  direction: DirectionBias;
  bullish_probability: number | null;
  bearish_probability: number | null;
  neutral_probability: number | null;
  confidence_score: number | null;
  model_status: string;
  model_version: string;
  sample_size: number;
  reference_price: number | null;
  target_eval_time: string | null;
  component_outputs: Record<string, unknown>;
  supporting_factors: string[];
  contradicting_factors: string[];
  upcoming_risks: string[];
  invalidation_conditions: string[];
  limitations: string | null;
  result?: {
    evaluated_at: string;
    entry_price: number;
    actual_price: number;
    price_change_pct: number;
    actual_direction: string;
    is_correct: boolean;
    brier_score: number | null;
  } | null;
}

export interface ResearchReportItem {
  id: number;
  report_type: string;
  title: string;
  created_at: string;
  direction_bias: string;
  executive_summary: string;
  sections: Record<string, unknown>;
  source_references: Array<{ title: string; source: string; url?: string; timestamp?: string }>;
  markdown_path: string | null;
}

export interface DataSourceItem {
  source_name: string;
  category: string;
  provider_type: string;
  is_configured: boolean;
  status: 'HEALTHY' | 'DEGRADED' | 'UNAVAILABLE' | 'NOT_CONFIGURED' | 'UNKNOWN';
  freshness: string;
  last_success_at: string | null;
  last_attempt_at: string | null;
  last_error: string | null;
  rate_limit_status: string | null;
  limitations: string | null;
  docs_url: string | null;
}

export interface NotificationItem {
  id: number;
  created_at: string;
  event_type: string;
  severity: 'INFO' | 'WARNING' | 'CRITICAL';
  title: string;
  message: string;
  channel: string;
  is_read: boolean;
}
