import React, { useEffect, useState } from 'react';
import { ExternalLink, RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { NewsItem } from '@/types';
import {
  DirectionBadge,
  EmptyState,
  Panel,
  WarningBanner,
  formatUtcDate,
} from '@/components/TerminalUI';

export const NewsPage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [articles, setArticles] = useState<NewsItem[]>([]);
  const [biasFilter, setBiasFilter] = useState<string>('');
  const [categoryFilter, setCategoryFilter] = useState<string>('');
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadNews = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getNews({
        bias: biasFilter || undefined,
        category: categoryFilter || undefined,
        limit: 100,
      });
      setArticles(res.articles || []);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadNews();
  }, [biasFilter, categoryFilter]);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await api.syncNews();
      await loadNews();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSyncing(false);
    }
  };

  const conflictingCount = articles.filter((a) => a.is_conflicting).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={biasFilter}
            onChange={(e) => setBiasFilter(e.target.value)}
            className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-xs px-2.5 py-1.5 rounded-sm"
          >
            <option value="">All Gold Biases</option>
            <option value="BULLISH_GOLD">Bullish Gold</option>
            <option value="BEARISH_GOLD">Bearish Gold</option>
            <option value="NEUTRAL">Neutral</option>
            <option value="MIXED">Mixed</option>
          </select>

          <select
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-xs px-2.5 py-1.5 rounded-sm"
          >
            <option value="">All Categories</option>
            <option value="central_bank">Central Banks / Fed</option>
            <option value="inflation">Inflation / Macro</option>
            <option value="geopolitics">Geopolitics</option>
            <option value="commodities">Commodities / Gold</option>
            <option value="markets">Markets / USD</option>
          </select>
        </div>

        <button
          onClick={handleSync}
          disabled={syncing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
          {syncing ? 'Collecting Feeds...' : 'Sync News Feeds'}
        </button>
      </div>

      {conflictingCount > 0 && (
        <WarningBanner
          title="Conflicting Reports Detected"
          message={`${conflictingCount} recent articles contain conflicting directional implications across sources. Review claim types before weighting.`}
        />
      )}

      {error && <WarningBanner title="News Engine Error" message={error} />}

      {articles.length > 0 ? (
        <div className="space-y-2.5">
          {articles.map((art) => (
            <Panel key={art.id}>
              <div className="flex flex-col md:flex-row md:items-start justify-between gap-3">
                <div className="space-y-1.5 min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono uppercase">
                    <span className="px-1.5 py-0.5 border border-[var(--border-color)] rounded-sm text-[var(--text-primary)]">
                      {art.source}
                    </span>
                    <span className="text-[var(--text-secondary)]">{art.category}</span>
                    <span className="px-1.5 py-0.5 border border-[var(--border-color)] rounded-sm text-[var(--text-secondary)]">
                      {art.claim_type.replace(/_/g, ' ')}
                    </span>
                    <span className="text-[var(--text-secondary)]">
                      {formatUtcDate(art.published_at, timezone)}
                    </span>
                    {art.is_conflicting && (
                      <span className="px-1.5 py-0.5 border border-[var(--color-warn)]/50 text-[var(--color-warn)] rounded-sm">
                        CONFLICTING
                      </span>
                    )}
                    {art.duplicate_group_id && (
                      <span className="px-1.5 py-0.5 border border-[var(--border-color)] text-[var(--text-secondary)] rounded-sm">
                        MULTI-SOURCE CLUSTER
                      </span>
                    )}
                  </div>

                  <a
                    href={art.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sm font-semibold text-[var(--text-primary)] hover:underline inline-flex items-center gap-1.5"
                  >
                    <span>{art.headline}</span>
                    <ExternalLink className="w-3.5 h-3.5 shrink-0 text-[var(--text-secondary)]" />
                  </a>

                  {art.summary && (
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{art.summary}</p>
                  )}

                  <div className="text-xs bg-[var(--bg-primary)] border border-[var(--border-color)] p-2 rounded-sm">
                    <span className="font-mono text-[10px] uppercase text-[var(--text-secondary)] mr-1.5">
                      AI Rationale:
                    </span>
                    <span>{art.rationale}</span>
                  </div>
                </div>

                <div className="md:w-48 shrink-0 flex md:flex-col items-end justify-between gap-2 border-t md:border-t-0 md:border-l border-[var(--border-color)] pt-2 md:pt-0 md:pl-3">
                  <div className="text-right space-y-1">
                    <div className="text-[10px] font-mono uppercase text-[var(--text-secondary)]">
                      Gold Impact
                    </div>
                    <DirectionBadge direction={art.gold_bias} />
                  </div>
                  <div className="text-right font-mono text-[11px] text-[var(--text-secondary)]">
                    <div>USD: {art.usd_impact}</div>
                    <div>Score: {art.sentiment_score.toFixed(2)}</div>
                    <div>Imp: {art.importance_level}</div>
                  </div>
                </div>
              </div>
            </Panel>
          ))}
        </div>
      ) : (
        <EmptyState
          title="No News Articles Indexed"
          description="Synchronize public financial RSS & official feeds (Federal Reserve, BLS, Reuters/MarketWatch/Investing/FXStreet public feeds) to classify Gold impact."
          actionLabel="Sync News Feeds"
          onAction={handleSync}
          loading={loading || syncing}
        />
      )}
    </div>
  );
};
