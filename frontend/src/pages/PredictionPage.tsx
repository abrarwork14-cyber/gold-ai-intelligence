import React, { useEffect, useState } from 'react';
import { BrainCircuit, CheckCircle2, Play, RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { PredictionRecord } from '@/types';
import {
  DirectionBadge,
  EmptyState,
  Panel,
  WarningBanner,
  formatNum,
  formatUtcDate,
} from '@/components/TerminalUI';

const HORIZONS = ['5m', '15m', '30m', '1h', '4h', '1d'];

export const PredictionPage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [selectedTf, setSelectedTf] = useState('1h');
  const [predictions, setPredictions] = useState<PredictionRecord[]>([]);
  const [trainingSummary, setTrainingSummary] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getPredictions();
      setPredictions(res.predictions || []);
      setTrainingSummary(res.training_summary || null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleGenerate = async () => {
    setActionBusy('generate');
    setError(null);
    try {
      await api.generatePrediction(selectedTf);
      await loadData();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setActionBusy(null);
    }
  };

  const handleTrain = async () => {
    setActionBusy('train');
    setError(null);
    try {
      const res = await api.trainModels();
      setTrainingSummary(res);
      await loadData();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setActionBusy(null);
    }
  };

  const handleEvaluate = async () => {
    setActionBusy('evaluate');
    setError(null);
    try {
      await api.evaluatePredictions();
      await loadData();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setActionBusy(null);
    }
  };

  const activePrediction =
    predictions.find((p) => p.timeframe === selectedTf) || predictions[0] || null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="flex flex-wrap items-center gap-1.5">
          {HORIZONS.map((tf) => (
            <button
              key={tf}
              onClick={() => setSelectedTf(tf)}
              className={`px-3 py-1.5 text-xs font-mono border rounded-sm ${
                selectedTf === tf
                  ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                  : 'border-[var(--border-color)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              {tf.toUpperCase()}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleTrain}
            disabled={actionBusy !== null}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
          >
            <BrainCircuit className="w-3.5 h-3.5" />
            {actionBusy === 'train' ? 'Training ML...' : 'Train & Calibrate ML'}
          </button>
          <button
            onClick={handleEvaluate}
            disabled={actionBusy !== null}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            {actionBusy === 'evaluate' ? 'Evaluating...' : 'Evaluate Past'}
          </button>
          <button
            onClick={handleGenerate}
            disabled={actionBusy !== null}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[var(--text-primary)] text-[var(--bg-primary)] rounded-sm disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" />
            {actionBusy === 'generate' ? 'Running Ensemble...' : `Run ${selectedTf.toUpperCase()} Prediction`}
          </button>
        </div>
      </div>

      {error && <WarningBanner title="Prediction Engine Error" message={error} />}

      {activePrediction && activePrediction.model_status !== 'calibrated_ml_ensemble' && (
        <WarningBanner
          title="Model Calibration Notice"
          message={`Current output is labeled '${activePrediction.model_status.replace(/_/g, ' ')}'. Run 'Train & Calibrate ML' once sufficient historical bars are synced to produce out-of-sample calibrated probabilities.`}
        />
      )}

      {activePrediction ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Primary Ensemble Output */}
          <Panel
            className="lg:col-span-5"
            title={`Ensemble Forecast — ${activePrediction.timeframe.toUpperCase()}`}
            subtitle={`Status: ${activePrediction.model_status.replace(/_/g, ' ')} • Version: ${activePrediction.model_version}`}
          >
            <div className="space-y-4">
              <div className="flex items-center justify-between border border-[var(--border-color)] bg-[var(--bg-primary)] p-4 rounded-sm">
                <div>
                  <div className="text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                    Ensemble Direction
                  </div>
                  <div className="mt-1.5">
                    <DirectionBadge direction={activePrediction.direction} size="md" />
                  </div>
                </div>
                <div className="text-right font-mono">
                  <div className="text-[10px] uppercase text-[var(--text-secondary)]">
                    Calibrated Confidence
                  </div>
                  <div className="text-2xl font-bold tabular-nums">
                    {activePrediction.confidence_score != null
                      ? `${(activePrediction.confidence_score * 100).toFixed(1)}%`
                      : 'N/A'}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 font-mono text-xs">
                <div className="border border-[var(--border-color)] p-2.5 rounded-sm">
                  <div className="text-[10px] text-[var(--text-secondary)]">BULLISH PROB</div>
                  <div className="text-base font-semibold text-[var(--color-bull)]">
                    {activePrediction.bullish_probability != null
                      ? `${(activePrediction.bullish_probability * 100).toFixed(1)}%`
                      : 'N/A'}
                  </div>
                </div>
                <div className="border border-[var(--border-color)] p-2.5 rounded-sm">
                  <div className="text-[10px] text-[var(--text-secondary)]">NEUTRAL PROB</div>
                  <div className="text-base font-semibold text-[var(--text-secondary)]">
                    {activePrediction.neutral_probability != null
                      ? `${(activePrediction.neutral_probability * 100).toFixed(1)}%`
                      : 'N/A'}
                  </div>
                </div>
                <div className="border border-[var(--border-color)] p-2.5 rounded-sm">
                  <div className="text-[10px] text-[var(--text-secondary)]">BEARISH PROB</div>
                  <div className="text-base font-semibold text-[var(--color-bear)]">
                    {activePrediction.bearish_probability != null
                      ? `${(activePrediction.bearish_probability * 100).toFixed(1)}%`
                      : 'N/A'}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs font-mono border-t border-[var(--border-color)] pt-3">
                <div>
                  <span className="text-[var(--text-secondary)]">Ref Price: </span>
                  <span>{formatNum(activePrediction.reference_price, 2, '$')}</span>
                </div>
                <div>
                  <span className="text-[var(--text-secondary)]">Sample Size: </span>
                  <span>{activePrediction.sample_size}</span>
                </div>
                <div>
                  <span className="text-[var(--text-secondary)]">Issued: </span>
                  <span>{formatUtcDate(activePrediction.created_at, timezone)}</span>
                </div>
                <div>
                  <span className="text-[var(--text-secondary)]">Eval Target: </span>
                  <span>{formatUtcDate(activePrediction.target_eval_time, timezone)}</span>
                </div>
              </div>

              {activePrediction.limitations && (
                <div className="text-[11px] text-[var(--text-secondary)] border border-[var(--border-color)] bg-[var(--bg-primary)] p-2.5 rounded-sm">
                  <span className="font-semibold text-[var(--text-primary)]">Model Limitations: </span>
                  {activePrediction.limitations}
                </div>
              )}
            </div>
          </Panel>

          {/* Specialized Sub-Model Breakdown */}
          <Panel
            className="lg:col-span-7"
            title="Specialized AI Sub-Models & Evidence Matrix"
            subtitle="News AI • Sentiment AI • Institutional AI • Quantitative ML"
          >
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-4">
              {Object.entries(activePrediction.component_outputs || {}).map(([name, val]: [string, any]) => (
                <div key={name} className="border border-[var(--border-color)] bg-[var(--bg-primary)] p-3 rounded-sm">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-[11px] font-semibold uppercase tracking-wider">
                      {name.replace(/_/g, ' ')}
                    </span>
                    <DirectionBadge direction={val?.direction || 'NEUTRAL'} />
                  </div>
                  <div className="text-xs font-mono text-[var(--text-secondary)]">
                    Score: {val?.score != null ? Number(val.score).toFixed(3) : 'N/A'} | Weight:{' '}
                    {val?.weight != null ? `${(Number(val.weight) * 100).toFixed(0)}%` : 'N/A'}
                  </div>
                  {val?.summary && (
                    <p className="text-[11px] text-[var(--text-secondary)] mt-1">{val.summary}</p>
                  )}
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div>
                <h4 className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-bull)] mb-1.5">
                  Supporting Factors
                </h4>
                <ul className="space-y-1 text-[var(--text-secondary)]">
                  {(activePrediction.supporting_factors || []).map((f, i) => (
                    <li key={i}>• {f}</li>
                  ))}
                </ul>
              </div>
              <div>
                <h4 className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-bear)] mb-1.5">
                  Contradicting Factors
                </h4>
                <ul className="space-y-1 text-[var(--text-secondary)]">
                  {(activePrediction.contradicting_factors || []).map((f, i) => (
                    <li key={i}>• {f}</li>
                  ))}
                </ul>
              </div>
              <div>
                <h4 className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-warn)] mb-1.5">
                  Upcoming Event Risks
                </h4>
                <ul className="space-y-1 text-[var(--text-secondary)]">
                  {(activePrediction.upcoming_risks || []).map((f, i) => (
                    <li key={i}>• {f}</li>
                  ))}
                </ul>
              </div>
              <div>
                <h4 className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-primary)] mb-1.5">
                  Invalidation Conditions
                </h4>
                <ul className="space-y-1 text-[var(--text-secondary)]">
                  {(activePrediction.invalidation_conditions || []).map((f, i) => (
                    <li key={i}>• {f}</li>
                  ))}
                </ul>
              </div>
            </div>
          </Panel>
        </div>
      ) : (
        <EmptyState
          title="No Predictions Generated Yet"
          description="Click Run Prediction or Train & Calibrate ML above to generate evidence-based XAUUSD predictions."
          actionLabel="Generate 1H Prediction"
          onAction={handleGenerate}
          loading={loading || actionBusy !== null}
        />
      )}

      {/* Horizon Matrix & Training Diagnostics */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Panel className="lg:col-span-8" title="Multi-Horizon Prediction Ledger" noPadding>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                <tr>
                  <th className="text-left px-3 py-2">Horizon</th>
                  <th className="text-left px-3 py-2">Direction</th>
                  <th className="text-right px-3 py-2">Bull / Bear</th>
                  <th className="text-right px-3 py-2">Confidence</th>
                  <th className="text-left px-3 py-2">Status</th>
                  <th className="text-left px-3 py-2">Issued</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-color)]">
                {predictions.slice(0, 12).map((p) => (
                  <tr key={p.id} className="hover:bg-[var(--bg-elevated)]">
                    <td className="px-3 py-2 font-mono font-semibold">{p.timeframe.toUpperCase()}</td>
                    <td className="px-3 py-2">
                      <DirectionBadge direction={p.direction} />
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      {p.bullish_probability != null ? `${(p.bullish_probability * 100).toFixed(0)}%` : '—'} /{' '}
                      {p.bearish_probability != null ? `${(p.bearish_probability * 100).toFixed(0)}%` : '—'}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      {p.confidence_score != null ? `${(p.confidence_score * 100).toFixed(1)}%` : 'N/A'}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                      {p.model_status}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                      {formatUtcDate(p.created_at, timezone)}
                    </td>
                  </tr>
                ))}
                {predictions.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-3 py-6 text-center text-[var(--text-secondary)]">
                      No prediction history stored yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel className="lg:col-span-4" title="ML Training & Out-of-Sample Diagnostics">
          {trainingSummary && trainingSummary.models ? (
            <div className="space-y-2.5 text-xs">
              <div className="flex justify-between font-mono">
                <span className="text-[var(--text-secondary)]">Walk-Forward Samples:</span>
                <span>{trainingSummary.total_samples}</span>
              </div>
              <div className="flex justify-between font-mono">
                <span className="text-[var(--text-secondary)]">Trained At:</span>
                <span>{formatUtcDate(trainingSummary.trained_at, timezone)}</span>
              </div>
              <div className="border-t border-[var(--border-color)] pt-2 space-y-2">
                {Object.entries(trainingSummary.models).map(([m, stats]: [string, any]) => (
                  <div key={m} className="flex items-center justify-between font-mono text-[11px]">
                    <span className="uppercase">{m}</span>
                    <span>
                      Acc: {(stats.accuracy * 100).toFixed(1)}% | Brier: {stats.brier_score?.toFixed(3) ?? '—'}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="text-xs text-[var(--text-secondary)] space-y-2">
              <p>No trained quantitative ML model metadata loaded.</p>
              <button
                onClick={handleTrain}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 border border-[var(--border-color)] rounded-sm hover:border-[var(--text-primary)]"
              >
                <RefreshCw className="w-3 h-3" /> Train Chronological Models
              </button>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
};
