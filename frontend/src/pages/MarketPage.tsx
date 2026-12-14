import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { CandlePoint, MarketInstrumentQuote } from '@/types';
import {
  DataQualityBadge,
  EmptyState,
  Panel,
  WarningBanner,
  formatNum,
  formatUtcDate,
} from '@/components/TerminalUI';
import { PriceChart } from '@/charts/PriceChart';

const INSTRUMENTS = [
  { symbol: 'XAUUSD', label: 'XAUUSD (Spot Gold Proxy)' },
  { symbol: 'GC=F', label: 'COMEX Gold Futures' },
  { symbol: 'DX-Y.NYB', label: 'DXY US Dollar Index' },
  { symbol: 'EURUSD=X', label: 'EUR/USD' },
  { symbol: 'JPY=X', label: 'USD/JPY' },
  { symbol: 'SI=F', label: 'Silver Futures' },
  { symbol: '^TNX', label: 'US 10Y Nominal Yield' },
];

export const MarketPage: React.FC<{ theme: 'dark' | 'light'; timezone: string }> = ({
  theme,
  timezone,
}) => {
  const [quotes, setQuotes] = useState<MarketInstrumentQuote[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState('XAUUSD');
  const [timeframe, setTimeframe] = useState('1h');
  const [candles, setCandles] = useState<CandlePoint[]>([]);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadMarket = async () => {
    setLoading(true);
    setError(null);
    try {
      const [qRes, cRes] = await Promise.all([
        api.getMarketQuotes(),
        api.getMarketCandles(selectedSymbol, timeframe, 250),
      ]);
      setQuotes(qRes.quotes || []);
      setCandles(cRes.candles || []);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadMarket();
  }, [selectedSymbol, timeframe]);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await api.syncMarket();
      await loadMarket();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedSymbol}
            onChange={(e) => setSelectedSymbol(e.target.value)}
            className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-xs px-2.5 py-1.5 rounded-sm font-mono"
          >
            {INSTRUMENTS.map((ins) => (
              <option key={ins.symbol} value={ins.symbol}>
                {ins.label}
              </option>
            ))}
          </select>

          <div className="flex items-center gap-1">
            {['5m', '15m', '30m', '1h', '4h', '1d'].map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                className={`px-2 py-1 text-xs font-mono border rounded-sm ${
                  timeframe === tf
                    ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                    : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                }`}
              >
                {tf.toUpperCase()}
              </button>
            ))}
          </div>
        </div>

        <button
          onClick={handleSync}
          disabled={syncing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
          {syncing ? 'Syncing Feeds...' : 'Sync Market Data'}
        </button>
      </div>

      <WarningBanner
        title="Spot vs Futures Transparency"
        message="Spot Gold (XAUUSD) and COMEX Gold Futures (GC=F) are tracked separately. Futures exchange volume is never mislabeled as OTC spot volume."
      />

      {error && <WarningBanner title="Market Feed Error" message={error} />}

      <Panel title={`${selectedSymbol} — ${timeframe.toUpperCase()} Interactive Chart`}>
        {candles.length > 0 ? (
          <PriceChart candles={candles} theme={theme} height={380} />
        ) : (
          <EmptyState
            title="No Candles Available"
            description={`No cached ${timeframe} bars for ${selectedSymbol}. Click Sync Market Data to retrieve bars.`}
            actionLabel="Sync Market Data"
            onAction={handleSync}
            loading={loading || syncing}
          />
        )}
      </Panel>

      <Panel title="Cross-Asset Market Matrix" noPadding>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
              <tr>
                <th className="text-left px-3 py-2">Instrument</th>
                <th className="text-left px-3 py-2">Type</th>
                <th className="text-right px-3 py-2">Last Price</th>
                <th className="text-right px-3 py-2">Change %</th>
                <th className="text-right px-3 py-2">Session High / Low</th>
                <th className="text-right px-3 py-2">Volume</th>
                <th className="text-left px-3 py-2">Quality</th>
                <th className="text-left px-3 py-2">Source & Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)] font-mono">
              {quotes.map((q) => (
                <tr key={q.symbol} className="hover:bg-[var(--bg-elevated)]">
                  <td className="px-3 py-2 font-sans font-medium">
                    {q.label} <span className="font-mono text-[10px] text-[var(--text-secondary)]">({q.symbol})</span>
                  </td>
                  <td className="px-3 py-2 uppercase text-[11px] text-[var(--text-secondary)]">
                    {q.instrument_type}
                  </td>
                  <td className="px-3 py-2 text-right font-semibold">
                    {q.price != null ? formatNum(q.price, q.instrument_type === 'yield' ? 3 : 2) : 'UNAVAILABLE'}
                  </td>
                  <td
                    className={`px-3 py-2 text-right ${
                      q.change_pct == null
                        ? 'text-[var(--text-secondary)]'
                        : q.change_pct >= 0
                        ? 'text-[var(--color-bull)]'
                        : 'text-[var(--color-bear)]'
                    }`}
                  >
                    {q.change_pct != null ? `${q.change_pct >= 0 ? '+' : ''}${q.change_pct.toFixed(2)}%` : '—'}
                  </td>
                  <td className="px-3 py-2 text-right text-[var(--text-secondary)]">
                    {q.high_24h != null ? `${formatNum(q.high_24h)} / ${formatNum(q.low_24h)}` : '—'}
                  </td>
                  <td className="px-3 py-2 text-right text-[var(--text-secondary)]">
                    {q.volume != null ? Math.round(q.volume).toLocaleString() : 'N/A (OTC)'}
                  </td>
                  <td className="px-3 py-2">
                    <DataQualityBadge quality={q.data_quality} />
                  </td>
                  <td className="px-3 py-2 text-[11px] text-[var(--text-secondary)]">
                    {q.source} • {formatUtcDate(q.timestamp, timezone)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
};
