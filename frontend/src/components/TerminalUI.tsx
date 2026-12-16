import React from 'react';
import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';
import { AlertTriangle, Database, RefreshCw } from 'lucide-react';

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function parseUtcIso(iso: string): Date {
  const s = iso.trim();
  const hasTz = s.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(s);
  return new Date(hasTz ? s : `${s}Z`);
}

export function formatUtcDate(iso: string | null | undefined, tz = 'UTC'): string {
  if (!iso) return '—';
  try {
    const d = parseUtcIso(iso);
    return new Intl.DateTimeFormat('en-GB', {
      timeZone: tz,
      year: 'numeric',
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(d);
  } catch {
    return iso;
  }
}

export function formatNum(val: number | null | undefined, decimals = 2, prefix = '', suffix = ''): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  return `${prefix}${val.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}${suffix}`;
}

export const Panel: React.FC<{
  title?: string;
  subtitle?: string;
  rightSlot?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  noPadding?: boolean;
}> = ({ title, subtitle, rightSlot, children, className, noPadding }) => (
  <section
    className={cn(
      'border border-[var(--border-color)] bg-[var(--bg-card)] rounded-lg shadow-sm overflow-hidden',
      className
    )}
  >
    {(title || rightSlot) && (
      <header className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-[var(--border-color)] bg-[var(--bg-elevated)]/60">
        <div className="min-w-0">
          {title && (
            <h2 className="text-xs font-bold uppercase tracking-[0.08em] text-[var(--text-primary)] truncate">
              {title}
            </h2>
          )}
          {subtitle && (
            <p className="text-[11px] text-[var(--text-secondary)] truncate mt-0.5">{subtitle}</p>
          )}
        </div>
        {rightSlot && <div className="flex items-center gap-2 shrink-0">{rightSlot}</div>}
      </header>
    )}
    <div className={noPadding ? '' : 'p-4'}>{children}</div>
  </section>
);

export const DirectionBadge: React.FC<{ direction: string; size?: 'sm' | 'md' }> = ({
  direction,
  size = 'sm',
}) => {
  const norm = (direction || 'NEUTRAL').toUpperCase();
  const isBull = norm.includes('BULL');
  const isBear = norm.includes('BEAR');
  const isWarn = norm.includes('MIXED') || norm.includes('CONFLICT') || norm.includes('NO_PREDICTION');

  return (
    <span
      className={cn(
        'inline-flex items-center font-mono font-semibold uppercase tracking-wider border rounded-sm',
        size === 'sm' ? 'px-1.5 py-0.5 text-[10px]' : 'px-2.5 py-1 text-xs',
        isBull && 'text-[var(--color-bull)] border-[var(--color-bull)]/40 bg-[var(--color-bull)]/10',
        isBear && 'text-[var(--color-bear)] border-[var(--color-bear)]/40 bg-[var(--color-bear)]/10',
        isWarn && 'text-[var(--color-warn)] border-[var(--color-warn)]/40 bg-[var(--color-warn)]/10',
        !isBull &&
          !isBear &&
          !isWarn &&
          'text-[var(--text-secondary)] border-[var(--border-color)] bg-[var(--bg-elevated)]'
      )}
    >
      {norm.replace(/_/g, ' ')}
    </span>
  );
};

export const DataQualityBadge: React.FC<{ quality: string }> = ({ quality }) => {
  const q = (quality || 'unavailable').toLowerCase();
  const isLive = q === 'live';
  const isUnavailable = q === 'unavailable';
  const isDelayed = q.includes('delayed') || q === 'historical' || q === 'estimated';

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] font-mono uppercase tracking-wider border rounded-sm',
        isLive && 'border-[var(--color-bull)]/40 text-[var(--color-bull)]',
        isDelayed && 'border-[var(--border-color)] text-[var(--text-secondary)]',
        isUnavailable && 'border-[var(--color-warn)]/50 text-[var(--color-warn)]'
      )}
    >
      <span
        className={cn(
          'w-1.5 h-1.5 rounded-full',
          isLive && 'bg-[var(--color-bull)]',
          isDelayed && 'bg-[var(--text-secondary)]',
          isUnavailable && 'bg-[var(--color-warn)]'
        )}
      />
      {q.replace(/_/g, ' ')}
    </span>
  );
};

export const MetricTile: React.FC<{
  label: string;
  value: string;
  delta?: string;
  deltaBias?: 'bull' | 'bear' | 'neutral';
  meta?: string;
  quality?: string;
}> = ({ label, value, delta, deltaBias = 'neutral', meta, quality }) => (
  <div className="border border-[var(--border-color)] bg-[var(--bg-card)] p-3 rounded-sm flex flex-col justify-between gap-1.5">
    <div className="flex items-center justify-between gap-2">
      <span className="text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--text-secondary)]">
        {label}
      </span>
      {quality && <DataQualityBadge quality={quality} />}
    </div>
    <div className="flex items-baseline justify-between gap-2">
      <span className="text-lg font-semibold font-mono tabular-nums tracking-tight text-[var(--text-primary)]">
        {value}
      </span>
      {delta && (
        <span
          className={cn(
            'text-xs font-mono tabular-nums font-medium',
            deltaBias === 'bull' && 'text-[var(--color-bull)]',
            deltaBias === 'bear' && 'text-[var(--color-bear)]',
            deltaBias === 'neutral' && 'text-[var(--text-secondary)]'
          )}
        >
          {delta}
        </span>
      )}
    </div>
    {meta && <div className="text-[11px] text-[var(--text-secondary)] truncate">{meta}</div>}
  </div>
);

export const EmptyState: React.FC<{
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
  loading?: boolean;
}> = ({ title, description, actionLabel, onAction, loading }) => (
  <div className="border border-dashed border-[var(--border-color)] bg-[var(--bg-primary)]/40 p-6 rounded-sm text-center flex flex-col items-center justify-center gap-2">
    <Database className="w-5 h-5 text-[var(--text-secondary)]" />
    <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-primary)]">
      {title}
    </div>
    <p className="text-xs text-[var(--text-secondary)] max-w-md">{description}</p>
    {actionLabel && onAction && (
      <button
        onClick={onAction}
        disabled={loading}
        className="mt-2 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-elevated)] hover:border-[var(--text-primary)] transition-colors rounded-sm disabled:opacity-50"
      >
        <RefreshCw className={cn('w-3.5 h-3.5', loading && 'animate-spin')} />
        {loading ? 'Synchronizing...' : actionLabel}
      </button>
    )}
  </div>
);

export const WarningBanner: React.FC<{ title: string; message: string }> = ({ title, message }) => (
  <div className="flex items-start gap-2.5 border border-[var(--color-warn)]/40 bg-[var(--color-warn)]/5 px-3.5 py-2.5 rounded-sm text-xs">
    <AlertTriangle className="w-4 h-4 text-[var(--color-warn)] shrink-0 mt-0.5" />
    <div>
      <span className="font-semibold text-[var(--text-primary)]">{title}: </span>
      <span className="text-[var(--text-secondary)]">{message}</span>
    </div>
  </div>
);

export const LoadingRows: React.FC<{ rows?: number }> = ({ rows = 4 }) => (
  <div className="space-y-2 animate-pulse">
    {Array.from({ length: rows }).map((_, idx) => (
      <div
        key={idx}
        className="h-8 bg-[var(--bg-elevated)] border border-[var(--border-color)] rounded-sm"
      />
    ))}
  </div>
);
