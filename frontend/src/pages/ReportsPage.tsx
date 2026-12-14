import React, { useEffect, useState } from 'react';
import { ExternalLink, FilePlus2 } from 'lucide-react';
import { api } from '@/services/api';
import type { ResearchReportItem } from '@/types';
import {
  DirectionBadge,
  EmptyState,
  Panel,
  WarningBanner,
  formatUtcDate,
} from '@/components/TerminalUI';

const REPORT_TYPES = [
  { id: 'daily_outlook', label: 'Daily Gold Outlook' },
  { id: 'weekly_outlook', label: 'Weekly Gold Outlook' },
  { id: 'upcoming_news', label: 'Upcoming News Report' },
  { id: 'institutional', label: 'Institutional Positioning Report' },
  { id: 'sentiment', label: 'Social Sentiment Report' },
  { id: 'pre_cpi', label: 'Pre-CPI Analysis' },
  { id: 'pre_nfp', label: 'Pre-NFP Analysis' },
  { id: 'post_fomc', label: 'Post-FOMC Analysis' },
  { id: 'unexpected_impact', label: 'Unexpected News Impact' },
  { id: 'scenario', label: 'Bullish vs Bearish Scenario' },
];

export const ReportsPage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [reports, setReports] = useState<ResearchReportItem[]>([]);
  const [selectedType, setSelectedType] = useState('daily_outlook');
  const [activeReport, setActiveReport] = useState<ResearchReportItem | null>(null);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadReports = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getReports();
      const list = res.reports || [];
      setReports(list);
      if (list.length > 0 && !activeReport) {
        setActiveReport(list[0]);
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadReports();
  }, []);

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    try {
      const res = await api.generateReport(selectedType);
      await loadReports();
      if (res.report) setActiveReport(res.report);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  };

  const sectionOrder = [
    ['executive_summary', '1. Executive Summary'],
    ['market_conditions', '2. Current Gold Market Conditions'],
    ['global_news', '3. Global News Intelligence'],
    ['institutional_positioning', '4. Institutional Positioning'],
    ['social_sentiment', '5. Social Sentiment'],
    ['upcoming_events', '6. Upcoming Economic Events'],
    ['technical_analysis', '7. Technical Analysis'],
    ['bullish_scenario', '8. Bullish Scenario'],
    ['bearish_scenario', '9. Bearish Scenario'],
    ['neutral_scenario', '10. Neutral Scenario'],
    ['important_risks', '11. Important Risks'],
    ['final_assessment', '12. Final AI Assessment'],
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedType}
            onChange={(e) => setSelectedType(e.target.value)}
            className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-xs px-2.5 py-1.5 rounded-sm"
          >
            {REPORT_TYPES.map((rt) => (
              <option key={rt.id} value={rt.id}>
                {rt.label}
              </option>
            ))}
          </select>
          <span className="text-[11px] text-[var(--text-secondary)]">
            Generated strictly from live/cached database records with citations.
          </span>
        </div>

        <button
          onClick={handleGenerate}
          disabled={generating}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-[var(--text-primary)] text-[var(--bg-primary)] rounded-sm disabled:opacity-50"
        >
          <FilePlus2 className="w-3.5 h-3.5" />
          {generating ? 'Synthesizing Report...' : 'Generate Research Report'}
        </button>
      </div>

      {error && <WarningBanner title="Report Generator Error" message={error} />}

      {reports.length > 0 ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <Panel className="lg:col-span-4" title="Archived Research Dossiers" noPadding>
            <div className="divide-y divide-[var(--border-color)] max-h-[680px] overflow-y-auto">
              {reports.map((rep) => (
                <button
                  key={rep.id}
                  onClick={() => setActiveReport(rep)}
                  className={`w-full text-left p-3 hover:bg-[var(--bg-elevated)] transition-colors ${
                    activeReport?.id === rep.id ? 'bg-[var(--bg-elevated)]' : ''
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className="text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                      {rep.report_type.replace(/_/g, ' ')}
                    </span>
                    <DirectionBadge direction={rep.direction_bias} />
                  </div>
                  <div className="text-xs font-semibold text-[var(--text-primary)]">{rep.title}</div>
                  <div className="text-[10px] font-mono text-[var(--text-secondary)] mt-1">
                    {formatUtcDate(rep.created_at, timezone)}
                  </div>
                </button>
              ))}
            </div>
          </Panel>

          <Panel
            className="lg:col-span-8"
            title={activeReport?.title || 'Report Viewer'}
            subtitle={
              activeReport
                ? `Generated ${formatUtcDate(activeReport.created_at, timezone)} • Markdown saved: ${activeReport.markdown_path || 'DB'}`
                : undefined
            }
            rightSlot={activeReport ? <DirectionBadge direction={activeReport.direction_bias} size="md" /> : undefined}
          >
            {activeReport ? (
              <div className="space-y-4">
                {sectionOrder.map(([key, label]) => {
                  const content = activeReport.sections?.[key];
                  return (
                    <div key={key} className="border-b border-[var(--border-color)] pb-3 last:border-b-0">
                      <h3 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--text-primary)] mb-1.5">
                        {label}
                      </h3>
                      {Array.isArray(content) ? (
                        <ul className="space-y-1 text-xs text-[var(--text-secondary)]">
                          {content.map((item, idx) => (
                            <li key={idx}>• {String(item)}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-xs text-[var(--text-secondary)] leading-relaxed whitespace-pre-line">
                          {String(content || 'No data available for this section.')}
                        </p>
                      )}
                    </div>
                  );
                })}

                <div>
                  <h3 className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[var(--text-primary)] mb-2">
                    13. Source References & Timestamps
                  </h3>
                  <div className="space-y-1.5 text-xs">
                    {(activeReport.source_references || []).map((ref, idx) => (
                      <div key={idx} className="flex items-center justify-between gap-2 border border-[var(--border-color)] bg-[var(--bg-primary)] px-2.5 py-1.5 rounded-sm">
                        <div className="truncate">
                          <span className="font-mono text-[10px] text-[var(--text-secondary)] mr-2">
                            [{ref.source}]
                          </span>
                          <span>{ref.title}</span>
                        </div>
                        <div className="flex items-center gap-2 shrink-0 font-mono text-[10px] text-[var(--text-secondary)]">
                          <span>{ref.timestamp ? formatUtcDate(ref.timestamp, timezone) : ''}</span>
                          {ref.url && (
                            <a href={ref.url} target="_blank" rel="noreferrer" className="hover:text-[var(--text-primary)]">
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-xs text-[var(--text-secondary)]">Select a report from the archive.</div>
            )}
          </Panel>
        </div>
      ) : (
        <EmptyState
          title="No Research Reports Generated"
          description="Generate a 13-section institutional Gold research report synthesized from retrieved market, macro, news, institutional, and sentiment data."
          actionLabel="Generate Daily Outlook Report"
          onAction={handleGenerate}
          loading={loading || generating}
        />
      )}
    </div>
  );
};
