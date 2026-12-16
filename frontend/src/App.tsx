import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Clock,
  Cpu,
  Database,
  ExternalLink,
  Flame,
  Minus,
  Moon,
  RefreshCw,
  Search,
  Sparkles,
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

const CURRENCY_TABS = ['ALL', 'USD', 'GBP', 'EUR', 'JPY', 'CAD', 'AUD', 'NZD', 'CNY', 'CHF'];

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
        'inline-flex items-center gap-1.5 font-mono font-bold uppercase tracking-wider border rounded-md transition-colors',
        size === 'lg' && 'px-4 py-2 text-base',
        size === 'md' && 'px-2.5 py-1 text-xs',
        size === 'sm' && 'px-2 py-0.5 text-[11px]',
        isBuy && 'text-[var(--color-bull)] border-[var(--color-bull)]/40 bg-[var(--color-bull)]/15',
        isSell && 'text-[var(--color-bear)] border-[var(--color-bear)]/40 bg-[var(--color-bear)]/15',
        !isBuy &&
          !isSell &&
          'text-[var(--text-secondary)] border-[var(--border-color)] bg-[var(--bg-elevated)]'
      )}
    >
      {isBuy ? (
        <ArrowUpRight className={size === 'lg' ? 'w-5 h-5' : 'w-3.5 h-3.5'} />
      ) : isSell ? (
        <ArrowDownRight className={size === 'lg' ? 'w-5 h-5' : 'w-3.5 h-3.5'} />
      ) : (
        <Minus className={size === 'lg' ? 'w-5 h-5' : 'w-3.5 h-3.5'} />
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
  const [queueCcy, setQueueCcy] = useState<string>('ALL');
  const [newsTab, setNewsTab] = useState<'upcoming' | 'past' | 'headlines'>('upcoming');
  const [currencyFilter, setCurrencyFilter] = useState<string>('ALL');
  const [impactFilter, setImpactFilter] = useState<string>('HIGH');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [includeBigBanks, setIncludeBigBanks] = useState<boolean>(
    () => localStorage.getItem('gold_ai_include_big_banks') !== 'false'
  );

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
    localStorage.setItem('gold_ai_include_big_banks', String(includeBigBanks));
  }, [includeBigBanks]);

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
  const upcomingHighEvents: any[] = data?.upcoming_high_events || [];
  const eventPred = nextEvent?.pre_news_prediction;
  const eventPart = nextEvent?.participants;
  const eventHist = nextEvent?.historical_reaction;
  const spikeGuide = nextEvent?.spike_trade_guide;
  const buzz = data?.internet_and_platform || {};

  const adjustedPoll = useMemo(() => {
    if (!eventPart || !eventPred) return null;
    if (includeBigBanks) {
      return {
        buyPct: eventPart.buy_pct,
        waitPct: eventPart.wait_pct,
        sellPct: eventPart.sell_pct,
        verdict: eventPred.verdict,
        buyVotes: eventPart.buy_votes,
        sellVotes: eventPart.sell_votes,
        waitVotes: eventPart.wait_votes,
      };
    }
    const active = (eventPart.pillars || []).filter((p: any) => p.id !== 'big_players');
    const totalP = Math.max(1, active.length);
    const buyV = active.filter((p: any) => p.action === 'BUY').length;
    const sellV = active.filter((p: any) => p.action === 'SELL').length;
    const waitV = active.filter((p: any) => p.action === 'WAIT').length;

    const mlBull = eventPred.ml_bull_prob ?? 0.5;
    const mlBear = eventPred.ml_bear_prob ?? 0.5;
    const mlAct = eventPred.ml_1h_action || 'WAIT';
    const expBias = eventPred.expectation_gold_bias || 'WAIT';

    const rawBuy = (buyV / totalP) * 0.55 + 0.5 * 0.15 + mlBull * 0.3;
    const rawSell = (sellV / totalP) * 0.55 + 0.5 * 0.15 + mlBear * 0.3;
    const rawWait = Math.max(0.1, 1 - rawBuy - rawSell);
    const norm = rawBuy + rawSell + rawWait;
    const buyPct = Number(((rawBuy / norm) * 100).toFixed(1));
    const sellPct = Number(((rawSell / norm) * 100).toFixed(1));
    const waitPct = Number(Math.max(0, 100 - buyPct - sellPct).toFixed(1));

    let verdict = 'WAIT';
    if ((expBias === 'BUY' && ((buyV >= sellV && mlAct === 'BUY') || (buyV > sellV && buyPct >= sellPct))) || (buyV >= 2 && sellV === 0)) {
      verdict = 'BUY';
    } else if ((expBias === 'SELL' && ((sellV >= buyV && mlAct === 'SELL') || (sellV > buyV && sellPct >= buyPct))) || (sellV >= 2 && buyV === 0)) {
      verdict = 'SELL';
    } else if (buyV >= 2 && sellV === 0 && buyPct > sellPct + 5) {
      verdict = 'BUY';
    } else if (sellV >= 2 && buyV === 0 && sellPct > buyPct + 5) {
      verdict = 'SELL';
    }

    return {
      buyPct,
      waitPct,
      sellPct,
      verdict,
      buyVotes: buyV,
      sellVotes: sellV,
      waitVotes: waitV,
    };
  }, [eventPart, eventPred, includeBigBanks]);

  const filteredQueue = useMemo(() => {
    if (queueCcy === 'ALL') return upcomingHighEvents;
    return upcomingHighEvents.filter(
      (ev: any) => (ev.currency || ev.country || '').toUpperCase() === queueCcy
    );
  }, [upcomingHighEvents, queueCcy]);

  const filteredTableRows = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = newsTab === 'past' ? newsCenter.past_news || [] : newsCenter.upcoming_news || [];
    return list.filter((ev: any) => {
      const ccy = (ev.currency || ev.country || '').toUpperCase();
      if (currencyFilter !== 'ALL' && ccy !== currencyFilter) return false;
      if (impactFilter !== 'ALL' && ev.impact_level !== impactFilter) return false;
      if (q && !(ev.title || '').toLowerCase().includes(q) && !ccy.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [newsTab, newsCenter, currencyFilter, impactFilter, searchQuery]);

  const filteredHeadlines = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = newsCenter.current_news || [];
    if (!q) return list;
    return list.filter(
      (a: any) =>
        (a.headline || '').toLowerCase().includes(q) ||
        (a.source || '').toLowerCase().includes(q)
    );
  }, [newsCenter.current_news, searchQuery]);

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
      {/* MODERN SLATE & SOVEREIGN GOLD HEADER */}
      <header className="sticky top-0 z-30 border-b border-[var(--border-color)] bg-[var(--bg-sidebar)]/95 backdrop-blur-md">
        <div className="max-w-[1440px] mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg flex items-center justify-center bg-[var(--accent-soft)] border border-[var(--accent)]/40 text-[var(--accent)]">
              <Cpu className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-extrabold tracking-wide uppercase">GOLD AI</span>
                <span className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] font-mono font-bold uppercase border border-[var(--color-bull)]/40 text-[var(--color-bull)] bg-[var(--color-bull)]/10 rounded-full">
                  <span className="w-1.5 h-1.5 rounded-full bg-[var(--color-bull)] animate-pulse" />
                  LIVE
                </span>
              </div>
              <div className="text-[11px] text-[var(--text-secondary)] hidden sm:flex items-center gap-2">
                <span className="font-mono flex items-center gap-1">
                  <Clock className="w-3 h-3" /> {clockStr}
                </span>
                <span>•</span>
                <span>
                  Sessions: {openSessionNames.length > 0 ? openSessionNames.join(' & ') : 'Weekend/Break'}
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Live Gold Price Card */}
            <div className="px-3 py-1.5 border border-[var(--accent)]/35 bg-[var(--accent-soft)] rounded-lg text-xs font-mono tabular-nums flex items-center gap-2">
              <span className="font-bold text-[var(--accent)]">XAU/USD</span>
              <span className="font-bold text-sm">
                {xau?.price != null ? formatNum(xau.price, 2, '$') : '—'}
              </span>
              {xau?.change_pct != null && (
                <span
                  className={cn(
                    'px-1.5 py-0.5 rounded text-[11px] font-semibold',
                    xau.change_pct >= 0
                      ? 'text-[var(--color-bull)] bg-[var(--color-bull)]/15'
                      : 'text-[var(--color-bear)] bg-[var(--color-bear)]/15'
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
              className="bg-[var(--bg-card)] border border-[var(--border-color)] text-xs px-2.5 py-1.5 rounded-lg"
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
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold bg-[var(--accent)] text-[#0B111D] rounded-lg hover:opacity-90 disabled:opacity-50 transition-opacity"
            >
              <RefreshCw className={cn('w-3.5 h-3.5', syncing && 'animate-spin')} />
              {syncing ? 'Updating...' : 'Refresh'}
            </button>

            <button
              onClick={() => setSourcesModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-mono border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-[var(--accent)] rounded-lg"
              title="View live data feeds"
            >
              <Database className="w-3.5 h-3.5 text-[var(--accent)]" />
              <span className="hidden sm:inline">
                {buzz.sources_healthy ?? 0}/{buzz.sources_total ?? 0}
              </span>
            </button>

            <button
              onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              aria-label="Toggle color theme"
              className="p-2 border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-[var(--accent)] rounded-lg"
            >
              {theme === 'dark' ? <Sun className="w-4 h-4 text-[var(--accent)]" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-[1440px] mx-auto px-4 py-5 space-y-5">
        {error && (
          <div className="border border-[var(--color-warn)]/50 bg-[var(--color-warn)]/10 px-4 py-3 rounded-lg text-xs flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-[var(--color-warn)] shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {!data && loading ? (
          <div className="py-24 text-center text-sm text-[var(--text-secondary)]">
            Loading live Gold market, high-impact calendar &amp; AI predictions...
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
            {/* MAIN 2-COLUMN COMMAND CENTER */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
              {/* LEFT COLUMN: ALL UPCOMING HIGH-IMPACT NEWS QUEUE */}
              <Panel
                className="lg:col-span-4"
                title={`All High-Impact News (${filteredQueue.length})`}
                subtitle="Click any event to see its Gold prediction & live positioning"
                noPadding
              >
                {/* Currency Quick-Filter Chips */}
                <div className="px-3 py-2.5 border-b border-[var(--border-color)] flex flex-wrap gap-1 bg-[var(--bg-primary)]/40">
                  {CURRENCY_TABS.map((ccy) => {
                    const count =
                      ccy === 'ALL'
                        ? upcomingHighEvents.length
                        : upcomingHighEvents.filter(
                            (e: any) => (e.currency || e.country || '').toUpperCase() === ccy
                          ).length;
                    if (ccy !== 'ALL' && count === 0) return null;
                    return (
                      <button
                        key={ccy}
                        type="button"
                        onClick={() => setQueueCcy(ccy)}
                        className={cn(
                          'px-2 py-0.5 text-[10px] font-mono rounded-md border transition-colors',
                          queueCcy === ccy
                            ? 'bg-[var(--accent)] text-[#0B111D] border-[var(--accent)] font-bold'
                            : 'bg-[var(--bg-card)] border-[var(--border-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                        )}
                      >
                        {ccy} ({count})
                      </button>
                    );
                  })}
                </div>

                {/* Scrollable High-Impact Event Queue */}
                <div className="max-h-[590px] overflow-y-auto divide-y divide-[var(--border-color)]">
                  {filteredQueue.length === 0 ? (
                    <div className="p-6 text-center text-xs text-[var(--text-secondary)]">
                      No upcoming high-impact events for {queueCcy}.
                    </div>
                  ) : (
                    filteredQueue.map((evItem: any) => {
                      const isActive = nextEvent?.id === evItem.id;
                      const ccy = (evItem.currency || evItem.country || 'USD').toUpperCase();
                      return (
                        <button
                          key={evItem.id}
                          type="button"
                          onClick={() => setSelectedEventId(evItem.id)}
                          className={cn(
                            'w-full text-left px-3.5 py-3 transition-colors flex flex-col gap-1.5 border-l-4',
                            isActive
                              ? 'bg-[var(--accent-soft)] border-l-[var(--accent)]'
                              : 'border-l-transparent hover:bg-[var(--bg-elevated)]/70'
                          )}
                        >
                          <div className="flex items-center justify-between gap-2 text-[11px] font-mono">
                            <div className="flex items-center gap-1.5">
                              <span className="px-1.5 py-0.5 rounded bg-[var(--bg-elevated)] border border-[var(--border-color)] font-bold text-[var(--text-primary)]">
                                {ccy}
                              </span>
                              <span className="inline-flex items-center gap-1 text-[var(--color-bear)] font-semibold text-[10px]">
                                <Flame className="w-3 h-3" /> HIGH
                              </span>
                            </div>
                            <span className="text-[var(--text-secondary)]">
                              {formatUtcDate(evItem.event_time, timezone)}
                            </span>
                          </div>
                          <div className="text-xs font-bold text-[var(--text-primary)] leading-snug">
                            {evItem.title}
                          </div>
                          <div className="flex items-center gap-3 text-[11px] font-mono text-[var(--text-secondary)]">
                            <span>
                              Fcst:{' '}
                              <strong className="text-[var(--text-primary)]">
                                {evItem.forecast_value || 'Pending'}
                              </strong>
                            </span>
                            <span>
                              Prev:{' '}
                              <strong className="text-[var(--text-primary)]">
                                {evItem.previous_value || '—'}
                              </strong>
                            </span>
                          </div>
                        </button>
                      );
                    })
                  )}
                </div>
              </Panel>

              {/* RIGHT COLUMN: ACTIVE EVENT SPOTLIGHT & AI PREDICTION HUB */}
              <div className="lg:col-span-8 space-y-4">
                {nextEvent ? (
                  <>
                    {/* Event Spotlight + Countdown Card */}
                    <section className="border border-[var(--border-color)] bg-[var(--bg-card)] rounded-lg shadow-sm p-4 sm:p-5 space-y-4">
                      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                        <div className="space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-[var(--accent-soft)] border border-[var(--accent)]/40 text-[var(--accent)] font-bold">
                              <Sparkles className="w-3 h-3" /> UPCOMING HIGH-IMPACT NEWS
                            </span>
                            <span className="px-2 py-0.5 rounded-md border border-[var(--border-color)] bg-[var(--bg-elevated)] font-bold">
                              {nextEvent.currency || nextEvent.country}
                            </span>
                            <span className="text-[var(--text-secondary)]">
                              {formatUtcDate(nextEvent.event_time, timezone)}
                            </span>
                          </div>

                          <div className="flex flex-wrap items-center gap-2.5 pt-0.5">
                            <h1 className="text-lg sm:text-xl font-extrabold tracking-tight">
                              [{nextEvent.country}] {nextEvent.title}
                            </h1>
                            {adjustedPoll?.verdict && <SignalBadge signal={adjustedPoll.verdict} size="md" />}
                          </div>

                          <div className="flex flex-wrap items-center gap-3 text-xs pt-0.5">
                            <span className="px-2.5 py-1 rounded-md border border-[var(--border-color)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]">
                              Expected:{' '}
                              <strong className="text-[var(--text-primary)] font-mono">
                                {nextEvent.forecast_value || 'Awaiting Consensus'}
                              </strong>
                            </span>
                            <span className="px-2.5 py-1 rounded-md border border-[var(--border-color)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]">
                              Previous:{' '}
                              <strong className="text-[var(--text-primary)] font-mono">
                                {nextEvent.previous_value || '—'}
                              </strong>
                            </span>
                          </div>
                        </div>

                        {/* Gold Countdown Clock */}
                        <div className="flex items-center gap-2 font-mono shrink-0">
                          {[
                            ['DAYS', eventCd.days],
                            ['HRS', eventCd.hrs],
                            ['MIN', eventCd.mins],
                            ['SEC', eventCd.secs],
                          ].map(([lbl, val]) => (
                            <div
                              key={lbl}
                              className="w-14 border border-[var(--accent)]/35 bg-[var(--bg-elevated)] py-2 text-center rounded-lg"
                            >
                              <div className="text-lg font-extrabold tabular-nums text-[var(--accent)]">
                                {val}
                              </div>
                              <div className="text-[9px] font-semibold text-[var(--text-secondary)]">{lbl}</div>
                            </div>
                          ))}
                        </div>
                      </div>
                    </section>

                    {/* 2-Card Intelligence Breakdown */}
                    {eventPred && eventPart && adjustedPoll && (
                      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                        {/* Card 1: AI Prediction For This News */}
                        <Panel
                          title="AI Prediction For This News (Gold XAU/USD)"
                          subtitle={
                            includeBigBanks
                              ? 'Includes Big Banks & Funds in score'
                              : 'Big Banks excluded from score (checked off)'
                          }
                          rightSlot={<SignalBadge signal={adjustedPoll.verdict} size="md" />}
                        >
                          <div className="space-y-3 text-xs">
                            <p className="text-[var(--text-secondary)] leading-relaxed">
                              {eventPred.expectation_summary}
                            </p>

                            <div className="space-y-2">
                              <div className="border border-[var(--color-bull)]/35 bg-[var(--color-bull)]/10 p-3 rounded-lg">
                                <div className="font-bold text-[var(--color-bull)] mb-1 flex items-center gap-1">
                                  <ArrowUpRight className="w-4 h-4" /> IF GOLD GOES UP (BUY)
                                </div>
                                <div className="text-[var(--text-primary)]/90 leading-snug">
                                  {eventPred.buy_rule}
                                </div>
                              </div>

                              <div className="border border-[var(--color-bear)]/35 bg-[var(--color-bear)]/10 p-3 rounded-lg">
                                <div className="font-bold text-[var(--color-bear)] mb-1 flex items-center gap-1">
                                  <ArrowDownRight className="w-4 h-4" /> IF GOLD GOES DOWN (SELL)
                                </div>
                                <div className="text-[var(--text-primary)]/90 leading-snug">
                                  {eventPred.sell_rule}
                                </div>
                              </div>
                            </div>

                            <div className="border-t border-[var(--border-color)] pt-2.5 flex flex-col gap-1 text-[11px] text-[var(--text-secondary)]">
                              <span>
                                <strong className="text-[var(--color-warn)]">Safety Tip:</strong> Wait 5–15 mins after news drops before entering so whipsaw spikes settle.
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
                        </Panel>

                        {/* Card 2: Dynamic Positioning & Big Banks Toggle */}
                        <Panel
                          title="Who Is Doing What? (Live Flow & Crowd)"
                          subtitle="Uncheck Big Banks to calculate score without institutional flow"
                          rightSlot={
                            <div className="flex items-center gap-2.5 font-mono font-bold text-xs">
                              <span className="text-[var(--color-bull)]">BUY {adjustedPoll.buyPct}%</span>
                              <span className="text-[var(--text-secondary)]">WAIT {adjustedPoll.waitPct}%</span>
                              <span className="text-[var(--color-bear)]">SELL {adjustedPoll.sellPct}%</span>
                            </div>
                          }
                        >
                          <div className="space-y-3 text-xs">
                            <div className="h-3 w-full bg-[var(--bg-elevated)] border border-[var(--border-color)] rounded-full overflow-hidden flex">
                              <div
                                className="h-full bg-[var(--color-bull)] transition-all"
                                style={{ width: `${adjustedPoll.buyPct}%` }}
                              />
                              <div className="flex-1" />
                              <div
                                className="h-full bg-[var(--color-bear)] transition-all"
                                style={{ width: `${adjustedPoll.sellPct}%` }}
                              />
                            </div>

                            <div className="space-y-2">
                              {(eventPart.pillars || []).map((p: any) => {
                                const isBigBanks = p.id === 'big_players';
                                const isExcluded = isBigBanks && !includeBigBanks;
                                return (
                                  <div
                                    key={p.id}
                                    className={cn(
                                      'border border-[var(--border-color)] bg-[var(--bg-elevated)]/60 p-2.5 rounded-lg space-y-1 text-[11px] transition-opacity',
                                      isExcluded && 'opacity-55'
                                    )}
                                  >
                                    <div className="flex items-center justify-between gap-2">
                                      <div className="flex items-center gap-2 flex-wrap">
                                        <span className="font-bold text-[var(--text-primary)]">{p.label}</span>
                                        {isBigBanks && (
                                          <label className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded border border-[var(--border-color)] bg-[var(--bg-card)] cursor-pointer select-none text-[10px] font-mono">
                                            <input
                                              type="checkbox"
                                              checked={includeBigBanks}
                                              onChange={(e) => setIncludeBigBanks(e.target.checked)}
                                              aria-label="Count Big Banks in score"
                                              className="accent-[var(--accent)] w-3.5 h-3.5 cursor-pointer"
                                            />
                                            <span className={includeBigBanks ? 'text-[var(--accent)] font-bold' : 'text-[var(--text-secondary)]'}>
                                              {includeBigBanks ? 'Counted in Score' : 'Excluded'}
                                            </span>
                                          </label>
                                        )}
                                      </div>
                                      <SignalBadge signal={p.action} size="sm" />
                                    </div>
                                    <div className="text-[var(--text-secondary)] leading-snug">{p.note}</div>
                                  </div>
                                );
                              })}
                            </div>

                            {eventPart.squeeze_warning && (
                              <div className="border border-[var(--color-warn)]/50 bg-[var(--color-warn)]/10 px-3 py-2 rounded-lg text-[11px] flex items-start gap-2">
                                <AlertTriangle className="w-4 h-4 text-[var(--color-warn)] shrink-0 mt-0.5" />
                                <span>{eventPart.squeeze_warning}</span>
                              </div>
                            )}
                          </div>
                        </Panel>
                      </div>
                    )}

                    {/* NEWS SPIKE PROFIT EXECUTION PLAN */}
                    {spikeGuide && (
                      <Panel
                        title="News Spike Profit Plan (How to Catch the Sudden Move)"
                        subtitle="Step-by-step confirmation plan for trading high-volatility spikes without getting stopped out"
                        rightSlot={
                          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                            {spikeGuide.expected_spike_usd != null && (
                              <span className="px-2 py-0.5 rounded bg-[var(--accent-soft)] border border-[var(--accent)]/40 text-[var(--accent)] font-bold">
                                Expected Spike: ±${spikeGuide.expected_spike_usd}
                              </span>
                            )}
                            <span className="px-2 py-0.5 rounded bg-[var(--color-bear)]/15 border border-[var(--color-bear)]/35 text-[var(--color-bear)] font-bold">
                              SL: -${spikeGuide.stop_buffer_usd}
                            </span>
                            <span className="px-2 py-0.5 rounded bg-[var(--color-bull)]/15 border border-[var(--color-bull)]/35 text-[var(--color-bull)] font-bold">
                              Target (1:2): +${spikeGuide.target_usd}
                            </span>
                          </div>
                        }
                      >
                        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                          <div className="border border-[var(--border-color)] bg-[var(--bg-elevated)]/60 p-3 rounded-lg space-y-1">
                            <div className="text-[11px] font-mono font-bold text-[var(--accent)]">
                              STEP 1 • BEFORE NEWS
                            </div>
                            <p className="text-[var(--text-secondary)] leading-snug">{spikeGuide.step_1}</p>
                            {(spikeGuide.pdh || spikeGuide.pdl) && (
                              <div className="text-[10px] font-mono text-[var(--text-primary)] pt-1">
                                Key Levels: PDH ${spikeGuide.pdh ?? '—'} • PDL ${spikeGuide.pdl ?? '—'}
                              </div>
                            )}
                          </div>
                          <div className="border border-[var(--border-color)] bg-[var(--bg-elevated)]/60 p-3 rounded-lg space-y-1">
                            <div className="text-[11px] font-mono font-bold text-[var(--color-bull)]">
                              STEP 2 • CATCH THE SPIKE
                            </div>
                            <p className="text-[var(--text-secondary)] leading-snug">{spikeGuide.step_2}</p>
                          </div>
                          <div className="border border-[var(--border-color)] bg-[var(--bg-elevated)]/60 p-3 rounded-lg space-y-1">
                            <div className="text-[11px] font-mono font-bold text-[var(--color-warn)]">
                              STEP 3 • LOCK PROFIT
                            </div>
                            <p className="text-[var(--text-secondary)] leading-snug">{spikeGuide.step_3}</p>
                          </div>
                        </div>
                      </Panel>
                    )}

                    {/* Related Live Headlines Bar */}
                    {nextEvent.matched_news && nextEvent.matched_news.length > 0 && (
                      <div className="border border-[var(--border-color)] bg-[var(--bg-card)] rounded-lg p-3 flex flex-wrap items-center gap-2 text-xs">
                        <span className="font-mono text-[11px] font-bold uppercase text-[var(--accent)] shrink-0">
                          Related Headlines:
                        </span>
                        {nextEvent.matched_news.slice(0, 3).map((mn: any) => (
                          <a
                            key={mn.id}
                            href={mn.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 border border-[var(--border-color)] bg-[var(--bg-elevated)] rounded-md hover:border-[var(--accent)] truncate max-w-full sm:max-w-[440px] text-[11px]"
                          >
                            <span className="truncate">{mn.headline}</span>
                            <span className="text-[var(--text-secondary)] font-mono shrink-0">({mn.source})</span>
                            <ExternalLink className="w-3 h-3 shrink-0 text-[var(--text-secondary)]" />
                          </a>
                        ))}
                      </div>
                    )}
                  </>
                ) : (
                  <Panel title="Upcoming High-Impact News">
                    <div className="py-10 text-center text-xs text-[var(--text-secondary)]">
                      No upcoming high-impact events remaining this week. Check Past Releases or All Impacts below.
                    </div>
                  </Panel>
                )}
              </div>
            </div>

            {/* FULL-WIDTH GLOBAL NEWS & ECONOMIC CALENDAR */}
            <Panel
              title="Global News & Economic Calendar (All Currencies)"
              subtitle="Click any upcoming row to analyze its prediction & market flow above"
              rightSlot={
                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--text-secondary)]" />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search event or currency..."
                      className="bg-[var(--bg-card)] border border-[var(--border-color)] text-xs pl-8 pr-2.5 py-1 rounded-md w-44 sm:w-52"
                    />
                  </div>

                  {newsTab !== 'headlines' && (
                    <>
                      <select
                        value={currencyFilter}
                        onChange={(e) => setCurrencyFilter(e.target.value)}
                        aria-label="Filter by currency"
                        className="bg-[var(--bg-card)] border border-[var(--border-color)] text-xs font-mono px-2 py-1 rounded-md"
                      >
                        {CURRENCY_TABS.map((c) => (
                          <option key={c} value={c}>
                            {c === 'ALL' ? 'All Currencies' : c}
                          </option>
                        ))}
                      </select>

                      <select
                        value={impactFilter}
                        onChange={(e) => setImpactFilter(e.target.value)}
                        aria-label="Filter by impact"
                        className="bg-[var(--bg-card)] border border-[var(--border-color)] text-xs font-mono px-2 py-1 rounded-md"
                      >
                        <option value="HIGH">HIGH Only</option>
                        <option value="ALL">All Impacts</option>
                        <option value="MEDIUM">MEDIUM</option>
                        <option value="LOW">LOW</option>
                      </select>
                    </>
                  )}

                  <div className="inline-flex border border-[var(--border-color)] rounded-md overflow-hidden">
                    <button
                      onClick={() => setNewsTab('upcoming')}
                      className={cn(
                        'px-2.5 py-1 text-xs font-mono',
                        newsTab === 'upcoming'
                          ? 'bg-[var(--accent)] text-[#0B111D] font-bold'
                          : 'bg-[var(--bg-card)] text-[var(--text-secondary)]'
                      )}
                    >
                      Upcoming ({(newsCenter.upcoming_news || []).length})
                    </button>
                    <button
                      onClick={() => setNewsTab('past')}
                      className={cn(
                        'px-2.5 py-1 text-xs font-mono border-l border-[var(--border-color)]',
                        newsTab === 'past'
                          ? 'bg-[var(--accent)] text-[#0B111D] font-bold'
                          : 'bg-[var(--bg-card)] text-[var(--text-secondary)]'
                      )}
                    >
                      Past ({(newsCenter.past_news || []).length})
                    </button>
                    <button
                      onClick={() => setNewsTab('headlines')}
                      className={cn(
                        'px-2.5 py-1 text-xs font-mono border-l border-[var(--border-color)]',
                        newsTab === 'headlines'
                          ? 'bg-[var(--accent)] text-[#0B111D] font-bold'
                          : 'bg-[var(--bg-card)] text-[var(--text-secondary)]'
                      )}
                    >
                      Headlines ({(newsCenter.current_news || []).length})
                    </button>
                  </div>
                </div>
              }
              noPadding
            >
              <div className="max-h-[440px] overflow-y-auto">
                {newsTab === 'upcoming' && (
                  <table className="w-full text-xs">
                    <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)] sticky top-0 bg-[var(--bg-elevated)]">
                      <tr>
                        <th className="text-left px-4 py-2.5">Time</th>
                        <th className="text-left px-4 py-2.5">Currency / Event</th>
                        <th className="text-right px-4 py-2.5">Expected</th>
                        <th className="text-right px-4 py-2.5">Previous</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-color)]">
                      {filteredTableRows.length === 0 ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-8 text-center text-[var(--text-secondary)]">
                            No upcoming events match the selected filters.
                          </td>
                        </tr>
                      ) : (
                        filteredTableRows.map((ev: any) => (
                          <tr
                            key={ev.id}
                            onClick={() => {
                              setSelectedEventId(ev.id);
                              window.scrollTo({ top: 0, behavior: 'smooth' });
                            }}
                            title="Click to inspect pre-news AI prediction & positioning"
                            className={cn(
                              'cursor-pointer transition-colors hover:bg-[var(--bg-elevated)]',
                              nextEvent?.id === ev.id && 'bg-[var(--accent-soft)]'
                            )}
                          >
                            <td className="px-4 py-2.5 font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                              {formatUtcDate(ev.event_time, timezone)}
                            </td>
                            <td className="px-4 py-2.5 font-medium">
                              <span className="mr-1.5 px-1.5 py-0.5 text-[10px] font-mono border border-[var(--border-color)] bg-[var(--bg-elevated)] rounded">
                                {ev.currency || ev.country}
                              </span>
                              <span
                                className={cn(
                                  'mr-2 px-1.5 py-0.5 text-[10px] font-mono border rounded',
                                  ev.impact_level === 'HIGH'
                                    ? 'border-[var(--color-bear)]/50 text-[var(--color-bear)] bg-[var(--color-bear)]/10 font-bold'
                                    : ev.impact_level === 'MEDIUM'
                                    ? 'border-[var(--color-warn)]/50 text-[var(--color-warn)]'
                                    : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                                )}
                              >
                                {ev.impact_level}
                              </span>
                              {ev.title}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono font-semibold">
                              {ev.forecast_value || 'Pending'}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono text-[var(--text-secondary)]">
                              {ev.previous_value || '—'}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                )}

                {newsTab === 'past' && (
                  <table className="w-full text-xs">
                    <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)] sticky top-0 bg-[var(--bg-elevated)]">
                      <tr>
                        <th className="text-left px-4 py-2.5">Date &amp; Time</th>
                        <th className="text-left px-4 py-2.5">Currency / Event</th>
                        <th className="text-right px-4 py-2.5">Actual / Fcst / Prev</th>
                        <th className="text-right px-4 py-2.5">Gold Moved</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-color)]">
                      {filteredTableRows.length === 0 ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-8 text-center text-[var(--text-secondary)]">
                            No past events match the selected filters.
                          </td>
                        </tr>
                      ) : (
                        filteredTableRows.map((ev: any) => (
                          <tr key={ev.id} className="hover:bg-[var(--bg-elevated)]">
                            <td className="px-4 py-2.5 font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                              {formatUtcDate(ev.event_time, timezone)}
                            </td>
                            <td className="px-4 py-2.5 font-medium">
                              <span className="mr-1.5 px-1.5 py-0.5 text-[10px] font-mono border border-[var(--border-color)] bg-[var(--bg-elevated)] rounded">
                                {ev.currency || ev.country}
                              </span>
                              <span
                                className={cn(
                                  'mr-2 px-1.5 py-0.5 text-[10px] font-mono border rounded',
                                  ev.impact_level === 'HIGH'
                                    ? 'border-[var(--color-bear)]/50 text-[var(--color-bear)] bg-[var(--color-bear)]/10 font-bold'
                                    : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                                )}
                              >
                                {ev.impact_level}
                              </span>
                              {ev.title}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono text-[var(--text-secondary)]">
                              {[ev.actual_value, ev.forecast_value, ev.previous_value].some(Boolean)
                                ? `${ev.actual_value ?? '—'} / ${ev.forecast_value ?? '—'} / ${ev.previous_value ?? '—'}`
                                : 'Speech / Policy'}
                            </td>
                            <td className="px-4 py-2.5 text-right font-mono font-bold">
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
                        ))
                      )}
                    </tbody>
                  </table>
                )}

                {newsTab === 'headlines' && (
                  <div className="divide-y divide-[var(--border-color)]">
                    {filteredHeadlines.map((item: any) => (
                      <div
                        key={item.id}
                        className="px-4 py-3 flex items-start justify-between gap-3 hover:bg-[var(--bg-elevated)]"
                      >
                        <div className="space-y-1 min-w-0">
                          <div className="text-[10px] font-mono text-[var(--text-secondary)]">
                            {item.source} • {item.importance} • {formatUtcDate(item.published_at, timezone)}
                          </div>
                          <a
                            href={item.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-xs font-semibold hover:text-[var(--accent)] flex items-center gap-1"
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
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-2xl border border-[var(--border-color)] bg-[var(--bg-card)] rounded-lg shadow-2xl overflow-hidden">
            <div className="px-4 py-3 border-b border-[var(--border-color)] bg-[var(--bg-elevated)] flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider">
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
                <div key={s.name} className="p-3.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="font-semibold truncate">{s.name}</div>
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
                      'px-2 py-0.5 text-[10px] font-mono font-bold border rounded-md shrink-0',
                      s.status === 'HEALTHY'
                        ? 'border-[var(--color-bull)]/50 text-[var(--color-bull)] bg-[var(--color-bull)]/10'
                        : s.status === 'UNAVAILABLE'
                        ? 'border-[var(--color-bear)]/50 text-[var(--color-bear)] bg-[var(--color-bear)]/10'
                        : 'border-[var(--color-warn)]/50 text-[var(--color-warn)] bg-[var(--color-warn)]/10'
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
