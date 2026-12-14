from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class MarketPrice(Base):
    __tablename__ = "market_prices"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(32), nullable=False, index=True)  # e.g., XAUUSD, GC=F, DX-Y.NYB, SI=F, ^TNX, EURUSD=X, JPY=X
    instrument_type = Column(String(32), nullable=False, default="spot")  # spot, futures, index, yield, fx
    timeframe = Column(String(16), nullable=False, default="1h")  # 5m, 15m, 30m, 1h, 4h, 1d
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=True)  # None if unavailable; never fabricate spot volume from futures
    data_quality = Column(String(32), nullable=False, default="delayed")  # live, delayed, historical
    source = Column(String(64), nullable=False)
    source_symbol = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("symbol", "timeframe", "timestamp", name="uq_market_price_sym_tf_ts"),
        Index("ix_market_price_lookup", "symbol", "timeframe", "timestamp"),
    )


class EconomicEvent(Base):
    __tablename__ = "economic_events"

    id = Column(Integer, primary_key=True, index=True)
    external_id = Column(String(128), nullable=False, unique=True)
    title = Column(String(256), nullable=False, index=True)
    country = Column(String(16), nullable=False, default="US")
    currency = Column(String(8), nullable=False, default="USD")
    category = Column(String(64), nullable=False, default="macro")  # inflation, employment, central_bank, gdp, housing
    event_time = Column(DateTime(timezone=True), nullable=False, index=True)
    impact_level = Column(String(16), nullable=False, default="HIGH")  # HIGH, MEDIUM, LOW
    previous_value = Column(String(64), nullable=True)
    forecast_value = Column(String(64), nullable=True)
    actual_value = Column(String(64), nullable=True)
    surprise = Column(Float, nullable=True)
    surprise_direction = Column(String(32), nullable=True)  # BEAT, MISS, INLINE
    gold_reaction_summary = Column(Text, nullable=True)
    historical_reaction_avg = Column(Float, nullable=True)
    pre_event_scenarios = Column(JSON, nullable=True)
    post_event_analysis = Column(JSON, nullable=True)
    source = Column(String(64), nullable=False)
    source_url = Column(String(512), nullable=True)
    data_quality = Column(String(32), nullable=False, default="scheduled")
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id = Column(Integer, primary_key=True, index=True)
    content_hash = Column(String(64), nullable=False, unique=True, index=True)
    headline = Column(String(512), nullable=False)
    summary = Column(Text, nullable=True)
    source = Column(String(128), nullable=False, index=True)
    source_url = Column(String(1024), nullable=False)
    category = Column(String(64), nullable=False, default="macro", index=True)
    claim_type = Column(String(32), nullable=False, default="actual_news")  # actual_news, market_expectation, analyst_opinion, rumor, official_announcement
    published_at = Column(DateTime(timezone=True), nullable=False, index=True)
    event_time = Column(DateTime(timezone=True), nullable=True)
    affected_instruments = Column(JSON, nullable=False, default=list)
    important_facts = Column(JSON, nullable=False, default=list)
    importance_level = Column(String(16), nullable=False, default="MEDIUM")
    duplicate_group_id = Column(String(64), nullable=True, index=True)
    is_conflicting = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    sentiment = relationship("NewsSentiment", back_populates="article", uselist=False, cascade="all, delete-orphan")


class NewsSentiment(Base):
    __tablename__ = "news_sentiment"

    id = Column(Integer, primary_key=True, index=True)
    article_id = Column(Integer, ForeignKey("news_articles.id", ondelete="CASCADE"), nullable=False, unique=True)
    gold_bias = Column(String(32), nullable=False, index=True)  # BULLISH_GOLD, BEARISH_GOLD, NEUTRAL, MIXED, UNCERTAIN
    usd_impact = Column(String(32), nullable=False, default="NEUTRAL")
    sentiment_score = Column(Float, nullable=False, default=0.0)  # -1.0 to +1.0
    confidence = Column(Float, nullable=False, default=0.0)
    rationale = Column(Text, nullable=False)
    classified_by = Column(String(64), nullable=False, default="rule_nlp_v1")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    article = relationship("NewsArticle", back_populates="sentiment")


