import React, { useEffect, useRef } from 'react';
import { createChart, ColorType, type UTCTimestamp } from 'lightweight-charts';

export interface SeriesItem {
  name: string;
  color: string;
  data: Array<{ time: number; value: number }>;
}

interface ComparisonChartProps {
  series: SeriesItem[];
  theme: 'dark' | 'light';
  height?: number;
}

export const ComparisonChart: React.FC<ComparisonChartProps> = ({
  series,
  theme,
  height = 220,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const isDark = theme === 'dark';
    const chart = createChart(el, {
      width: el.clientWidth,
      height,
      layout: {
        background: { type: ColorType.Solid, color: isDark ? '#151515' : '#FFFFFF' },
        textColor: isDark ? '#A0A0A0' : '#666666',
        fontFamily: 'JetBrains Mono, Inter, monospace',
        fontSize: 10,
      },
      grid: {
        vertLines: { color: isDark ? '#202020' : '#F0F0F0' },
        horzLines: { color: isDark ? '#202020' : '#F0F0F0' },
      },
      rightPriceScale: { borderColor: isDark ? '#292929' : '#E5E5E5' },
      timeScale: { borderColor: isDark ? '#292929' : '#E5E5E5', timeVisible: true },
    });

    for (const s of series) {
      if (!s.data || s.data.length === 0) continue;
      const line = chart.addLineSeries({
        color: s.color,
        lineWidth: 2,
        title: s.name,
      });
      const sorted = [...s.data].sort((a, b) => a.time - b.time);
      const dedup: Array<{ time: UTCTimestamp; value: number }> = [];
      let prev = -1;
      for (const pt of sorted) {
        if (pt.time > prev && Number.isFinite(pt.value)) {
          dedup.push({ time: pt.time as UTCTimestamp, value: pt.value });
          prev = pt.time;
        }
      }
      line.setData(dedup);
    }

    chart.timeScale().fitContent();

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        chart.applyOptions({ width: Math.floor(entry.contentRect.width) });
      }
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      chart.remove();
    };
  }, [series, theme, height]);

  return (
    <div className="w-full">
      <div className="flex flex-wrap items-center gap-3 mb-2">
        {series.map((s) => (
          <div key={s.name} className="flex items-center gap-1.5 text-[11px] font-mono text-[var(--text-secondary)]">
            <span className="w-2.5 h-0.5 inline-block" style={{ backgroundColor: s.color }} />
            <span>{s.name}</span>
          </div>
        ))}
      </div>
      <div ref={containerRef} className="w-full" style={{ height }} />
    </div>
  );
};
