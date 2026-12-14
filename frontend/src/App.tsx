import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Clock,
  Cpu,
  Database,
  ExternalLink,
  Minus,
  Moon,
  RefreshCw,
  Sun,
  X,
} from 'lucide-react';
import { api } from '@/services/api';
import {
  EmptyState,
  Panel,
  cn,
  formatNum,
  formatUtcDate,
  parseUtcIso,
} from '@/components/TerminalUI';

const TIMEZONES = [
  { id: 'Asia/Karachi', label: 'Pakistan (PKT)' },
  { id: 'UTC', label: 'UTC' },
  { id: 'Asia/Dubai', label: 'Dubai (GST)' },
  { id: 'Europe/London', label: 'London' },
  { id: 'America/New_York', label: 'New York' },
];

const SignalBadge: React.FC<{ signal: string; size?: 'sm' | 'md' | 'lg' }> = ({
  signal,
  size = 'sm',
}) => {
  const s = (signal || 'WAIT').toUpperCase();
  const isBuy = s === 'BUY' || s.includes('BULL');
  const isSell = s === 'SELL' || s.includes('BEAR');

  const label =
    size === 'lg'
      ? isBuy
        ? 'BUY GOLD'
        : isSell
        ? 'SELL GOLD'
        : 'WAIT / HOLD'
      : isBuy
      ? 'BUY'
      : isSell
      ? 'SELL'
      : 'WAIT';

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 font-mono font-bold uppercase tracking-wider border rounded-sm',
        size === 'lg' && 'px-4 py-2.5 text-xl',
        size === 'md' && 'px-2.5 py-1 text-xs',
        size === 'sm' && 'px-2 py-0.5 text-[11px]',
        isBuy && 'text-[var(--color-bull)] border-[var(--color-bull)]/50 bg-[var(--color-bull)]/10',
        isSell && 'text-[var(--color-bear)] border-[var(--color-bear)]/50 bg-[var(--color-bear)]/10',
        !isBuy &&
          !isSell &&
          'text-[var(--text-secondary)] border-[var(--border-color)] bg-[var(--bg-elevated)]'
      )}
    >
      {isBuy ? (
        <ArrowUpRight className={size === 'lg' ? 'w-6 h-6' : 'w-3.5 h-3.5'} />
      ) : isSell ? (
        <ArrowDownRight className={size === 'lg' ? 'w-6 h-6' : 'w-3.5 h-3.5'} />
      ) : (
        <Minus className={size === 'lg' ? 'w-6 h-6' : 'w-3.5 h-3.5'} />
      )}
      {label}
    </span>
  );
};

function splitCountdown(iso: string | null | undefined, nowMs: number) {
  if (!iso) return { days: '00', hrs: '00', mins: '00', secs: '00' };
  const diff = Math.max(0, parseUtcIso(iso).getTime() - nowMs);
  const days = Math.floor(diff / 86_400_000);
  const hrs = Math.floor((diff % 86_400_000) / 3_600_000);
  const mins = Math.floor((diff % 3_600_000) / 60_000);
  const secs = Math.floor((diff % 60_000) / 1000);
  return {
    days: String(days).padStart(2, '0'),
    hrs: String(hrs).padStart(2, '0'),
    mins: String(mins).padStart(2, '0'),
    secs: String(secs).padStart(2, '0'),
  };
}

function getOpenSessions(nowMs: number) {
  const now = new Date(nowMs);
  const utcMinutes = now.getUTCHours() * 60 + now.getUTCMinutes();
  const list = [
    { name: 'Asia', open: 0, close: 9 * 60 },
    { name: 'London', open: 7 * 60, close: 16 * 60 },
    { name: 'New York', open: 12 * 60, close: 21 * 60 },
  ];
  return list.map((s) => ({
    name: s.name,
    isOpen: utcMinutes >= s.open && utcMinutes < s.close,
  }));
}

