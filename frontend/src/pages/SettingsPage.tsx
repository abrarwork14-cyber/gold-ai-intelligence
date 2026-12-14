import React, { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import { api } from '@/services/api';
import { Panel, WarningBanner } from '@/components/TerminalUI';

const TIMEZONES = [
  'UTC',
  'America/New_York',
  'Europe/London',
  'Europe/Zurich',
  'Asia/Dubai',
  'Asia/Singapore',
  'Asia/Tokyo',
  'Asia/Karachi',
];

export const SettingsPage: React.FC<{
  theme: 'dark' | 'light';
  onSetTheme: (t: 'dark' | 'light') => void;
  timezone: string;
  onSetTimezone: (tz: string) => void;
}> = ({ theme, onSetTheme, timezone, onSetTimezone }) => {
  const [alertsEnabled, setAlertsEnabled] = useState(true);
  const [telegramEnabled, setTelegramEnabled] = useState(false);
  const [emailEnabled, setEmailEnabled] = useState(false);
  const [highImpactMinutesBefore, setHighImpactMinutesBefore] = useState(60);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getSettings()
      .then((res) => {
        if (res.timezone) onSetTimezone(res.timezone);
        if (res.alerts_enabled !== undefined) setAlertsEnabled(res.alerts_enabled);
        if (res.telegram_enabled !== undefined) setTelegramEnabled(res.telegram_enabled);
        if (res.email_enabled !== undefined) setEmailEnabled(res.email_enabled);
        if (res.high_impact_minutes_before !== undefined) {
          setHighImpactMinutesBefore(res.high_impact_minutes_before);
        }
      })
      .catch(() => {});
  }, []);

  const handleSave = async () => {
    setError(null);
    setSavedNotice(null);
    try {
      await api.updateSettings({
        timezone,
        theme,
        alerts_enabled: alertsEnabled,
        telegram_enabled: telegramEnabled,
        email_enabled: emailEnabled,
        high_impact_minutes_before: highImpactMinutesBefore,
      });
      setSavedNotice('Settings saved to database.');
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div className="space-y-4 max-w-4xl">
      {error && <WarningBanner title="Settings Error" message={error} />}
      {savedNotice && (
        <div className="border border-[var(--color-bull)]/40 bg-[var(--color-bull)]/5 px-3.5 py-2 text-xs text-[var(--color-bull)] rounded-sm">
          {savedNotice}
        </div>
      )}

      <Panel title="Terminal Display & Regional Preferences">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div>
            <label className="block text-[10px] font-mono uppercase text-[var(--text-secondary)] mb-1.5">
              Display Timezone (Storage remains UTC)
            </label>
            <select
              value={timezone}
              onChange={(e) => onSetTimezone(e.target.value)}
              className="w-full bg-[var(--bg-primary)] border border-[var(--border-color)] px-2.5 py-2 rounded-sm font-mono"
            >
              {TIMEZONES.map((tz) => (
                <option key={tz} value={tz}>
                  {tz}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-mono uppercase text-[var(--text-secondary)] mb-1.5">
              Interface Color Theme
            </label>
            <div className="flex gap-2">
              <button
                onClick={() => onSetTheme('dark')}
                className={`flex-1 py-2 border rounded-sm font-mono ${
                  theme === 'dark'
                    ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                    : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                }`}
              >
                DARK MODE (#080808)
              </button>
              <button
                onClick={() => onSetTheme('light')}
                className={`flex-1 py-2 border rounded-sm font-mono ${
                  theme === 'light'
                    ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] border-[var(--text-primary)] font-semibold'
                    : 'border-[var(--border-color)] text-[var(--text-secondary)]'
                }`}
              >
                LIGHT MODE (#FFFFFF)
              </button>
            </div>
          </div>
        </div>
      </Panel>

      <Panel title="Alert & Notification Channels">
        <div className="space-y-3 text-xs">
          <label className="flex items-center justify-between border border-[var(--border-color)] p-2.5 rounded-sm">
            <span>Dashboard Intelligence Notifications (Bias changes, conflicts, invalidations)</span>
            <input
              type="checkbox"
              checked={alertsEnabled}
              onChange={(e) => setAlertsEnabled(e.target.checked)}
            />
          </label>
          <label className="flex items-center justify-between border border-[var(--border-color)] p-2.5 rounded-sm">
            <span>Telegram Bot Forwarding (Requires TELEGRAM_BOT_TOKEN & CHAT_ID in .env)</span>
            <input
              type="checkbox"
              checked={telegramEnabled}
              onChange={(e) => setTelegramEnabled(e.target.checked)}
            />
          </label>
          <label className="flex items-center justify-between border border-[var(--border-color)] p-2.5 rounded-sm">
            <span>SMTP Email Alerts (Requires SMTP credentials in .env)</span>
            <input
              type="checkbox"
              checked={emailEnabled}
              onChange={(e) => setEmailEnabled(e.target.checked)}
            />
          </label>

          <div className="flex items-center justify-between border border-[var(--border-color)] p-2.5 rounded-sm">
            <span>High-Impact Event Pre-Alert Lead Time (Minutes)</span>
            <input
              type="number"
              min={5}
              max={240}
              value={highImpactMinutesBefore}
              onChange={(e) => setHighImpactMinutesBefore(Number(e.target.value))}
              className="w-20 bg-[var(--bg-primary)] border border-[var(--border-color)] px-2 py-1 rounded-sm font-mono text-right"
            />
          </div>
        </div>
      </Panel>

      <Panel title="System Isolation & Security Verification">
        <div className="text-xs text-[var(--text-secondary)] space-y-1">
          <p>• Broker / MT5 Order Execution: <strong className="text-[var(--text-primary)]">COMPLETELY DISABLED</strong></p>
          <p>• External Trading Bot Dependencies: <strong className="text-[var(--text-primary)]">NONE (Standalone SQLite/PostgreSQL)</strong></p>
          <p>• API Credentials: Managed solely via server-side environment variables (`.env`).</p>
        </div>
      </Panel>

      <button
        onClick={handleSave}
        className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-[var(--text-primary)] text-[var(--bg-primary)] rounded-sm"
      >
        <Save className="w-3.5 h-3.5" />
        Save Preferences
      </button>
    </div>
  );
};
