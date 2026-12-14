import React, { useMemo, useState } from 'react';
import { ExternalLink, RefreshCw } from 'lucide-react';
import type { CandlePoint, PageId } from '@/types';
import {
  DirectionBadge,
  EmptyState,
  MetricTile,
  Panel,
  WarningBanner,
  formatNum,
  formatUtcDate,
} from '@/components/TerminalUI';
import { PriceChart } from '@/charts/PriceChart';
import { ComparisonChart } from '@/charts/ComparisonChart';

interface OverviewPageProps {
  overview: any;
  theme: 'dark' | 'light';
  timezone: string;
  loading: boolean;
  onSyncAll: () => void;
  onNavigate: (page: PageId) => void;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  overview,
  theme,
  timezone,
  loading,
  onSyncAll,
  onNavigate,
}) => {
  const [chartTf, setChartTf] = useState<'1h' | '4h' | '1d'>('1h');

  const quotes: Record<string, any> = useMemo(() => {
    const map: Record<string, any> = {};
    for (const q of overview?.quotes || []) {
      map[q.symbol] = q;
    }
    return map;
  }, [overview]);

  const xau = quotes['XAUUSD'];
  const gcf = quotes['GC=F'];
  const dxy = quotes['DX-Y.NYB'];
  const silver = quotes['SI=F'];
  const us10y = quotes['^TNX'];
  const realYield = quotes['DFII10'];
  const prediction = overview?.latest_prediction;
  const technical = overview?.technical;
  const candles: CandlePoint[] = overview?.charts?.[chartTf] || overview?.charts?.['1h'] || [];
  const dxySeries = overview?.charts?.dxy_series || [];
  const yieldSeries = overview?.charts?.yield_series || [];
  const sentimentHistory = overview?.charts?.sentiment_history || [];
  const predictionHistory = overview?.charts?.prediction_history || [];

  const bullColor = theme === 'dark' ? '#22C55E' : '#15803D';
  const bearColor = theme === 'dark' ? '#EF4444' : '#B91C1C';
  const primaryColor = theme === 'dark' ? '#FFFFFF' : '#111111';
  const mutedColor = theme === 'dark' ? '#A0A0A0' : '#666666';

  if (!overview && !loading) {
    return (
      <EmptyState
        title="Terminal Initializing — No Cached Market Data"
        description="Synchronize live public market feeds, CFTC positioning, news, and economic calendar to populate the institutional Gold dashboard."
        actionLabel="Synchronize All Sources"
        onAction={onSyncAll}
        loading={loading}
      />
    );
  }

  const anyUnavailable = !xau || xau.data_quality === 'unavailable';

  return (
    <div className="space-y-4">
      {anyUnavailable && (
        <WarningBanner
          title="Market Feed Notice"
          message="Primary XAUUSD feed is currently unavailable or awaiting initial sync. No synthetic prices are displayed."
        />
      )}

      {/* Top Market Overview Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-2.5">
        <MetricTile
          label="XAUUSD (Spot Proxy)"
          value={xau?.price != null ? formatNum(xau.price, 2, '$') : 'UNAVAILABLE'}
          delta={
            xau?.change_pct != null
              ? `${xau.change_pct >= 0 ? '+' : ''}${xau.change_pct.toFixed(2)}%`
              : undefined
          }
          deltaBias={
            xau?.change_pct == null ? 'neutral' : xau.change_pct >= 0 ? 'bull' : 'bear'
          }
          meta={
            xau?.high_24h != null
              ? `H: ${formatNum(xau.high_24h)} / L: ${formatNum(xau.low_24h)}`
              : xau?.source || 'No feed'
          }
          quality={xau?.data_quality || 'unavailable'}
        />
        <MetricTile
          label="COMEX Gold Futures"
          value={gcf?.price != null ? formatNum(gcf.price, 2, '$') : 'UNAVAILABLE'}
          delta={
            gcf?.change_pct != null
              ? `${gcf.change_pct >= 0 ? '+' : ''}${gcf.change_pct.toFixed(2)}%`
              : undefined
          }
          deltaBias={
            gcf?.change_pct == null ? 'neutral' : gcf.change_pct >= 0 ? 'bull' : 'bear'
          }
          meta={gcf?.volume != null ? `Vol: ${Math.round(gcf.volume).toLocaleString()}` : 'GC=F'}
          quality={gcf?.data_quality || 'unavailable'}
        />
        <MetricTile
          label="DXY Dollar Index"
          value={dxy?.price != null ? formatNum(dxy.price, 2) : 'UNAVAILABLE'}
          delta={
            dxy?.change_pct != null
              ? `${dxy.change_pct >= 0 ? '+' : ''}${dxy.change_pct.toFixed(2)}%`
              : undefined
          }
          deltaBias={
            dxy?.change_pct == null ? 'neutral' : dxy.change_pct >= 0 ? 'bull' : 'bear'
          }
          meta={dxy?.change_pct != null ? (dxy.change_pct > 0 ? 'USD Strengthening' : 'USD Softening') : 'DX-Y.NYB'}
          quality={dxy?.data_quality || 'unavailable'}
        />
        <MetricTile
          label="Silver (COMEX)"
          value={silver?.price != null ? formatNum(silver.price, 2, '$') : 'UNAVAILABLE'}
          delta={
            silver?.change_pct != null
              ? `${silver.change_pct >= 0 ? '+' : ''}${silver.change_pct.toFixed(2)}%`
              : undefined
          }
          deltaBias={
            silver?.change_pct == null ? 'neutral' : silver.change_pct >= 0 ? 'bull' : 'bear'
          }
          meta="SI=F"
          quality={silver?.data_quality || 'unavailable'}
        />
        <MetricTile
          label="US 10Y Yield"
          value={us10y?.price != null ? `${us10y.price.toFixed(3)}%` : 'UNAVAILABLE'}
          delta={
            us10y?.change_pct != null
              ? `${us10y.change_pct >= 0 ? '+' : ''}${us10y.change_pct.toFixed(2)}%`
              : undefined
          }
          deltaBias={
            us10y?.change_pct == null ? 'neutral' : us10y.change_pct >= 0 ? 'bear' : 'bull'
          }
          meta="Nominal Treasury (^TNX)"
          quality={us10y?.data_quality || 'unavailable'}
        />
        <MetricTile
          label="US 10Y Real Yield"
          value={realYield?.price != null ? `${realYield.price.toFixed(2)}%` : 'UNAVAILABLE'}
          meta={realYield?.note || 'FRED DFII10 TIPS'}
          quality={realYield?.data_quality || 'unavailable'}
        />
        <MetricTile
          label="Gold Trend / ATR"
          value={technical?.structure_bias || 'PENDING'}
          meta={
            technical?.atr_14 != null
              ? `ATR(14): $${technical.atr_14.toFixed(2)} • RSI: ${technical.rsi_14?.toFixed(1) ?? 'N/A'}`
              : 'Run sync to compute'
          }
          quality={technical ? 'delayed' : 'unavailable'}
        />
      </div>

      {/* Main Grid: Chart + AI Market Bias */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <Panel
          className="xl:col-span-8"
          title="XAUUSD Price Action"
          subtitle="Interactive candlestick view • Delayed public market feed"
          rightSlot={
            <div className="flex items-center gap-1">
              {(['1h', '4h', '1d'] as const).map((tf) => (
                <button
                  key={tf}
                  onClick={() => setChartTf(tf)}
                  className={`px-2 py-0.5 text-[11px] font-mono border rounded-sm ${
                    chartTf === tf
                      ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                      : 'border-[var(--border-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {tf.toUpperCase()}
                </button>
              ))}
            </div>
          }
        >
          {candles.length > 0 ? (
            <PriceChart
              candles={candles}
              theme={theme}
              height={340}
              levels={[
                ...(technical?.pdh ? [{ price: technical.pdh, label: 'PDH', color: '#A0A0A0' }] : []),
                ...(technical?.pdl ? [{ price: technical.pdl, label: 'PDL', color: '#A0A0A0' }] : []),
              ]}
            />
          ) : (
            <EmptyState
              title="No Candle History Cached"
              description="Click Sync Data in the top bar to retrieve historical OHLCV bars for Gold."
              actionLabel="Sync Market Data"
              onAction={onSyncAll}
              loading={loading}
            />
          )}
        </Panel>

        {/* AI Market Bias Panel */}
        <Panel
          className="xl:col-span-4"
          title="AI Market Bias"
          subtitle={prediction ? `Model: ${prediction.model_status.replace(/_/g, ' ')}` : 'Awaiting prediction'}
          rightSlot={
            <button
              onClick={() => onNavigate('prediction')}
              className="text-[11px] font-mono underline text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              FULL MODEL →
            </button>
          }
        >
          {prediction ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between border border-[var(--border-color)] bg-[var(--bg-primary)] p-3 rounded-sm">
                <div>
                  <div className="text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                    Direction ({prediction.timeframe})
                  </div>
                  <div className="mt-1">
                    <DirectionBadge direction={prediction.direction} size="md" />
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                    Confidence
                  </div>
                  <div className="text-xl font-mono font-bold tabular-nums">
                    {prediction.confidence_score != null
                      ? `${(prediction.confidence_score * 100).toFixed(1)}%`
                      : 'N/A'}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 text-center font-mono text-xs">
                <div className="border border-[var(--border-color)] p-2 rounded-sm">
                  <div className="text-[10px] text-[var(--text-secondary)]">BULL</div>
                  <div className="text-[var(--color-bull)] font-semibold">
                    {prediction.bullish_probability != null
                      ? `${(prediction.bullish_probability * 100).toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
                <div className="border border-[var(--border-color)] p-2 rounded-sm">
                  <div className="text-[10px] text-[var(--text-secondary)]">NEUTRAL</div>
                  <div className="text-[var(--text-secondary)] font-semibold">
                    {prediction.neutral_probability != null
                      ? `${(prediction.neutral_probability * 100).toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
                <div className="border border-[var(--border-color)] p-2 rounded-sm">
                  <div className="text-[10px] text-[var(--text-secondary)]">BEAR</div>
                  <div className="text-[var(--color-bear)] font-semibold">
                    {prediction.bearish_probability != null
                      ? `${(prediction.bearish_probability * 100).toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
              </div>

              <div className="text-[11px] font-mono text-[var(--text-secondary)] flex justify-between">
                <span>Generated: {formatUtcDate(prediction.created_at, timezone)}</span>
                <span>N={prediction.sample_size}</span>
              </div>

              <div className="space-y-2 pt-1 border-t border-[var(--border-color)]">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-bull)] mb-1">
                    Bullish Evidence
                  </div>
                  <ul className="space-y-1 text-xs text-[var(--text-secondary)]">
                    {(prediction.supporting_factors || []).slice(0, 3).map((f: string, idx: number) => (
                      <li key={idx} className="leading-snug">• {f}</li>
                    ))}
                    {(!prediction.supporting_factors || prediction.supporting_factors.length === 0) && (
                      <li>• None identified in current window.</li>
                    )}
                  </ul>
                </div>

                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-bear)] mb-1">
                    Bearish / Contradicting Evidence
                  </div>
                  <ul className="space-y-1 text-xs text-[var(--text-secondary)]">
                    {(prediction.contradicting_factors || []).slice(0, 3).map((f: string, idx: number) => (
                      <li key={idx} className="leading-snug">• {f}</li>
                    ))}
                    {(!prediction.contradicting_factors || prediction.contradicting_factors.length === 0) && (
                      <li>• None identified in current window.</li>
                    )}
                  </ul>
                </div>
              </div>
            </div>
          ) : (
            <EmptyState
              title="No Prediction Generated"
              description="Run intelligence sync or generate a calibrated prediction in Gold AI Prediction."
              actionLabel="Open Prediction Engine"
              onAction={() => onNavigate('prediction')}
            />
          )}
        </Panel>
      </div>

      {/* Intelligence Overview Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        {/* Latest Important News */}
        <Panel
          title="Latest Global News"
          rightSlot={
            <button
              onClick={() => onNavigate('news')}
              className="text-[10px] font-mono underline text-[var(--text-secondary)]"
            >
              ALL NEWS
            </button>
          }
        >
          <div className="space-y-2.5">
            {(overview?.latest_news || []).slice(0, 4).map((item: any) => (
              <div key={item.id} className="border-b border-[var(--border-color)] last:border-b-0 pb-2 last:pb-0">
                <div className="flex items-center justify-between gap-2 mb-0.5">
                  <span className="text-[10px] font-mono text-[var(--text-secondary)] truncate">
                    {item.source} • {formatUtcDate(item.published_at, timezone)}
                  </span>
                  <DirectionBadge direction={item.gold_bias} />
                </div>
                <a
                  href={item.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-xs font-medium text-[var(--text-primary)] hover:underline inline-flex items-start gap-1"
                >
                  <span className="line-clamp-2">{item.headline}</span>
                  <ExternalLink className="w-3 h-3 shrink-0 mt-0.5 text-[var(--text-secondary)]" />
                </a>
              </div>
            ))}
            {(!overview?.latest_news || overview.latest_news.length === 0) && (
              <p className="text-xs text-[var(--text-secondary)]">No news items synced yet.</p>
            )}
          </div>
        </Panel>

        {/* Upcoming High-Impact Events */}
        <Panel
          title="Upcoming Macro Events"
          rightSlot={
            <button
              onClick={() => onNavigate('calendar')}
              className="text-[10px] font-mono underline text-[var(--text-secondary)]"
            >
              CALENDAR
            </button>
          }
        >
          <div className="space-y-2.5">
            {(overview?.upcoming_events || []).slice(0, 4).map((ev: any) => (
              <div key={ev.id} className="border-b border-[var(--border-color)] last:border-b-0 pb-2 last:pb-0">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-[var(--text-primary)] truncate">
                    {ev.title}
                  </span>
                  <span
                    className={`text-[10px] font-mono px-1.5 py-0.5 border rounded-sm ${
                      ev.impact_level === 'HIGH'
                        ? 'border-[var(--color-warn)]/50 text-[var(--color-warn)]'
                        : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                    }`}
                  >
                    {ev.impact_level}
                  </span>
                </div>
                <div className="text-[11px] font-mono text-[var(--text-secondary)] mt-0.5 flex justify-between">
                  <span>{formatUtcDate(ev.event_time, timezone)}</span>
                  <span>
                    F: {ev.forecast_value ?? '—'} | P: {ev.previous_value ?? '—'}
                  </span>
                </div>
              </div>
            ))}
            {(!overview?.upcoming_events || overview.upcoming_events.length === 0) && (
              <p className="text-xs text-[var(--text-secondary)]">No upcoming events synced.</p>
            )}
          </div>
        </Panel>

        {/* Institutional Positioning Summary */}
        <Panel
          title="Institutional Positioning"
          rightSlot={
            <button
              onClick={() => onNavigate('institutional')}
              className="text-[10px] font-mono underline text-[var(--text-secondary)]"
            >
              COT / ETF
            </button>
          }
        >
          {overview?.institutional_summary ? (
            <div className="space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-[var(--text-secondary)]">Managed Money Net</span>
                <span className="font-mono font-semibold">
                  {overview.institutional_summary.managed_money_net?.toLocaleString() ?? 'N/A'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[var(--text-secondary)]">Weekly Change</span>
                <span
                  className={`font-mono font-semibold ${
                    (overview.institutional_summary.weekly_change_mm_net || 0) >= 0
                      ? 'text-[var(--color-bull)]'
                      : 'text-[var(--color-bear)]'
                  }`}
                >
                  {overview.institutional_summary.weekly_change_mm_net != null
                    ? `${overview.institutional_summary.weekly_change_mm_net >= 0 ? '+' : ''}${overview.institutional_summary.weekly_change_mm_net.toLocaleString()}`
                    : 'N/A'}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[var(--text-secondary)]">Long/Short Ratio</span>
                <span className="font-mono">
                  {overview.institutional_summary.long_short_ratio?.toFixed(2) ?? 'N/A'}x
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[var(--text-secondary)]">CFTC Bias</span>
                <DirectionBadge direction={overview.institutional_summary.bias || 'NEUTRAL'} />
              </div>
              <div className="text-[10px] font-mono text-[var(--text-secondary)] pt-1 border-t border-[var(--border-color)]">
                Report Date: {formatUtcDate(overview.institutional_summary.report_date, timezone)} (Delayed weekly)
              </div>
            </div>
          ) : (
            <p className="text-xs text-[var(--text-secondary)]">CFTC positioning not yet synced.</p>
          )}
        </Panel>

        {/* Sentiment & Volatility */}
        <Panel
          title="Sentiment & Volatility"
          rightSlot={
            <button
              onClick={() => onNavigate('sentiment')}
              className="text-[10px] font-mono underline text-[var(--text-secondary)]"
            >
              SENTIMENT
            </button>
          }
        >
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">Retail Bullish %</span>
              <span className="font-mono text-[var(--color-bull)]">
                {overview?.sentiment_summary?.retail_bullish_pct != null
                  ? `${overview.sentiment_summary.retail_bullish_pct.toFixed(1)}%`
                  : 'N/A'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">Retail Bearish %</span>
              <span className="font-mono text-[var(--color-bear)]">
                {overview?.sentiment_summary?.retail_bearish_pct != null
                  ? `${overview.sentiment_summary.retail_bearish_pct.toFixed(1)}%`
                  : 'N/A'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">Analyst / Media Tone</span>
              <DirectionBadge direction={overview?.sentiment_summary?.analyst_bias || 'NEUTRAL'} />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[var(--text-secondary)]">Analyzed Posts</span>
              <span className="font-mono">{overview?.sentiment_summary?.total_posts ?? 0}</span>
            </div>
            <div className="flex items-center justify-between pt-1 border-t border-[var(--border-color)]">
              <span className="text-[var(--text-secondary)]">Volatility (ATR 14)</span>
              <span className="font-mono">
                {technical?.atr_14 != null ? `$${technical.atr_14.toFixed(2)}` : 'N/A'}
              </span>
            </div>
          </div>
        </Panel>
      </div>

      {/* Comparison & History Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Panel title="DXY & US10Y Yield Comparison" subtitle="Macro inverse drivers">
          {dxySeries.length > 0 || yieldSeries.length > 0 ? (
            <ComparisonChart
              theme={theme}
              height={200}
              series={[
                { name: 'DXY Index', color: primaryColor, data: dxySeries },
                { name: 'US 10Y (%)', color: mutedColor, data: yieldSeries },
              ]}
            />
          ) : (
            <div className="h-[200px] flex items-center justify-center text-xs text-[var(--text-secondary)]">
              Sync market data to render DXY & Yield series.
            </div>
          )}
        </Panel>

        <Panel title="Sentiment Score History" subtitle="Net public sentiment (-1 to +1)">
          {sentimentHistory.length > 0 ? (
            <ComparisonChart
              theme={theme}
              height={200}
              series={[{ name: 'Sentiment Score', color: bullColor, data: sentimentHistory }]}
            />
          ) : (
            <div className="h-[200px] flex items-center justify-center text-xs text-[var(--text-secondary)]">
              No sentiment history logged yet.
            </div>
          )}
        </Panel>

        <Panel title="AI Prediction Confidence History" subtitle="Bullish vs Bearish probabilities">
          {predictionHistory.length > 0 ? (
            <ComparisonChart
              theme={theme}
              height={200}
              series={[
                { name: 'Bullish Prob', color: bullColor, data: predictionHistory.map((p: any) => ({ time: p.time, value: p.bull })) },
                { name: 'Bearish Prob', color: bearColor, data: predictionHistory.map((p: any) => ({ time: p.time, value: p.bear })) },
              ]}
            />
          ) : (
            <div className="h-[200px] flex items-center justify-center text-xs text-[var(--text-secondary)]">
              Generate predictions to track probability trajectory.
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
};
