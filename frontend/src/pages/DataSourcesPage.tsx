import React, { useEffect, useState } from 'react';
import { ExternalLink, RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { DataSourceItem } from '@/types';
import {
  DataQualityBadge,
  Panel,
  WarningBanner,
  formatUtcDate,
} from '@/components/TerminalUI';

export const DataSourcesPage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [sources, setSources] = useState<DataSourceItem[]>([]);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSources = async () => {
    setError(null);
    try {
      const res = await api.getDataSources();
      setSources(res.sources || []);
    } catch (err: any) {
      setError(err.message);
    }
  };

  useEffect(() => {
    loadSources();
  }, []);

  const handleHealthCheck = async () => {
    setChecking(true);
    setError(null);
    try {
      const res = await api.checkDataSources();
      setSources(res.sources || []);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="text-xs text-[var(--text-secondary)]">
          API secrets are read exclusively from backend environment variables (`.env`) and never exposed to the browser.
        </div>
        <button
          onClick={handleHealthCheck}
          disabled={checking}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${checking ? 'animate-spin' : ''}`} />
          {checking ? 'Probing Providers...' : 'Run API Health Checks'}
        </button>
      </div>

      {error && <WarningBanner title="Data Source Diagnostics Error" message={error} />}

      <Panel title="Data Source Adapters & Connection Matrix" noPadding>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="border-b border-[var(--border-color)] text-[10px] font-mono uppercase text-[var(--text-secondary)]">
              <tr>
                <th className="text-left px-3 py-2">Source</th>
                <th className="text-left px-3 py-2">Category</th>
                <th className="text-left px-3 py-2">Access Tier</th>
                <th className="text-left px-3 py-2">Status</th>
                <th className="text-left px-3 py-2">Freshness</th>
                <th className="text-left px-3 py-2">Last Success</th>
                <th className="text-left px-3 py-2">Rate Limit & Limitations</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-color)]">
              {sources.map((s) => (
                <tr key={s.source_name} className="hover:bg-[var(--bg-elevated)]">
                  <td className="px-3 py-2 font-medium">
                    <div className="flex items-center gap-1.5">
                      <span>{s.source_name}</span>
                      {s.docs_url && (
                        <a
                          href={s.docs_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                        >
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
                    </div>
                  </td>
                  <td className="px-3 py-2 font-mono uppercase text-[11px] text-[var(--text-secondary)]">
                    {s.category}
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px]">{s.provider_type}</td>
                  <td className="px-3 py-2">
                    <span
                      className={`px-1.5 py-0.5 text-[10px] font-mono border rounded-sm ${
                        s.status === 'HEALTHY'
                          ? 'border-[var(--color-bull)]/50 text-[var(--color-bull)]'
                          : s.status === 'UNAVAILABLE'
                          ? 'border-[var(--color-bear)]/50 text-[var(--color-bear)]'
                          : 'border-[var(--color-warn)]/50 text-[var(--color-warn)]'
                      }`}
                    >
                      {s.status}
                    </span>
                  </td>
                  <td className="px-3 py-2">
                    <DataQualityBadge quality={s.freshness} />
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
                    {formatUtcDate(s.last_success_at, timezone)}
                  </td>
                  <td className="px-3 py-2 text-[11px] text-[var(--text-secondary)] max-w-md">
                    <div>{s.rate_limit_status || 'Standard public quota'}</div>
                    {s.limitations && <div className="opacity-80">{s.limitations}</div>}
                    {s.last_error && (
                      <div className="text-[var(--color-bear)] font-mono mt-0.5">Error: {s.last_error}</div>
                    )}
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
