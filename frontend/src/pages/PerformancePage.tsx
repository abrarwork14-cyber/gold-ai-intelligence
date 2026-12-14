import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import {
  DirectionBadge,
  EmptyState,
  MetricTile,
  Panel,
  WarningBanner,
  formatNum,
  formatUtcDate,
} from '@/components/TerminalUI';

export const PerformancePage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [perf, setPerf] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadPerf = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getPerformanceMetrics();
      setPerf(res);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadPerf();
  }, []);

  const handleEvaluate = async () => {
    setEvaluating(true);
    try {
      await api.evaluatePredictions();
      await loadPerf();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setEvaluating(false);
    }
  };

  const metrics = perf?.metrics;
  const history = perf?.history || [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="text-xs text-[var(--text-secondary)]">
          Auditable prediction ledger: all issued forecasts (winning and losing) are permanently preserved and evaluated against realized market closes.
        </div>
        <button
          onClick={handleEvaluate}
          disabled={evaluating}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] rounded-sm"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${evaluating ? 'animate-spin' : ''}`} />
          {evaluating ? 'Evaluating Mature Predictions...' : 'Evaluate Matured Predictions'}
        </button>
      </div>

      {error && <WarningBanner title="Performance Audit Error" message={error} />}

      <div className="grid grid-cols-2 md:grid-cols-6 gap-2.5">
        <MetricTile
          label="Total Logged"
          value={String(metrics?.total_predictions ?? 0)}
          meta={`Evaluated: ${metrics?.evaluated_count ?? 0}`}
        />
        <MetricTile
          label="Directional Accuracy"
          value={metrics?.directional_accuracy != null ? `${(metrics.directional_accuracy * 100).toFixed(1)}%` : 'N/A'}
          meta="Out-of-sample live ledger"
        />
        <MetricTile
          label="Precision (Bull/Bear)"
          value={metrics?.precision != null ? `${(metrics.precision * 100).toFixed(1)}%` : 'N/A'}
        />
        <MetricTile
          label="Recall"
          value={metrics?.recall != null ? `${(metrics.recall * 100).toFixed(1)}%` : 'N/A'}
        />
        <MetricTile
          label="F1 Score"
          value={metrics?.f1_score != null ? metrics.f1_score.toFixed(3) : 'N/A'}
        />
        <MetricTile
          label="Mean Brier Score"
          value={metrics?.brier_score != null ? metrics.brier_score.toFixed(4) : 'N/A'}
          meta="Lower is better calibrated"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Panel title="Performance by Timeframe" noPadding>
          <table className="w-full text-xs font-mono">
            <thead className="border-b border-[var(--border-color)] text-[10px] uppercase text-[var(--text-secondary)]">
              <tr>
                <th className="text-left px-3 py-2">Horizon</th>
                <th className="text-right px-3 py-2">Issued</th>
                <th className="text-right px-3 py-2">Evaluated</th>
                <th className="text-right px-3 py-2">Accuracy</th>
                <th className="text-right px-3 py-2">Avg Brier</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)]">
              {Object.entries(perf?.by_timeframe || {}).map(([tf, s]: [string, any]) => (
                <tr key={tf}>
                  <td className="px-3 py-2 font-semibold">{tf.toUpperCase()}</td>
                  <td className="px-3 py-2 text-right">{s.total}</td>
                  <td className="px-3 py-2 text-right">{s.evaluated}</td>
                  <td className="px-3 py-2 text-right">
                    {s.accuracy != null ? `${(s.accuracy * 100).toFixed(1)}%` : 'N/A'}
                  </td>
                  <td className="px-3 py-2 text-right">
                    {s.brier_score != null ? s.brier_score.toFixed(4) : '—'}
                  </td>
                </tr>
              ))}
              {Object.keys(perf?.by_timeframe || {}).length === 0 && (
                <tr>
                  <td colSpan={5} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                    No timeframe breakdown yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </Panel>

        <Panel title="Probability Calibration Buckets" noPadding>
          <table className="w-full text-xs font-mono">
            <thead className="border-b border-[var(--border-color)] text-[10px] uppercase text-[var(--text-secondary)]">
              <tr>
                <th className="text-left px-3 py-2">Confidence Bucket</th>
                <th className="text-right px-3 py-2">Count</th>
                <th className="text-right px-3 py-2">Expected Prob</th>
                <th className="text-right px-3 py-2">Empirical Hit Rate</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)]">
              {(perf?.calibration_buckets || []).map((b: any, idx: number) => (
                <tr key={idx}>
                  <td className="px-3 py-2">{b.bucket}</td>
                  <td className="px-3 py-2 text-right">{b.count}</td>
                  <td className="px-3 py-2 text-right">{(b.avg_confidence * 100).toFixed(1)}%</td>
                  <td className="px-3 py-2 text-right">{(b.empirical_accuracy * 100).toFixed(1)}%</td>
                </tr>
              ))}
              {(!perf?.calibration_buckets || perf.calibration_buckets.length === 0) && (
                <tr>
                  <td colSpan={4} className="px-3 py-4 text-center text-[var(--text-secondary)]">
                    Evaluate predictions to inspect empirical calibration.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </Panel>
      </div>

      {history.length > 0 ? (
        <Panel title="Auditable Prediction History (Immutable Ledger)" noPadding>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                <tr>
                  <th className="text-left px-3 py-2">Issued</th>
                  <th className="text-left px-3 py-2">Horizon</th>
                  <th className="text-left px-3 py-2">Predicted</th>
                  <th className="text-right px-3 py-2">Conf</th>
                  <th className="text-right px-3 py-2">Entry $</th>
                  <th className="text-right px-3 py-2">Actual $</th>
                  <th className="text-left px-3 py-2">Actual Dir</th>
                  <th className="text-left px-3 py-2">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)] font-mono">
                {history.map((row: any) => (
                  <tr key={row.id} className="hover:bg-[var(--bg-elevated)]">
                    <td className="px-3 py-2 text-[11px]">{formatUtcDate(row.created_at, timezone)}</td>
                    <td className="px-3 py-2">{row.timeframe.toUpperCase()}</td>
                    <td className="px-3 py-2">
                      <DirectionBadge direction={row.direction} />
                    </td>
                    <td className="px-3 py-2 text-right">
                      {row.confidence_score != null ? `${(row.confidence_score * 100).toFixed(1)}%` : '—'}
                    </td>
                    <td className="px-3 py-2 text-right">{formatNum(row.reference_price)}</td>
                    <td className="px-3 py-2 text-right">
                      {row.result ? formatNum(row.result.actual_price) : 'PENDING'}
                    </td>
                    <td className="px-3 py-2">
                      {row.result ? <DirectionBadge direction={row.result.actual_direction} /> : '—'}
                    </td>
                    <td className="px-3 py-2">
                      {row.result ? (
                        <span
                          className={
                            row.result.is_correct
                              ? 'text-[var(--color-bull)] font-semibold'
                              : 'text-[var(--color-bear)] font-semibold'
                          }
                        >
                          {row.result.is_correct ? 'CORRECT' : 'INCORRECT'} ({row.result.price_change_pct.toFixed(2)}%)
                        </span>
                      ) : (
                        <span className="text-[var(--text-secondary)]">OPEN</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : (
        <EmptyState
          title="No Historical Predictions Recorded"
          description="Predictions issued in Gold AI Prediction are automatically archived here for out-of-sample accuracy tracking."
          actionLabel="Refresh Ledger"
          onAction={loadPerf}
          loading={loading}
        />
      )}
    </div>
  );
};