class SocialPost(Base):
    __tablename__ = "social_posts"

    id = Column(Integer, primary_key=True, index=True)
    post_hash = Column(String(64), nullable=False, unique=True, index=True)
    platform = Column(String(32), nullable=False, index=True)  # reddit, tradingview, youtube, x, telegram
    author = Column(String(128), nullable=True)
    author_type = Column(String(32), nullable=False, default="retail")  # retail, analyst, media
    title = Column(String(512), nullable=True)
    content = Column(Text, nullable=False)
    source_url = Column(String(1024), nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=False, index=True)
    engagement_score = Column(Integer, nullable=False, default=0)
    is_filtered_spam = Column(Boolean, default=False, nullable=False)
    filter_reason = Column(String(128), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    sentiment = relationship("SocialSentiment", back_populates="post", uselist=False, cascade="all, delete-orphan")


class SocialSentiment(Base):
    __tablename__ = "social_sentiment"

    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(Integer, ForeignKey("social_posts.id", ondelete="CASCADE"), nullable=False, unique=True)
    classification = Column(String(32), nullable=False, index=True)  # BULLISH, BEARISH, NEUTRAL, SHORT_BULLISH, SHORT_BEARISH, LONG_BULLISH, LONG_BEARISH, UNCERTAIN
    narrative_tags = Column(JSON, nullable=False, default=list)
    emotion_flags = Column(JSON, nullable=False, default=list)  # fomo, panic, overcrowded, contrarian
    sentiment_score = Column(Float, nullable=False, default=0.0)
    confidence = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    post = relationship("SocialPost", back_populates="sentiment")


class InstitutionalPosition(Base):
    __tablename__ = "institutional_positions"

    id = Column(Integer, primary_key=True, index=True)
    report_date = Column(DateTime(timezone=True), nullable=False, index=True)
    release_date = Column(DateTime(timezone=True), nullable=True)
    commodity = Column(String(64), nullable=False, default="GOLD - COMMODITY EXCHANGE INC.")
    managed_money_long = Column(Float, nullable=True)
    managed_money_short = Column(Float, nullable=True)
    managed_money_net = Column(Float, nullable=True)
    commercial_long = Column(Float, nullable=True)
    commercial_short = Column(Float, nullable=True)
    commercial_net = Column(Float, nullable=True)
    non_commercial_long = Column(Float, nullable=True)
    non_commercial_short = Column(Float, nullable=True)
    non_commercial_net = Column(Float, nullable=True)
    open_interest = Column(Float, nullable=True)
    weekly_change_mm_net = Column(Float, nullable=True)
    long_short_ratio = Column(Float, nullable=True)
    crowding_percentile = Column(Float, nullable=True)
    bias = Column(String(32), nullable=False, default="NEUTRAL")
    source = Column(String(64), nullable=False, default="CFTC COT")
    source_url = Column(String(512), nullable=True)
    data_quality = Column(String(32), nullable=False, default="delayed_weekly")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("report_date", "commodity", "source", name="uq_cftc_report_commodity"),
    )


class ETFFlow(Base):
    __tablename__ = "etf_flows"

    id = Column(Integer, primary_key=True, index=True)
    ticker = Column(String(16), nullable=False, index=True)  # GLD, IAU, GLDM, SGOL
    fund_name = Column(String(128), nullable=False)
    as_of_date = Column(DateTime(timezone=True), nullable=False, index=True)
    close_price = Column(Float, nullable=True)
    volume = Column(Float, nullable=True)
    dollar_volume = Column(Float, nullable=True)
    estimated_flow_usd_m = Column(Float, nullable=True)
    holdings_tonnes = Column(Float, nullable=True)
    holdings_change_tonnes = Column(Float, nullable=True)
    flow_direction = Column(String(16), nullable=False, default="NEUTRAL")  # INFLOW, OUTFLOW, NEUTRAL
    source = Column(String(64), nullable=False)
    source_url = Column(String(512), nullable=True)
    data_quality = Column(String(32), nullable=False, default="delayed")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("ticker", "as_of_date", "source", name="uq_etf_ticker_date_src"),
    )


