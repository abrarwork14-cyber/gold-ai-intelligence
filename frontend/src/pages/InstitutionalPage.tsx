import React, { useEffect, useState } from 'react';
import { ExternalLink, RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { CentralBankItem, ETFFlowItem, InstitutionalPositionItem } from '@/types';
import {
  DirectionBadge,
  EmptyState,
  MetricTile,
  Panel,
  WarningBanner,
  formatNum,
  formatUtcDate,
} from '@/components/TerminalUI';

export const InstitutionalPage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [cftc, setCftc] = useState<InstitutionalPositionItem[]>([]);
  const [etfs, setEtfs] = useState<ETFFlowItem[]>([]);
  const [centralBanks, setCentralBanks] = useState<CentralBankItem[]>([]);
  const [report, setReport] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getInstitutional();
      setCftc(res.cftc_positions || []);
      setEtfs(res.etf_flows || []);
      setCentralBanks(res.central_banks || []);
      setReport(res.report || null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await api.syncInstitutional();
      await loadData();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSyncing(false);
    }
  };

  const latest = cftc[0];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="text-xs text-[var(--text-secondary)]">
          Public institutional disclosures: CFTC Disaggregated COT (Weekly Tuesday snapshot, Friday release), COMEX Gold ETFs, & Official Central Bank Reserves.
        </div>
        <button
          onClick={handleSync}
          disabled={syncing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
          {syncing ? 'Syncing CFTC / ETFs...' : 'Sync Institutional Data'}
        </button>
      </div>

      {error && <WarningBanner title="Institutional Module Error" message={error} />}

      <WarningBanner
        title="Reporting Transparency & Delay Notice"
        message="Private bank order flow is not accessible. CFTC COT data reflects Tuesday positions released Friday 15:30 ET. ETF dollar-volume & flow proxies are delayed daily market data."
      />

      {latest ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <MetricTile
              label="Managed Money Net"
              value={latest.managed_money_net != null ? latest.managed_money_net.toLocaleString() : 'N/A'}
              delta={
                latest.weekly_change_mm_net != null
                  ? `${latest.weekly_change_mm_net >= 0 ? '+' : ''}${latest.weekly_change_mm_net.toLocaleString()} w/w`
                  : undefined
              }
              deltaBias={(latest.weekly_change_mm_net || 0) >= 0 ? 'bull' : 'bear'}
              meta={`L: ${latest.managed_money_long?.toLocaleString() ?? '—'} | S: ${latest.managed_money_short?.toLocaleString() ?? '—'}`}
              quality={latest.data_quality}
            />
            <MetricTile
              label="Commercial Net"
              value={latest.commercial_net != null ? latest.commercial_net.toLocaleString() : 'N/A'}
              meta={`L: ${latest.commercial_long?.toLocaleString() ?? '—'} | S: ${latest.commercial_short?.toLocaleString() ?? '—'}`}
              quality={latest.data_quality}
            />
            <MetricTile
              label="MM Long/Short Ratio"
              value={latest.long_short_ratio != null ? `${latest.long_short_ratio.toFixed(2)}x` : 'N/A'}
              meta={`Crowding: ${latest.crowding_percentile?.toFixed(0) ?? '—'}%ile`}
              quality={latest.data_quality}
            />
            <MetricTile
              label="COMEX Open Interest"
              value={latest.open_interest != null ? latest.open_interest.toLocaleString() : 'N/A'}
              meta={`As of ${formatUtcDate(latest.report_date, timezone)}`}
              quality={latest.data_quality}
            />
            <MetricTile
              label="Positioning Bias"
              value={latest.bias}
              meta={latest.source}
              quality={latest.data_quality}
            />
          </div>

          {report && (
            <Panel title="Institutional Intelligence Synthesis (6-Point Assessment)">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                {(report.questions || []).map((q: any, idx: number) => (
                  <div key={idx} className="border border-[var(--border-color)] bg-[var(--bg-primary)] p-3 rounded-sm">
                    <div className="font-semibold text-[var(--text-primary)] mb-1">{q.question}</div>
                    <p className="text-[var(--text-secondary)] leading-relaxed">{q.answer}</p>
                  </div>
                ))}
              </div>
            </Panel>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <Panel className="lg:col-span-7" title="CFTC COT Historical Positioning (COMEX Gold)" noPadding>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                    <tr>
                      <th className="text-left px-3 py-2">Report Date</th>
                      <th className="text-right px-3 py-2">MM Long</th>
                      <th className="text-right px-3 py-2">MM Short</th>
                      <th className="text-right px-3 py-2">MM Net</th>
                      <th className="text-right px-3 py-2">W/W Δ</th>
                      <th className="text-right px-3 py-2">Open Int.</th>
                      <th className="text-left px-3 py-2">Bias</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-color)] font-mono">
                    {cftc.slice(0, 15).map((row, idx) => (
                      <tr key={idx} className="hover:bg-[var(--bg-elevated)]">
                        <td className="px-3 py-2">{row.report_date.slice(0, 10)}</td>
                        <td className="px-3 py-2 text-right">{row.managed_money_long?.toLocaleString() ?? '—'}</td>
                        <td className="px-3 py-2 text-right">{row.managed_money_short?.toLocaleString() ?? '—'}</td>
                        <td className="px-3 py-2 text-right font-semibold">{row.managed_money_net?.toLocaleString() ?? '—'}</td>
                        <td
                          className={`px-3 py-2 text-right ${
                            (row.weekly_change_mm_net || 0) >= 0
                              ? 'text-[var(--color-bull)]'
                              : 'text-[var(--color-bear)]'
                          }`}
                        >
                          {row.weekly_change_mm_net != null
                            ? `${row.weekly_change_mm_net >= 0 ? '+' : ''}${row.weekly_change_mm_net.toLocaleString()}`
                            : '—'}
                        </td>
                        <td className="px-3 py-2 text-right">{row.open_interest?.toLocaleString() ?? '—'}</td>
                        <td className="px-3 py-2">
                          <DirectionBadge direction={row.bias} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <Panel className="lg:col-span-5" title="Gold ETF Activity (GLD / IAU / GLDM / SGOL)" noPadding>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                    <tr>
                      <th className="text-left px-3 py-2">Ticker</th>
                      <th className="text-right px-3 py-2">Close</th>
                      <th className="text-right px-3 py-2">Est. Flow ($M)</th>
                      <th className="text-left px-3 py-2">Direction</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-color)] font-mono">
                    {etfs.slice(0, 12).map((e, idx) => (
                      <tr key={idx} className="hover:bg-[var(--bg-elevated)]">
                        <td className="px-3 py-2 font-semibold">{e.ticker}</td>
                        <td className="px-3 py-2 text-right">{formatNum(e.close_price, 2, '$')}</td>
                        <td className="px-3 py-2 text-right">
                          {e.estimated_flow_usd_m != null ? formatNum(e.estimated_flow_usd_m, 2, '$') : 'N/A'}
                        </td>
                        <td className="px-3 py-2">
                          <DirectionBadge
                            direction={
                              e.flow_direction === 'INFLOW'
                                ? 'BULLISH'
                                : e.flow_direction === 'OUTFLOW'
                                ? 'BEARISH'
                                : 'NEUTRAL'
                            }
                          />
                        </td>
                      </tr>
                    ))}
                    {etfs.length === 0 && (
                      <tr>
                        <td colSpan={4} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                          No ETF flow records yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </Panel>
          </div>

          <Panel title="Central Bank Official Gold Reserves & Announcements" noPadding>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                  <tr>
                    <th className="text-left px-3 py-2">Country / Central Bank</th>
                    <th className="text-left px-3 py-2">Period</th>
                    <th className="text-left px-3 py-2">Action</th>
                    <th className="text-right px-3 py-2">Net Tonnes</th>
                    <th className="text-left px-3 py-2">Summary & Source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-color)]">
                  {centralBanks.map((cb, idx) => (
                    <tr key={idx} className="hover:bg-[var(--bg-elevated)]">
                      <td className="px-3 py-2 font-medium">
                        {cb.country} — <span className="text-[var(--text-secondary)]">{cb.central_bank}</span>
                      </td>
                      <td className="px-3 py-2 font-mono">{cb.period}</td>
                      <td className="px-3 py-2">
                        <DirectionBadge
                          direction={cb.action === 'BUY' ? 'BULLISH' : cb.action === 'SELL' ? 'BEARISH' : 'NEUTRAL'}
                        />
                      </td>
                      <td className="px-3 py-2 text-right font-mono">
                        {cb.net_purchase_tonnes != null ? `${cb.net_purchase_tonnes.toFixed(1)}t` : '—'}
                      </td>
                      <td className="px-3 py-2 text-[var(--text-secondary)]">
                        <div>{cb.summary}</div>
                        {cb.source_url && (
                          <a
                            href={cb.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-[10px] font-mono underline mt-0.5"
                          >
                            {cb.source} <ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        )}
                      </td>
                    </tr>
                  ))}
                  {centralBanks.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                        No central bank reserve records synced yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      ) : (
        <EmptyState
          title="No Institutional Positioning Cached"
          description="Fetch the latest CFTC Commitment of Traders disaggregated Gold report, Gold ETF volume/flow proxies, and central bank updates."
          actionLabel="Sync Institutional Data"
          onAction={handleSync}
          loading={loading || syncing}
        />
      )}
    </div>
  );
};
