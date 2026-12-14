import React, { useEffect, useState } from 'react';
import { ExternalLink, RefreshCw } from 'lucide-react';
import { api } from '@/services/api';
import type { SocialPostItem } from '@/types';
import {
  DirectionBadge,
  EmptyState,
  MetricTile,
  Panel,
  WarningBanner,
  formatUtcDate,
} from '@/components/TerminalUI';

export const SentimentPage: React.FC<{ timezone: string }> = ({ timezone }) => {
  const [posts, setPosts] = useState<SocialPostItem[]>([]);
  const [summary, setSummary] = useState<any>(null);
  const [platform, setPlatform] = useState('');
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getSentiment(platform || undefined);
      setPosts(res.posts || []);
      setSummary(res.summary || null);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [platform]);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await api.syncSentiment();
      await loadData();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm">
        <div className="flex items-center gap-2">
          <select
            value={platform}
            onChange={(e) => setPlatform(e.target.value)}
            className="bg-[var(--bg-primary)] border border-[var(--border-color)] text-xs px-2.5 py-1.5 rounded-sm"
          >
            <option value="">All Permitted Platforms</option>
            <option value="reddit">Reddit (Public Subreddits)</option>
            <option value="tradingview">TradingView Public Ideas</option>
            <option value="youtube">YouTube (API if configured)</option>
            <option value="x">X / Twitter (API if configured)</option>
          </select>
          <span className="text-[11px] text-[var(--text-secondary)]">
            Spam, bots, and duplicate posts filtered. Post volume ≠ institutional positioning.
          </span>
        </div>

        <button
          onClick={handleSync}
          disabled={syncing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] rounded-sm disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${syncing ? 'animate-spin' : ''}`} />
          {syncing ? 'Analyzing Discussions...' : 'Sync Social Sentiment'}
        </button>
      </div>

      {error && <WarningBanner title="Sentiment Engine Error" message={error} />}

      {summary && summary.total_posts > 0 ? (
        <>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <MetricTile label="Analyzed Posts" value={String(summary.total_posts)} meta={`Filtered spam: ${summary.filtered_spam_count ?? 0}`} />
            <MetricTile label="Bullish %" value={`${(summary.bullish_pct ?? 0).toFixed(1)}%`} deltaBias="bull" />
            <MetricTile label="Bearish %" value={`${(summary.bearish_pct ?? 0).toFixed(1)}%`} deltaBias="bear" />
            <MetricTile label="Neutral %" value={`${(summary.neutral_pct ?? 0).toFixed(1)}%`} />
            <MetricTile
              label="Crowd Condition"
              value={summary.crowd_state || 'BALANCED'}
              meta={`Retail bias: ${summary.retail_bias || 'NEUTRAL'}`}
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <Panel title="Top Bullish Narratives">
              <ul className="space-y-1.5 text-xs text-[var(--text-secondary)]">
                {(summary.top_bullish_arguments || []).map((arg: string, i: number) => (
                  <li key={i} className="border-b border-[var(--border-color)] last:border-b-0 pb-1.5 last:pb-0">
                    • {arg}
                  </li>
                ))}
                {(!summary.top_bullish_arguments || summary.top_bullish_arguments.length === 0) && (
                  <li>No dominant bullish narratives extracted.</li>
                )}
              </ul>
            </Panel>

            <Panel title="Top Bearish Narratives">
              <ul className="space-y-1.5 text-xs text-[var(--text-secondary)]">
                {(summary.top_bearish_arguments || []).map((arg: string, i: number) => (
                  <li key={i} className="border-b border-[var(--border-color)] last:border-b-0 pb-1.5 last:pb-0">
                    • {arg}
                  </li>
                ))}
                {(!summary.top_bearish_arguments || summary.top_bearish_arguments.length === 0) && (
                  <li>No dominant bearish narratives extracted.</li>
                )}
              </ul>
            </Panel>

            <Panel title="Platform Breakdown & Emotion Flags">
              <div className="space-y-2 text-xs">
                {Object.entries(summary.platform_breakdown || {}).map(([plat, stats]: [string, any]) => (
                  <div key={plat} className="flex items-center justify-between font-mono">
                    <span className="uppercase">{plat}</span>
                    <span>
                      {stats.count} posts • Bull {(stats.bullish_pct ?? 0).toFixed(0)}% / Bear{' '}
                      {(stats.bearish_pct ?? 0).toFixed(0)}%
                    </span>
                  </div>
                ))}
                <div className="pt-2 border-t border-[var(--border-color)]">
                  <div className="text-[10px] font-mono uppercase text-[var(--text-secondary)] mb-1">
                    Active Emotion / Regime Signals
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(summary.dominant_topics || []).map((t: string) => (
                      <span
                        key={t}
                        className="px-1.5 py-0.5 text-[10px] font-mono border border-[var(--border-color)] rounded-sm"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </Panel>
          </div>

          <Panel title="Analyzed Public Discussions" noPadding>
            <div className="divide-y divide-[var(--border-color)]">
              {posts.slice(0, 40).map((p) => (
                <div key={p.id} className="p-3 text-xs flex flex-col md:flex-row justify-between gap-2">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono text-[var(--text-secondary)]">
                      <span className="uppercase px-1.5 py-0.5 border border-[var(--border-color)] rounded-sm text-[var(--text-primary)]">
                        {p.platform}
                      </span>
                      <span>{p.author || 'anonymous'}</span>
                      <span>({p.author_type})</span>
                      <span>{formatUtcDate(p.published_at, timezone)}</span>
                      {p.emotion_flags.map((f) => (
                        <span key={f} className="px-1 py-0.5 border border-[var(--color-warn)]/40 text-[var(--color-warn)] rounded-sm uppercase">
                          {f}
                        </span>
                      ))}
                    </div>
                    <a
                      href={p.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-[var(--text-primary)] hover:underline inline-flex items-center gap-1"
                    >
                      <span>{p.title || p.content.slice(0, 140)}</span>
                      <ExternalLink className="w-3 h-3 shrink-0 text-[var(--text-secondary)]" />
                    </a>
                    {p.title && p.content && (
                      <p className="text-[11px] text-[var(--text-secondary)] line-clamp-2">{p.content}</p>
                    )}
                  </div>
                  <div className="shrink-0 flex md:flex-col items-end justify-between gap-1 font-mono">
                    <DirectionBadge direction={p.classification} />
                    <span className="text-[10px] text-[var(--text-secondary)]">
                      Score: {p.sentiment_score.toFixed(2)} • Eng: {p.engagement_score}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </>
      ) : (
        <EmptyState
          title="No Social Sentiment Data Collected"
          description="Sync permitted public financial forums (e.g. Reddit public JSON feeds) to extract retail & analyst narratives."
          actionLabel="Sync Social Sentiment"
          onAction={handleSync}
          loading={loading || syncing}
        />
      )}
    </div>
  );
};
