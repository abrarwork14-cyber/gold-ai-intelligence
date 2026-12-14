import React, { useEffect, useRef } from 'react';
import {
  createChart,
  ColorType,
  CrosshairMode,
  type IChartApi,
  type UTCTimestamp,
} from 'lightweight-charts';
import type { CandlePoint } from '@/types';

interface PriceChartProps {
  candles: CandlePoint[];
  theme: 'dark' | 'light';
  height?: number;
  levels?: Array<{ price: number; label: string; color?: string }>;
  chartType?: 'candlestick' | 'line';
}

export const PriceChart: React.FC<PriceChartProps> = ({
  candles,
  theme,
  height = 360,
  levels = [],
  chartType = 'candlestick',
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const isDark = theme === 'dark';
    const bgColor = isDark ? '#151515' : '#FFFFFF';
    const textColor = isDark ? '#A0A0A0' : '#666666';
    const gridColor = isDark ? '#222222' : '#EFEFEF';
    const borderColor = isDark ? '#292929' : '#E5E5E5';

    const chart = createChart(el, {
      width: el.clientWidth,
      height,
      layout: {
        background: { type: ColorType.Solid, color: bgColor },
        textColor,
        fontFamily: 'JetBrains Mono, Inter, monospace',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: gridColor },
        horzLines: { color: gridColor },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
      },
      rightPriceScale: {
        borderColor,
      },
      timeScale: {
        borderColor,
        timeVisible: true,
        secondsVisible: false,
      },
    });
    chartRef.current = chart;

    const sorted = [...candles]
      .filter((c) => c.time && Number.isFinite(c.close))
      .sort((a, b) => a.time - b.time);

    // Deduplicate timestamps
    const dedup: CandlePoint[] = [];
    let lastTs = -1;
    for (const c of sorted) {
      if (c.time > lastTs) {
        dedup.push(c);
        lastTs = c.time;
      }
    }

    if (chartType === 'candlestick') {
      const series = chart.addCandlestickSeries({
        upColor: '#16A34A',
        downColor: '#DC2626',
        borderUpColor: '#16A34A',
        borderDownColor: '#DC2626',
        wickUpColor: '#16A34A',
        wickDownColor: '#DC2626',
      });
      series.setData(
        dedup.map((c) => ({
          time: c.time as UTCTimestamp,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
        }))
      );

      for (const lvl of levels) {
        if (Number.isFinite(lvl.price)) {
          series.createPriceLine({
            price: lvl.price,
            color: lvl.color || (isDark ? '#A0A0A0' : '#666666'),
            lineWidth: 1,
            lineStyle: 2,
            axisLabelVisible: true,
            title: lvl.label,
          });
        }
      }
    } else {
      const series = chart.addLineSeries({
        color: isDark ? '#FFFFFF' : '#111111',
        lineWidth: 2,
      });
      series.setData(
        dedup.map((c) => ({
          time: c.time as UTCTimestamp,
          value: c.close,
        }))
      );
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
      chartRef.current = null;
    };
  }, [candles, theme, height, levels, chartType]);

  return <div ref={containerRef} className="w-full" style={{ height }} />;
};