class CentralBankData(Base):
    __tablename__ = "central_bank_data"

    id = Column(Integer, primary_key=True, index=True)
    country = Column(String(64), nullable=False, index=True)
    central_bank = Column(String(128), nullable=False)
    period = Column(String(32), nullable=False)  # e.g. 2026-Q3 or 2026-10
    reported_date = Column(DateTime(timezone=True), nullable=False, index=True)
    net_purchase_tonnes = Column(Float, nullable=True)
    total_reserves_tonnes = Column(Float, nullable=True)
    pct_of_reserves = Column(Float, nullable=True)
    action = Column(String(32), nullable=False, default="HOLD")  # BUY, SELL, HOLD, ANNOUNCEMENT
    summary = Column(Text, nullable=True)
    source = Column(String(128), nullable=False)
    source_url = Column(String(512), nullable=True)
    data_quality = Column(String(32), nullable=False, default="delayed_monthly")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("country", "period", "source", name="uq_cb_country_period_src"),
    )


class TechnicalIndicator(Base):
    __tablename__ = "technical_indicators"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    timeframe = Column(String(16), nullable=False, index=True)
    calculated_at = Column(DateTime(timezone=True), nullable=False, index=True)
    price = Column(Float, nullable=False)
    rsi_14 = Column(Float, nullable=True)
    macd = Column(Float, nullable=True)
    macd_signal = Column(Float, nullable=True)
    macd_hist = Column(Float, nullable=True)
    atr_14 = Column(Float, nullable=True)
    sma_20 = Column(Float, nullable=True)
    sma_50 = Column(Float, nullable=True)
    sma_200 = Column(Float, nullable=True)
    ema_20 = Column(Float, nullable=True)
    ema_50 = Column(Float, nullable=True)
    pdh = Column(Float, nullable=True)
    pdl = Column(Float, nullable=True)
    pwh = Column(Float, nullable=True)
    pwl = Column(Float, nullable=True)
    support_levels = Column(JSON, nullable=False, default=list)
    resistance_levels = Column(JSON, nullable=False, default=list)
    structure_bias = Column(String(32), nullable=False, default="NEUTRAL")  # BULLISH, BEARISH, RANGING
    bos_events = Column(JSON, nullable=False, default=list)
    mss_events = Column(JSON, nullable=False, default=list)
    fvg_zones = Column(JSON, nullable=False, default=list)
    order_blocks = Column(JSON, nullable=False, default=list)
    liquidity_sweeps = Column(JSON, nullable=False, default=list)
    session_levels = Column(JSON, nullable=False, default=dict)


class AIPrediction(Base):
    __tablename__ = "ai_predictions"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    symbol = Column(String(32), nullable=False, default="XAUUSD")
    timeframe = Column(String(16), nullable=False, index=True)  # 5m, 15m, 30m, 1h, 4h, 1d
    direction = Column(String(32), nullable=False, index=True)  # BULLISH, BEARISH, NEUTRAL, NO_PREDICTION
    bullish_probability = Column(Float, nullable=True)
    bearish_probability = Column(Float, nullable=True)
    neutral_probability = Column(Float, nullable=True)
    confidence_score = Column(Float, nullable=True)
    model_status = Column(String(64), nullable=False)  # calibrated_ml_ensemble, preliminary_rule_based, insufficient_data
    model_version = Column(String(64), nullable=False)
    sample_size = Column(Integer, nullable=False, default=0)
    reference_price = Column(Float, nullable=True)
    target_eval_time = Column(DateTime(timezone=True), nullable=True, index=True)
    component_outputs = Column(JSON, nullable=False, default=dict)
    supporting_factors = Column(JSON, nullable=False, default=list)
    contradicting_factors = Column(JSON, nullable=False, default=list)
    upcoming_risks = Column(JSON, nullable=False, default=list)
    invalidation_conditions = Column(JSON, nullable=False, default=list)
    limitations = Column(Text, nullable=True)
    news_category_context = Column(String(64), nullable=True)

    result = relationship("PredictionResult", back_populates="prediction", uselist=False, cascade="all, delete-orphan")


