import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { CandlePoint, TechnicalSnapshot } from '@/types';
import {
  DirectionBadge,
  EmptyState,
  MetricTile,
  Panel,
  WarningBanner,
  formatNum,
} from '@/components/TerminalUI';
import { PriceChart } from '@/charts/PriceChart';

export const TechnicalPage: React.FC<{ theme: 'dark' | 'light' }> = ({ theme }) => {
  const [timeframe, setTimeframe] = useState('1h');
  const [snapshot, setSnapshot] = useState<TechnicalSnapshot | null>(null);
  const [candles, setCandles] = useState<CandlePoint[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadTechnical = async () => {
    setLoading(true);
    setError(null);
    try {
      const [techRes, candleRes] = await Promise.all([
        api.getTechnicalAnalysis(timeframe),
        api.getMarketCandles('XAUUSD', timeframe, 220),
      ]);
      setSnapshot(techRes.technical || null);
      setCandles(candleRes.candles || []);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTechnical();
  }, [timeframe]);

  const levels = [
    ...(snapshot?.pdh ? [{ price: snapshot.pdh, label: 'PDH', color: '#22C55E' }] : []),
    ...(snapshot?.pdl ? [{ price: snapshot.pdl, label: 'PDL', color: '#EF4444' }] : []),
    ...(snapshot?.pwh ? [{ price: snapshot.pwh, label: 'PWH', color: '#A0A0A0' }] : []),
    ...(snapshot?.pwl ? [{ price: snapshot.pwl, label: 'PWL', color: '#A0A0A0' }] : []),
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="flex items-center gap-1">
          {['5m', '15m', '30m', '1h', '4h', '1d'].map((tf) => (
            <button
              key={tf}
              onClick={() => setTimeframe(tf)}
              className={`px-2.5 py-1 text-xs font-mono border rounded-sm ${
                timeframe === tf
                  ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                  : 'border-[var(--border-color)] text-[var(--text-secondary)]'
              }`}
            >
              {tf.toUpperCase()}
            </button>
          ))}
        </div>

        <button
          onClick={loadTechnical}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] rounded-sm"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          Recompute Structure
        </button>
      </div>

      {error && <WarningBanner title="Technical Analysis Error" message={error} />}

      {snapshot ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-6 gap-2.5">
            <MetricTile label="Structure Bias" value={snapshot.structure_bias} meta={`TF: ${timeframe.toUpperCase()}`} />
            <MetricTile
              label="RSI (14)"
              value={snapshot.rsi_14 != null ? snapshot.rsi_14.toFixed(2) : 'N/A'}
              meta={
                snapshot.rsi_14 != null
                  ? snapshot.rsi_14 > 70
                    ? 'Overbought'
                    : snapshot.rsi_14 < 30
                    ? 'Oversold'
                    : 'Neutral Zone'
                  : undefined
              }
            />
            <MetricTile
              label="MACD Hist"
              value={snapshot.macd_hist != null ? snapshot.macd_hist.toFixed(3) : 'N/A'}
              deltaBias={(snapshot.macd_hist || 0) >= 0 ? 'bull' : 'bear'}
            />
            <MetricTile
              label="ATR (14)"
              value={snapshot.atr_14 != null ? formatNum(snapshot.atr_14, 2, '$') : 'N/A'}
              meta="Volatility gauge"
            />
            <MetricTile
              label="PDH / PDL"
              value={`${formatNum(snapshot.pdh)} / ${formatNum(snapshot.pdl)}`}
              meta="Previous Day H/L"
            />
            <MetricTile
              label="PWH / PWL"
              value={`${formatNum(snapshot.pwh)} / ${formatNum(snapshot.pwl)}`}
              meta="Previous Week H/L"
            />
          </div>

          <Panel title={`XAUUSD Technical Structure & Liquidity Map (${timeframe.toUpperCase()})`}>
            {candles.length > 0 ? (
              <PriceChart candles={candles} theme={theme} height={360} levels={levels} />
            ) : (
              <div className="py-10 text-center text-xs text-[var(--text-secondary)]">
                No candles loaded for {timeframe}.
              </div>
            )}
          </Panel>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Panel title="Moving Averages & Key S/R">
              <div className="space-y-1.5 text-xs font-mono">
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">EMA 20 / SMA 20</span>
                  <span>
                    {formatNum(snapshot.ema_20)} / {formatNum(snapshot.sma_20)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">EMA 50 / SMA 50</span>
                  <span>
                    {formatNum(snapshot.ema_50)} / {formatNum(snapshot.sma_50)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-secondary)]">SMA 200</span>
                  <span>{formatNum(snapshot.sma_200)}</span>
                </div>
                <div className="pt-2 border-t border-[var(--border-color)]">
                  <div className="text-[10px] text-[var(--text-secondary)] uppercase mb-1">
                    Resistance Levels
                  </div>
                  <div>{snapshot.resistance_levels.map((r) => `$${r.toFixed(2)}`).join(' • ') || 'None'}</div>
                </div>
                <div>
                  <div className="text-[10px] text-[var(--text-secondary)] uppercase mb-1">
                    Support Levels
                  </div>
                  <div>{snapshot.support_levels.map((s) => `$${s.toFixed(2)}`).join(' • ') || 'None'}</div>
                </div>
              </div>
            </Panel>

            <Panel title="Market Structure (BOS / MSS / Sweeps)">
              <div className="space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-[var(--text-secondary)]">Break of Structure (BOS)</span>
                  <span className="font-mono">{snapshot.bos_events.length} detected</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[var(--text-secondary)]">Market Structure Shifts (MSS)</span>
                  <span className="font-mono">{snapshot.mss_events.length} detected</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[var(--text-secondary)]">Liquidity Sweeps</span>
                  <span className="font-mono">{snapshot.liquidity_sweeps.length} detected</span>
                </div>
                <div className="border-t border-[var(--border-color)] pt-2 space-y-1">
                  {[...snapshot.bos_events, ...snapshot.mss_events, ...snapshot.liquidity_sweeps]
                    .slice(0, 5)
                    .map((ev: any, idx) => (
                      <div key={idx} className="flex items-center justify-between font-mono text-[11px]">
                        <span>{ev.type || ev.event}</span>
                        <DirectionBadge direction={ev.direction || 'NEUTRAL'} />
                        <span>{ev.level ? `$${Number(ev.level).toFixed(2)}` : ''}</span>
                      </div>
                    ))}
                </div>
              </div>
            </Panel>

            <Panel title="FVG, Order Blocks & Session Ranges">
              <div className="space-y-2 text-xs font-mono">
                <div>
                  <div className="text-[10px] text-[var(--text-secondary)] uppercase mb-1">
                    Session Highs / Lows (UTC)
                  </div>
                  {Object.entries(snapshot.session_levels || {}).map(([sess, rng]) => (
                    <div key={sess} className="flex justify-between py-0.5">
                      <span className="uppercase text-[var(--text-secondary)]">{sess}</span>
                      <span>
                        H: {formatNum(rng?.high)} / L: {formatNum(rng?.low)}
                      </span>
                    </div>
                  ))}
                </div>
                <div className="border-t border-[var(--border-color)] pt-2">
                  <div className="text-[10px] text-[var(--text-secondary)] uppercase mb-1">
                    Active Fair Value Gaps ({snapshot.fvg_zones.length})
                  </div>
                  {snapshot.fvg_zones.slice(0, 3).map((z: any, i) => (
                    <div key={i} className="flex justify-between text-[11px]">
                      <span>{z.direction} FVG</span>
                      <span>
                        ${Number(z.low).toFixed(2)} – ${Number(z.high).toFixed(2)}
                      </span>
                    </div>
                  ))}
                </div>
                <div className="border-t border-[var(--border-color)] pt-2">
                  <div className="text-[10px] text-[var(--text-secondary)] uppercase mb-1">
                    Order Blocks ({snapshot.order_blocks.length})
                  </div>
                  {snapshot.order_blocks.slice(0, 3).map((ob: any, i) => (
                    <div key={i} className="flex justify-between text-[11px]">
                      <span>{ob.direction} OB</span>
                      <span>
                        ${Number(ob.low).toFixed(2)} – ${Number(ob.high).toFixed(2)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </Panel>
          </div>
        </>
      ) : (
        <EmptyState
          title="No Technical Snapshot Computed"
          description="Synchronize XAUUSD market data first to compute quantitative indicators, liquidity sweeps, FVGs, and order blocks."
          actionLabel="Refresh Technicals"
          onAction={loadTechnical}
          loading={loading}
        />
      )}
    </div>
  );
};
