import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { EconomicEventItem } from '@/types';
import {
  EmptyState,
  Panel,
  WarningBanner,
  formatUtcDate,
} from '@/components/TerminalUI';

function getCountdown(iso: string): string {
  const diffMs = new Date(iso).getTime() - Date.now();
  if (Number.isNaN(diffMs)) return '—';
  if (diffMs <= 0) return 'RELEASED';
  const hrs = Math.floor(diffMs / 3_600_000);
  const mins = Math.floor((diffMs % 3_600_000) / 60_000);
  if (hrs >= 24) {
    const days = Math.floor(hrs / 24);
    return `T-${days}d ${hrs % 24}h`;
  }
  return `T-${hrs}h ${mins}m`;
}

export const CalendarPage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [events, setEvents] = useState<EconomicEventItem[]>([]);
  const [impactFilter, setImpactFilter] = useState('');
  const [selectedEvent, setSelectedEvent] = useState<EconomicEventItem | null>(null);
  const [analysis, setAnalysis] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCalendar = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getCalendar(impactFilter || undefined);
      setEvents(res.events || []);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCalendar();
  }, [impactFilter]);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await api.syncCalendar();
      await loadCalendar();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSyncing(false);
    }
  };

  const handleInspect = async (ev: EconomicEventItem) => {
    setSelectedEvent(ev);
    try {
      const res = await api.getEventAnalysis(ev.id);
      setAnalysis(res);
    } catch {
      setAnalysis(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="flex items-center gap-2">
          <select
            value={impactFilter}
            onChange={(e) => setImpactFilter(e.target.value)}
            className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-xs px-2.5 py-1.5 rounded-sm"
          >
            <option value="">All Impact Levels</option>
            <option value="HIGH">High Impact Only</option>
            <option value="MEDIUM">Medium Impact</option>
            <option value="LOW">Low Impact</option>
          </select>
          <span className="text-[11px] font-mono text-[var(--text-secondary)]">
            Timezone: {timezone}
          </span>
        </div>

        <button
          onClick={handleSync}
          disabled={syncing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
          {syncing ? 'Syncing Calendar...' : 'Sync Economic Calendar'}
        </button>
      </div>

      {error && <WarningBanner title="Calendar Error" message={error} />}

      {events.length > 0 ? (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <Panel className="xl:col-span-8" title="Macroeconomic Calendar (USD / Global Gold Drivers)" noPadding>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                  <tr>
                    <th className="text-left px-3 py-2">Release Time</th>
                    <th className="text-left px-3 py-2">T-Minus</th>
                    <th className="text-left px-3 py-2">Event</th>
                    <th className="text-left px-3 py-2">Impact</th>
                    <th className="text-right px-3 py-2">Prev</th>
                    <th className="text-right px-3 py-2">Forecast</th>
                    <th className="text-right px-3 py-2">Actual</th>
                    <th className="text-left px-3 py-2">Source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-color)]">
                  {events.map((ev) => (
                    <tr
                      key={ev.id}
                      onClick={() => handleInspect(ev)}
                      className={`cursor-pointer hover:bg-[var(--bg-elevated)] ${
                        selectedEvent?.id === ev.id ? 'bg-[var(--bg-elevated)]' : ''
                      }`}
                    >
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {formatUtcDate(ev.event_time, timezone)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                        {getCountdown(ev.event_time)}
                      </td>
                      <td className="px-3 py-2 font-medium">
                        <span className="font-mono text-[10px] text-[var(--text-secondary)] mr-1.5">
                          [{ev.country}]
                        </span>
                        {ev.title}
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={`text-[10px] font-mono px-1.5 py-0.5 border rounded-sm ${
                            ev.impact_level === 'HIGH'
                              ? 'border-[var(--color-warn)]/60 text-[var(--color-warn)]'
                              : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                          }`}
                        >
                          {ev.impact_level}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right font-mono">{ev.previous_value ?? '—'}</td>
                      <td className="px-3 py-2 text-right font-mono">{ev.forecast_value ?? '—'}</td>
                      <td className="px-3 py-2 text-right font-mono font-semibold">
                        {ev.actual_value ?? '—'}
                      </td>
                      <td className="px-3 py-2 font-mono text-[10px] text-[var(--text-secondary)]">
                        {ev.source}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel
            className="xl:col-span-4"
            title={selectedEvent ? `Scenario Analysis: ${selectedEvent.title}` : 'Pre/Post-News AI Scenario Engine'}
            subtitle="Select an event row to inspect scenarios & invalidations"
          >
            {selectedEvent && analysis ? (
              <div className="space-y-3 text-xs">
                <div className="font-mono text-[11px] text-[var(--text-secondary)]">
                  {formatUtcDate(selectedEvent.event_time, timezone)} • {selectedEvent.country} •{' '}
                  {selectedEvent.impact_level}
                </div>

                {analysis.pre_event_scenarios && (
                  <div className="space-y-2">
                    <div className="border border-[var(--color-bull)]/30 bg-[var(--color-bull)]/5 p-2.5 rounded-sm">
                      <div className="font-semibold text-[var(--color-bull)]">Bullish Gold Scenario</div>
                      <p className="text-[var(--text-secondary)] mt-0.5">
                        {analysis.pre_event_scenarios.bullish_scenario}
                      </p>
                      <div className="text-[10px] font-mono mt-1 text-[var(--text-secondary)]">
                        Invalidation: {analysis.pre_event_scenarios.bullish_invalidation}
                      </div>
                    </div>

                    <div className="border border-[var(--color-bear)]/30 bg-[var(--color-bear)]/5 p-2.5 rounded-sm">
                      <div className="font-semibold text-[var(--color-bear)]">Bearish Gold Scenario</div>
                      <p className="text-[var(--text-secondary)] mt-0.5">
                        {analysis.pre_event_scenarios.bearish_scenario}
                      </p>
                      <div className="text-[10px] font-mono mt-1 text-[var(--text-secondary)]">
                        Invalidation: {analysis.pre_event_scenarios.bearish_invalidation}
                      </div>
                    </div>

                    <div className="border border-[var(--border-color)] p-2.5 rounded-sm">
                      <div className="font-semibold">Neutral / Two-Way Volatility</div>
                      <p className="text-[var(--text-secondary)] mt-0.5">
                        {analysis.pre_event_scenarios.neutral_scenario}
                      </p>
                    </div>
                  </div>
                )}

                {analysis.post_event_analysis && (
                  <div className="border-t border-[var(--border-color)] pt-2 space-y-1">
                    <div className="font-semibold uppercase text-[10px] tracking-wider">
                      Post-Release Surprise Assessment
                    </div>
                    <p className="text-[var(--text-secondary)]">
                      {analysis.post_event_analysis.summary}
                    </p>
                  </div>
                )}

                <div className="text-[11px] text-[var(--text-secondary)] border-t border-[var(--border-color)] pt-2">
                  Note: Economic surprises do not guarantee a linear Gold move; simultaneous releases, Treasury yields, and DXY positioning determine net reaction.
                </div>
              </div>
            ) : (
              <div className="text-xs text-[var(--text-secondary)] py-6 text-center">
                Click any economic event on the left to load Pre-News & Post-News AI scenario trees.
              </div>
            )}
          </Panel>
        </div>
      ) : (
        <EmptyState
          title="No Economic Calendar Events Synced"
          description="Synchronize official macro release schedules (FOMC, CPI, NFP, PCE, GDP, Initial Claims) to enable pre-news & post-news modeling."
          actionLabel="Sync Economic Calendar"
          onAction={handleSync}
          loading={loading || syncing}
        />
      )}
    </div>
  );
};