class PredictionResult(Base):
    __tablename__ = "prediction_results"

    id = Column(Integer, primary_key=True, index=True)
    prediction_id = Column(Integer, ForeignKey("ai_predictions.id", ondelete="CASCADE"), nullable=False, unique=True)
    evaluated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    entry_price = Column(Float, nullable=False)
    actual_price = Column(Float, nullable=False)
    price_change_pct = Column(Float, nullable=False)
    actual_direction = Column(String(32), nullable=False)  # BULLISH, BEARISH, NEUTRAL
    is_correct = Column(Boolean, nullable=False)
    brier_score = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)

    prediction = relationship("AIPrediction", back_populates="result")


class ResearchReport(Base):
    __tablename__ = "research_reports"

    id = Column(Integer, primary_key=True, index=True)
    report_type = Column(String(64), nullable=False, index=True)  # daily_outlook, weekly_outlook, pre_cpi, pre_nfp, post_fomc, institutional, sentiment, scenario
    title = Column(String(256), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    direction_bias = Column(String(32), nullable=False, default="NEUTRAL")
    executive_summary = Column(Text, nullable=False)
    sections = Column(JSON, nullable=False)  # All 13 structured sections
    source_references = Column(JSON, nullable=False, default=list)
    markdown_path = Column(String(512), nullable=True)


class DataSourceStatus(Base):
    __tablename__ = "data_source_status"

    id = Column(Integer, primary_key=True, index=True)
    source_name = Column(String(64), nullable=False, unique=True, index=True)
    category = Column(String(32), nullable=False)  # market, news, calendar, institutional, social, ai
    provider_type = Column(String(32), nullable=False, default="free_public")  # free_public, api_key_optional, api_key_required
    is_configured = Column(Boolean, default=True, nullable=False)
    status = Column(String(32), nullable=False, default="UNKNOWN")  # HEALTHY, DEGRADED, UNAVAILABLE, NOT_CONFIGURED
    freshness = Column(String(32), nullable=False, default="unavailable")  # live, delayed, historical, unavailable
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    rate_limit_status = Column(String(128), nullable=True)
    limitations = Column(Text, nullable=True)
    docs_url = Column(String(512), nullable=True)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    event_type = Column(String(64), nullable=False, index=True)  # high_impact_news, bias_change, institutional_shift, sentiment_spike, conflict_detected, prediction_invalidated
    severity = Column(String(16), nullable=False, default="INFO")  # INFO, WARNING, CRITICAL
    title = Column(String(256), nullable=False)
    message = Column(Text, nullable=False)
    channel = Column(String(32), nullable=False, default="dashboard")
    delivered = Column(Boolean, default=True, nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    metadata_json = Column(JSON, nullable=False, default=dict)


class SystemLog(Base):
    __tablename__ = "system_logs"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    level = Column(String(16), nullable=False, default="INFO")
    module = Column(String(64), nullable=False)
    message = Column(Text, nullable=False)
    details = Column(JSON, nullable=True)


class UserSettings(Base):
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(64), nullable=False, unique=True)
    value = Column(JSON, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class CommunityPollVote(Base):
    __tablename__ = "community_poll_votes"

    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    timeframe = Column(String(16), nullable=False, default="1h")
    vote = Column(String(16), nullable=False, index=True)  # BUY, SELL, WAIT
    voter_label = Column(String(64), nullable=False, default="Trader")
    note = Column(String(256), nullable=True)


class GroupSignalEntry(Base):
    __tablename__ = "group_signal_entries"

    id = Column(Integer, primary_key=True, index=True)
    entry_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    platform = Column(String(32), nullable=False, index=True)  # telegram, whatsapp, instagram, public_telegram, other
    group_name = Column(String(128), nullable=False)
    entry_type = Column(String(16), nullable=False, default="signal")  # poll, signal
    direction = Column(String(16), nullable=False, index=True)  # BUY, SELL, WAIT
    buy_pct = Column(Float, nullable=True)
    sell_pct = Column(Float, nullable=True)
    extracted_levels = Column(JSON, nullable=False, default=dict)  # entry, tp, sl
    raw_text = Column(Text, nullable=False)
    ai_summary = Column(Text, nullable=False)
    source_url = Column(String(512), nullable=True)


class TrackedPublicChannel(Base):
    __tablename__ = "tracked_public_channels"

    id = Column(Integer, primary_key=True, index=True)
    platform = Column(String(32), nullable=False, default="public_telegram")
    username = Column(String(128), nullable=False, unique=True)
    display_name = Column(String(128), nullable=True)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
