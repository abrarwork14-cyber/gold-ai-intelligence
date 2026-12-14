const RAW_API_BASE = (import.meta as any).env?.VITE_API_URL
  ? String((import.meta as any).env.VITE_API_URL).replace(/\/+$/, '')
  : '';
const API_BASE = `${RAW_API_BASE}/api`;

export async function apiFetch<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options?.headers || {}),
    },
    ...options,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      // keep status code
    }
    throw new Error(detail);
  }

  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => apiFetch<{ status: string; timestamp: string; independent_mode: boolean }>('/health'),
  getSimpleDashboard: (timeframe = '1h', eventId?: number | null) =>
    apiFetch<any>(
      `/simple-dashboard?timeframe=${encodeURIComponent(timeframe)}${
        eventId != null ? `&event_id=${encodeURIComponent(String(eventId))}` : ''
      }`
    ),
  getLivePulse: (timeframe = '5m') =>
    apiFetch<any>(`/live-pulse?timeframe=${encodeURIComponent(timeframe)}`),
  castPollVote: (vote: 'BUY' | 'SELL' | 'WAIT', timeframe = '1h', voterLabel = 'Trader') =>
    apiFetch<any>('/polls/vote', {
      method: 'POST',
      body: JSON.stringify({ vote, timeframe, voter_label: voterLabel }),
    }),
  submitGroupSignal: (payload: {
    platform: string;
    group_name: string;
    entry_type: 'poll' | 'signal';
    raw_text: string;
    direction?: string;
    buy_pct?: number;
    sell_pct?: number;
  }) =>
    apiFetch<any>('/group-signals', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteGroupSignal: (id: number) =>
    apiFetch<any>(`/group-signals/${id}`, { method: 'DELETE' }),
  addPublicChannel: (username: string) =>
    apiFetch<any>('/public-channels', {
      method: 'POST',
      body: JSON.stringify({ username }),
    }),
  getOverview: () => apiFetch<any>('/overview'),
  getMarketQuotes: () => apiFetch<any>('/market/quotes'),
  getMarketCandles: (symbol: string, timeframe: string, limit = 200) =>
    apiFetch<any>(`/market/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`),
  syncMarket: () => apiFetch<any>('/market/sync', { method: 'POST' }),
  getTechnicalAnalysis: (timeframe = '1h') =>
    apiFetch<any>(`/technical?timeframe=${encodeURIComponent(timeframe)}`),
  getPredictions: (timeframe?: string) =>
    apiFetch<any>(`/predictions${timeframe ? `?timeframe=${encodeURIComponent(timeframe)}` : ''}`),
  generatePrediction: (timeframe = '1h') =>
    apiFetch<any>(`/predictions/generate?timeframe=${encodeURIComponent(timeframe)}`, { method: 'POST' }),
  trainModels: () => apiFetch<any>('/predictions/train', { method: 'POST' }),
  evaluatePredictions: () => apiFetch<any>('/predictions/evaluate', { method: 'POST' }),
  getPerformanceMetrics: () => apiFetch<any>('/performance'),
  getNews: (params?: { category?: string; bias?: string; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.category) q.set('category', params.category);
    if (params?.bias) q.set('bias', params.bias);
    if (params?.limit) q.set('limit', String(params.limit));
    return apiFetch<any>(`/news${q.toString() ? `?${q.toString()}` : ''}`);
  },
  syncNews: () => apiFetch<any>('/news/sync', { method: 'POST' }),
  getCalendar: (impact?: string) =>
    apiFetch<any>(`/calendar${impact ? `?impact=${encodeURIComponent(impact)}` : ''}`),
  syncCalendar: () => apiFetch<any>('/calendar/sync', { method: 'POST' }),
  getEventAnalysis: (eventId: number) => apiFetch<any>(`/calendar/${eventId}/analysis`),
  getInstitutional: () => apiFetch<any>('/institutional'),
  syncInstitutional: () => apiFetch<any>('/institutional/sync', { method: 'POST' }),
  getSentiment: (platform?: string) =>
    apiFetch<any>(`/sentiment${platform ? `?platform=${encodeURIComponent(platform)}` : ''}`),
  syncSentiment: () => apiFetch<any>('/sentiment/sync', { method: 'POST' }),
  getReports: () => apiFetch<any>('/reports'),
  generateReport: (reportType: string) =>
    apiFetch<any>(`/reports/generate?report_type=${encodeURIComponent(reportType)}`, { method: 'POST' }),
  getDataSources: () => apiFetch<any>('/sources'),
  checkDataSources: () => apiFetch<any>('/sources/check', { method: 'POST' }),
  getNotifications: () => apiFetch<any>('/notifications'),
  markNotificationsRead: () => apiFetch<any>('/notifications/read-all', { method: 'POST' }),
  getSettings: () => apiFetch<any>('/settings'),
  updateSettings: (payload: Record<string, unknown>) =>
    apiFetch<any>('/settings', { method: 'PUT', body: JSON.stringify(payload) }),
  syncAll: () => apiFetch<any>('/sync/all', { method: 'POST' }),
};