export const App: React.FC = () => {
  const [theme, setTheme] = useState<'dark' | 'light'>(() =>
    localStorage.getItem('gold_ai_theme') === 'light' ? 'light' : 'dark'
  );
  const [timezone, setTimezone] = useState<string>(
    () => localStorage.getItem('gold_ai_tz') || 'Asia/Karachi'
  );
  const [selectedEventId, setSelectedEventId] = useState<number | null>(null);
  const [newsTab, setNewsTab] = useState<'past' | 'upcoming' | 'headlines'>('past');
  const [currencyFilter, setCurrencyFilter] = useState<string>('ALL');
  const [impactFilter, setImpactFilter] = useState<string>('ALL');

  const [data, setData] = useState<any>(null);
  const [liveQuotes, setLiveQuotes] = useState<any[] | null>(null);

  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sourcesModalOpen, setSourcesModalOpen] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === 'dark') root.classList.add('dark');
    else root.classList.remove('dark');
    localStorage.setItem('gold_ai_theme', theme);
  }, [theme]);

  useEffect(() => {
    localStorage.setItem('gold_ai_tz', timezone);
  }, [timezone]);

  useEffect(() => {
    const t = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const loadDashboard = useCallback(async () => {
    setError(null);
    try {
      const res = await api.getSimpleDashboard('5m', selectedEventId);
      setData(res);
      setLiveQuotes(null);
    } catch (err: any) {
      setError(err.message || 'Cannot reach backend server.');
    } finally {
      setLoading(false);
    }
  }, [selectedEventId]);

  useEffect(() => {
    loadDashboard();
    const timer = setInterval(loadDashboard, 60_000);
    return () => clearInterval(timer);
  }, [loadDashboard]);

  // Auto switch to Upcoming tab if there IS an upcoming high-impact event
  useEffect(() => {
    if (data?.news_center?.upcoming_news?.length > 0) {
      setNewsTab('upcoming');
    }
  }, [data?.news_center?.upcoming_news?.length]);

  useEffect(() => {
    const pulseTimer = setInterval(async () => {
      try {
        const pulse = await api.getLivePulse('5m');
        if (pulse.quotes) setLiveQuotes(pulse.quotes);
      } catch {
        // ignore transient pulse errors
      }
    }, 15_000);
    return () => clearInterval(pulseTimer);
  }, []);

  const handleSyncNow = async () => {
    setSyncing(true);
    setError(null);
    try {
      await api.syncAll();
      await loadDashboard();
    } catch (err: any) {
      setError(err.message || 'Refresh failed.');
    } finally {
      setSyncing(false);
    }
  };

  const quotesMap = useMemo(() => {
    const m: Record<string, any> = {};
    for (const q of liveQuotes || []) m[q.symbol] = q;
    return m;
  }, [liveQuotes]);

  const xau = quotesMap['XAUUSD'] || data?.market_strip?.xauusd;

  const newsCenter = data?.news_center || {};
  const nextEvent = data?.next_high_impact_event;
  const upcomingHighEvents = data?.upcoming_high_events || [];
  const eventPred = nextEvent?.pre_news_prediction;
  const eventPart = nextEvent?.participants;
  const eventHist = nextEvent?.historical_reaction;
  const buzz = data?.internet_and_platform || {};

  const clockStr = useMemo(() => {
    try {
      return new Intl.DateTimeFormat('en-GB', {
        timeZone: timezone,
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
      }).format(new Date(nowMs));
    } catch {
      return new Date(nowMs).toISOString().slice(11, 19);
    }
  }, [nowMs, timezone]);

  const sessions = useMemo(() => getOpenSessions(nowMs), [Math.floor(nowMs / 30_000)]);
  const openSessionNames = sessions.filter((s) => s.isOpen).map((s) => s.name);
  const eventCd = splitCountdown(nextEvent?.event_time, nowMs);

  return (
    <div className="min-h-screen bg-[var(--bg-primary)] text-[var(--text-primary)]">
      {/* SIMPLE CLEAN HEADER */}
      <header className="sticky top-0 z-30 border-b border-[var(--border-color)] bg-[var(--bg-primary)]/95 backdrop-blur-sm">
        <div className="max-w-[1360px] mx-auto px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="inline-flex items-center gap-1.5 px-2 py-0.5 text-[10px] font-mono font-bold uppercase border border-[var(--color-bull)]/50 text-[var(--color-bull)] bg-[var(--color-bull)]/10 rounded-sm">
              <span className="w-1.5 h-1.5 rounded-full bg-[var(--color-bull)] animate-pulse" />
              LIVE
            </span>
            <div className="flex items-center gap-1.5">
              <Cpu className="w-4 h-4" />
              <span className="text-sm font-bold tracking-wider uppercase">GOLD AI</span>
            </div>
            <span className="hidden sm:inline text-xs font-mono text-[var(--text-secondary)]">
              <Clock className="w-3 h-3 inline mr-1" />
              {clockStr}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Live Gold Price Pill */}
            <div className="px-3 py-1.5 border border-[var(--border-color)] bg-[var(--bg-card)] rounded-sm text-xs font-mono tabular-nums">
              <span className="text-[var(--text-secondary)] mr-1.5">GOLD</span>
              <span className="font-bold">
                {xau?.price != null ? formatNum(xau.price, 2, '$') : '—'}
              </span>
              {xau?.change_pct != null && (
                <span
                  className={cn(
                    'ml-1.5',
                    xau.change_pct >= 0 ? 'text-[var(--color-bull)]' : 'text-[var(--color-bear)]'
                  )}
                >
                  {xau.change_pct >= 0 ? '+' : ''}
                  {xau.change_pct.toFixed(2)}%
                </span>
              )}
            </div>

            <select
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              aria-label="Select timezone"
              className="bg-[var(--bg-card)] border border-[var(--border-color)] text-xs px-2 py-1.5 rounded-sm"
            >
              {TIMEZONES.map((tz) => (
                <option key={tz.id} value={tz.id}>
                  {tz.label}
                </option>
              ))}
            </select>

            <button
              onClick={handleSyncNow}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[var(--text-primary)] text-[var(--bg-primary)] rounded-sm disabled:opacity-50"
            >
              <RefreshCw className={cn('w-3.5 h-3.5', syncing && 'animate-spin')} />
              {syncing ? 'Refreshing...' : 'Refresh'}
            </button>

            <button
              onClick={() => setSourcesModalOpen(true)}
              className="p-1.5 border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-[var(--text-primary)] rounded-sm"
              title={`Data Sources (${buzz.sources_healthy ?? 0}/${buzz.sources_total ?? 0} Active)`}
            >
              <Database className="w-4 h-4" />
            </button>

            <button
              onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              aria-label="Toggle color theme"
              className="p-1.5 border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-[var(--text-primary)] rounded-sm"
            >
              {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-[1360px] mx-auto px-4 py-4 space-y-5">
        {error && (
          <div className="border border-[var(--color-warn)]/50 bg-[var(--color-warn)]/5 px-3.5 py-2.5 rounded-sm text-xs flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-[var(--color-warn)] shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {!data && loading ? (
          <div className="py-20 text-center text-sm text-[var(--text-secondary)]">
            Loading live Gold market & AI predictions...
          </div>
        ) : !data ? (
          <EmptyState
            title="Ready to Start"
            description="Click Refresh to load live Gold prices, high-impact news, and AI predictions."
            actionLabel="Refresh Now"
            onAction={handleSyncNow}
            loading={syncing}
          />
        ) : (
          <>
            {/* NEXT HIGH-IMPACT NEWS INTELLIGENCE & PRE-NEWS CROWD PREDICTION */}
            {nextEvent ? (
              <section className="border border-[var(--border-color)] bg-[var(--bg-card)] rounded-sm p-4 space-y-3.5">
                {/* Header: Event Name, Forecast/Previous & Countdown */}
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                      <span className="px-1.5 py-0.5 border border-[var(--color-warn)]/60 text-[var(--color-warn)] rounded-sm font-bold">
                        UPCOMING HIGH-IMPACT NEWS
                      </span>
                      <span className="px-1.5 py-0.5 border border-[var(--border-color)] text-[var(--text-primary)] rounded-sm font-semibold">
                        {nextEvent.currency || nextEvent.country}
                      </span>
                      <span className="text-[var(--text-secondary)]">
                        {formatUtcDate(nextEvent.event_time, timezone)}
                      </span>
                    </div>
                    <div className="text-base font-bold flex flex-wrap items-center gap-2">
                      <span>
                        [{nextEvent.country}] {nextEvent.title}
                      </span>
                      {eventPred?.verdict && <SignalBadge signal={eventPred.verdict} size="sm" />}
                    </div>
                    <div className="text-xs text-[var(--text-secondary)]">
                      Expected:{' '}
                      <strong className="text-[var(--text-primary)]">
                        {nextEvent.forecast_value || 'Awaiting Consensus'}
                      </strong>{' '}
                      • Previous:{' '}
                      <strong className="text-[var(--text-primary)]">
                        {nextEvent.previous_value || '—'}
                      </strong>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 font-mono shrink-0">
                    {[
                      ['DAYS', eventCd.days],
                      ['HRS', eventCd.hrs],
                      ['MIN', eventCd.mins],
                      ['SEC', eventCd.secs],
                    ].map(([lbl, val]) => (
                      <div
                        key={lbl}
                        className="w-14 border border-[var(--border-color)] bg-[var(--bg-primary)] py-1.5 text-center rounded-sm"
                      >
                        <div className="text-base font-bold tabular-nums">{val}</div>
                        <div className="text-[9px] text-[var(--text-secondary)]">{lbl}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Switcher Pills for Next Upcoming High-Impact Events */}
                {upcomingHighEvents.length > 1 && (
                  <div className="flex flex-wrap items-center gap-1.5 border-t border-[var(--border-color)] pt-2.5">
                    <span className="text-[10px] font-mono uppercase text-[var(--text-secondary)] mr-1">
                      Select News:
                    </span>
                    {upcomingHighEvents.slice(0, 8).map((evItem: any) => {
                      const isActive = evItem.id === nextEvent.id;
                      return (
                        <button
                          key={evItem.id}
                          type="button"
                          onClick={() => setSelectedEventId(evItem.id)}
                          className={cn(
                            'px-2 py-1 text-[11px] font-mono border rounded-sm transition-colors text-left',
                            isActive
                              ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                              : 'bg-[var(--bg-primary)] border-[var(--border-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                          )}
                        >
                          {evItem.currency || evItem.country} • {evItem.title.length > 26 ? `${evItem.title.slice(0, 26)}…` : evItem.title}
                        </button>
                      );
                    })}
                  </div>
                )}

                {/* Event-Specific Prediction + What People / Big Players Are Doing */}
                {eventPred && eventPart && (
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 border-t border-[var(--border-color)] pt-3">
                    {/* Left: AI Pre-News Prediction & Gold Reaction Plan */}
                    <div className="lg:col-span-6 border border-[var(--border-color)] bg-[var(--bg-primary)] p-3.5 rounded-sm space-y-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-xs uppercase tracking-wider text-[var(--text-primary)]">
                          AI Prediction For This News
                        </span>
                        <SignalBadge signal={eventPred.verdict} size="md" />
                      </div>
                      <p className="text-[var(--text-secondary)] leading-relaxed">
                        {eventPred.expectation_summary}
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                        <div className="border border-[var(--color-bull)]/40 bg-[var(--color-bull)]/5 p-2.5 rounded-sm">
                          <div className="font-bold text-[var(--color-bull)] mb-1">IF GOLD GOES UP (BUY)</div>
                          <div className="text-[var(--text-secondary)] leading-snug">{eventPred.buy_rule}</div>
                        </div>
                        <div className="border border-[var(--color-bear)]/40 bg-[var(--color-bear)]/5 p-2.5 rounded-sm">
                          <div className="font-bold text-[var(--color-bear)] mb-1">IF GOLD GOES DOWN (SELL)</div>
                          <div className="text-[var(--text-secondary)] leading-snug">{eventPred.sell_rule}</div>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)] border-t border-[var(--border-color)] pt-2">
                        <span>
                          <strong className="text-[var(--color-warn)]">Safety Tip:</strong> Wait 5–15 mins after news drops before entering so fake spikes settle.
                        </span>
                        {eventHist && eventHist.sample_count > 0 && (
                          <span className="font-mono">
                            Past {eventHist.sample_count} releases: avg move{' '}
                            <strong className="text-[var(--text-primary)]">±${eventHist.avg_move_usd}</strong>{' '}
                            ({eventHist.up_count} UP / {eventHist.down_count} DOWN)
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Right: What Traders & Big Players Are Doing For This News */}
                    <div className="lg:col-span-6 border border-[var(--border-color)] bg-[var(--bg-primary)] p-3.5 rounded-sm space-y-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-xs uppercase tracking-wider text-[var(--text-primary)]">
                          What Traders &amp; Big Banks Are Doing
                        </span>
                        <div className="flex items-center gap-3 font-mono font-bold text-xs">
                          <span className="text-[var(--color-bull)]">BUY {eventPart.buy_pct}%</span>
                          <span className="text-[var(--text-secondary)]">WAIT {eventPart.wait_pct}%</span>
                          <span className="text-[var(--color-bear)]">SELL {eventPart.sell_pct}%</span>
                        </div>
                      </div>

                      <div className="h-3 w-full bg-[var(--bg-elevated)] border border-[var(--border-color)] rounded-sm overflow-hidden flex">
                        <div className="h-full bg-[var(--color-bull)]" style={{ width: `${eventPart.buy_pct}%` }} />
                        <div className="flex-1" />
                        <div className="h-full bg-[var(--color-bear)]" style={{ width: `${eventPart.sell_pct}%` }} />
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {(eventPart.pillars || []).map((p: any) => (
                          <div
                            key={p.id}
                            className="border border-[var(--border-color)] bg-[var(--bg-card)] p-2.5 rounded-sm space-y-1 text-[11px]"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-[var(--text-primary)]">{p.label}</span>
                              <SignalBadge signal={p.action} size="sm" />
                            </div>
                            <div className="text-[var(--text-secondary)] leading-snug">{p.note}</div>
                          </div>
                        ))}
                      </div>

                      {eventPart.squeeze_warning && (
                        <div className="border border-[var(--color-warn)]/50 bg-[var(--color-warn)]/10 px-2.5 py-2 rounded-sm text-[11px] flex items-start gap-1.5">
                          <AlertTriangle className="w-3.5 h-3.5 text-[var(--color-warn)] shrink-0 mt-0.5" />
                          <span>{eventPart.squeeze_warning}</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {nextEvent.matched_news && nextEvent.matched_news.length > 0 && (
                  <div className="border-t border-[var(--border-color)] pt-2.5 flex flex-wrap items-center gap-2 text-[11px]">
                    <span className="font-mono uppercase text-[var(--text-secondary)] shrink-0">
                      Related News:
                    </span>
                    {nextEvent.matched_news.slice(0, 2).map((mn: any) => (
                      <a
                        key={mn.id}
                        href={mn.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 px-2 py-0.5 border border-[var(--border-color)] bg-[var(--bg-primary)] rounded-sm hover:border-[var(--text-primary)] truncate max-w-full sm:max-w-[520px]"
                      >
                        <span className="truncate">{mn.headline}</span>
                        <span className="text-[var(--text-secondary)] font-mono shrink-0">({mn.source})</span>
                        <ExternalLink className="w-3 h-3 shrink-0 text-[var(--text-secondary)]" />
                      </a>
                    ))}
                  </div>
                )}
              </section>
            ) : (
              <section className="border border-[var(--border-color)] bg-[var(--bg-card)] rounded-sm px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="px-1.5 py-0.5 text-[10px] font-mono border border-[var(--color-warn)]/60 text-[var(--color-warn)] rounded-sm font-bold">
                    HIGH IMPACT NEWS ONLY
                  </span>
                  <span className="text-[var(--text-secondary)]">
                    No more major high-impact news remaining this week. See past news moves below.
                  </span>
                </div>
                <span className="text-[11px] font-mono text-[var(--text-secondary)]">
                  Markets Open: {openSessionNames.length > 0 ? openSessionNames.join(' & ') : 'Closed (Weekend/Break)'}
                </span>
              </section>
            )}

            {/* GLOBAL NEWS & ECONOMIC CALENDAR */}
            <Panel
              title="Global News & Economic Calendar (All Currencies)"
              subtitle="Click any upcoming event row to inspect its prediction & trader positioning at the top • USD, EUR, GBP, JPY, AUD, CAD, CHF, NZD, CNY"
                rightSlot={
                  <div className="flex flex-wrap items-center gap-1.5">
                    {newsTab !== 'headlines' && (
                      <>
                        <select
                          value={currencyFilter}
                          onChange={(e) => setCurrencyFilter(e.target.value)}
                          aria-label="Filter by currency"
                          className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-[11px] font-mono px-1.5 py-1 rounded-sm"
                        >
                          {['ALL', 'USD', 'EUR', 'GBP', 'JPY', 'CAD', 'AUD', 'CHF', 'NZD', 'CNY'].map((c) => (
                            <option key={c} value={c}>
                              {c === 'ALL' ? 'All Currencies' : c}
                            </option>
                          ))}
                        </select>
                        <select
                          value={impactFilter}
                          onChange={(e) => setImpactFilter(e.target.value)}
                          aria-label="Filter by impact"
                          className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-[11px] font-mono px-1.5 py-1 rounded-sm"
                        >
                          <option value="ALL">All Impacts</option>
                          <option value="HIGH">HIGH Only</option>
                          <option value="MEDIUM">MEDIUM</option>
                          <option value="LOW">LOW</option>
                        </select>
                      </>
                    )}
                    <button
                      onClick={() => setNewsTab('past')}
                      className={cn(
                        'px-2 py-1 text-[11px] font-mono border rounded-sm',
                        newsTab === 'past'
                          ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                          : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                      )}
                    >
                      Past ({(newsCenter.past_news || []).length})
                    </button>
                    <button
                      onClick={() => setNewsTab('upcoming')}
                      className={cn(
                        'px-2 py-1 text-[11px] font-mono border rounded-sm',
                        newsTab === 'upcoming'
                          ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                          : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                      )}
                    >
                      Upcoming ({(newsCenter.upcoming_news || []).length})
                    </button>
                    <button
                      onClick={() => setNewsTab('headlines')}
                      className={cn(
                        'px-2 py-1 text-[11px] font-mono border rounded-sm',
                        newsTab === 'headlines'
                          ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                          : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                      )}
                    >
                      Headlines ({(newsCenter.current_news || []).length})
                    </button>
                  </div>
                }
                noPadding
              >
                <div className="max-h-[380px] overflow-y-auto">
                  {newsTab === 'past' && (
                    <table className="w-full text-xs">
                      <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)] sticky top-0 bg-[var(--bg-card)]">
                        <tr>
                          <th className="text-left px-3 py-2">Date & Time</th>
                          <th className="text-left px-3 py-2">Currency / Event</th>
                          <th className="text-right px-3 py-2">Actual / Fcst / Prev</th>
                          <th className="text-right px-3 py-2">Gold Moved</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-color)]">
                        {(newsCenter.past_news || [])
                          .filter(
                            (ev: any) =>
                              (currencyFilter === 'ALL' || (ev.currency || ev.country) === currencyFilter) &&
                              (impactFilter === 'ALL' || ev.impact_level === impactFilter)
                          )
                          .map((ev: any) => (
                            <tr key={ev.id} className="hover:bg-[var(--bg-elevated)]">
                              <td className="px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                                {formatUtcDate(ev.event_time, timezone)}
                              </td>
                              <td className="px-3 py-2 font-medium">
                                <span className="mr-1.5 px-1 py-0.5 text-[9px] font-mono border border-[var(--border-color)] rounded-sm">
                                  {ev.currency || ev.country}
                                </span>
                                <span
                                  className={cn(
                                    'mr-1.5 px-1 py-0.5 text-[9px] font-mono border rounded-sm',
                                    ev.impact_level === 'HIGH'
                                      ? 'border-[var(--color-warn)]/60 text-[var(--color-warn)]'
                                      : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                                  )}
                                >
                                  {ev.impact_level}
                                </span>
                                {ev.title}
                              </td>
                              <td className="px-3 py-2 text-right font-mono text-[var(--text-secondary)]">
                                {[ev.actual_value, ev.forecast_value, ev.previous_value].some(Boolean)
                                  ? `${ev.actual_value ?? '—'} / ${ev.forecast_value ?? '—'} / ${ev.previous_value ?? '—'}`
                                  : 'Speech / Policy'}
                              </td>
                              <td className="px-3 py-2 text-right font-mono font-bold">
                                {ev.gold_move_usd != null ? (
                                  <span
                                    className={
                                      ev.gold_move_usd >= 0
                                        ? 'text-[var(--color-bull)]'
                                        : 'text-[var(--color-bear)]'
                                    }
                                  >
                                    {ev.gold_move_usd >= 0 ? '▲ +' : '▼ '}${ev.gold_move_usd.toFixed(2)}
                                  </span>
                                ) : (
                                  '—'
                                )}
                              </td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  )}

                  {newsTab === 'upcoming' && (
                    <table className="w-full text-xs">
                      <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)] sticky top-0 bg-[var(--bg-card)]">
                        <tr>
                          <th className="text-left px-3 py-2">Time</th>
                          <th className="text-left px-3 py-2">Currency / Event</th>
                          <th className="text-right px-3 py-2">Expected</th>
                          <th className="text-right px-3 py-2">Previous</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-color)]">
                        {(newsCenter.upcoming_news || [])
                          .filter(
                            (ev: any) =>
                              (currencyFilter === 'ALL' || (ev.currency || ev.country) === currencyFilter) &&
                              (impactFilter === 'ALL' || ev.impact_level === impactFilter)
                          )
                          .map((ev: any) => (
                            <tr
                              key={ev.id}
                              onClick={() => {
                                setSelectedEventId(ev.id);
                                window.scrollTo({ top: 0, behavior: 'smooth' });
                              }}
                              title="Click to inspect pre-news AI prediction & trader positioning for this event"
                              className={cn(
                                'hover:bg-[var(--bg-elevated)] cursor-pointer',
                                nextEvent?.id === ev.id && 'bg-[var(--bg-elevated)]'
                              )}
                            >
                              <td className="px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                                {formatUtcDate(ev.event_time, timezone)}
                              </td>
                              <td className="px-3 py-2 font-medium">
                                <span className="mr-1.5 px-1 py-0.5 text-[9px] font-mono border border-[var(--border-color)] rounded-sm">
                                  {ev.currency || ev.country}
                                </span>
                                <span
                                  className={cn(
                                    'mr-1.5 px-1 py-0.5 text-[9px] font-mono border rounded-sm',
                                    ev.impact_level === 'HIGH'
                                      ? 'border-[var(--color-warn)]/60 text-[var(--color-warn)]'
                                      : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                                  )}
                                >
                                  {ev.impact_level}
                                </span>
                                {ev.title}
                              </td>
                              <td className="px-3 py-2 text-right font-mono">{ev.forecast_value || 'Pending'}</td>
                              <td className="px-3 py-2 text-right font-mono text-[var(--text-secondary)]">
                                {ev.previous_value || '—'}
                              </td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  )}

                  {newsTab === 'headlines' && (
                    <div className="divide-y divide-[var(--border-color)]">
                      {(newsCenter.current_news || []).map((item: any) => (
                        <div key={item.id} className="p-3 flex items-start justify-between gap-3 hover:bg-[var(--bg-elevated)]">
                          <div className="space-y-1 min-w-0">
                            <div className="text-[10px] font-mono text-[var(--text-secondary)]">
                              {item.source} • {item.importance} • {formatUtcDate(item.published_at, timezone)}
                            </div>
                            <a
                              href={item.source_url}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs font-semibold hover:underline flex items-center gap-1"
                            >
                              <span className="line-clamp-2">{item.headline}</span>
                              <ExternalLink className="w-3 h-3 shrink-0 text-[var(--text-secondary)]" />
                            </a>
                          </div>
                          <SignalBadge signal={item.signal} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </Panel>
          </>
        )}
      </main>

      {/* Data Sources Modal */}
      {sourcesModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-2xl border border-[var(--border-color)] bg-[var(--bg-card)] rounded-sm shadow-2xl">
            <div className="px-4 py-3 border-b border-[var(--border-color)] flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider">
                Live Data Sources ({buzz.sources_healthy ?? 0}/{buzz.sources_total ?? 0} Healthy)
              </span>
              <button
                onClick={() => setSourcesModalOpen(false)}
                className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="max-h-[70vh] overflow-y-auto divide-y divide-[var(--border-color)] text-xs">
              {(buzz.sources || []).map((s: any) => (
                <div key={s.name} className="p-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="font-medium truncate">{s.name}</div>
                    <div className="text-[10px] font-mono text-[var(--text-secondary)] uppercase">
                      {s.category} • {s.freshness}
                    </div>
                    {s.last_error && (
                      <div className="text-[11px] text-[var(--color-bear)] mt-0.5 truncate">
                        {s.last_error}
                      </div>
                    )}
                  </div>
                  <span
                    className={cn(
                      'px-2 py-0.5 text-[10px] font-mono border rounded-sm shrink-0',
                      s.status === 'HEALTHY'
                        ? 'border-[var(--color-bull)]/50 text-[var(--color-bull)]'
                        : s.status === 'UNAVAILABLE'
                        ? 'border-[var(--color-bear)]/50 text-[var(--color-bear)]'
                        : 'border-[var(--color-warn)]/50 text-[var(--color-warn)]'
                    )}
                  >
                    {s.status}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default App;
