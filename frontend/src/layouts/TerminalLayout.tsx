import React, { useState } from 'react';
import {
  Activity,
  BarChart3,
  Bell,
  BrainCircuit,
  CalendarClock,
  Cpu,
  Database,
  FileText,
  Globe,
  History,
  Landmark,
  LayoutDashboard,
  Menu,
  MessageSquare,
  Moon,
  RefreshCw,
  Settings,
  Sun,
  X,
} from 'lucide-react';
import type { NotificationItem, PageId } from '@/types';
import { cn, formatNum, formatUtcDate } from '@/components/TerminalUI';

interface NavItem {
  id: PageId;
  label: string;
  group: string;
  icon: React.ComponentType<{ className?: string }>;
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', label: 'Overview Dashboard', group: 'Core', icon: LayoutDashboard },
  { id: 'prediction', label: 'Gold AI Prediction', group: 'Core', icon: BrainCircuit },
  { id: 'news', label: 'Global News Intelligence', group: 'Intelligence', icon: Globe },
  { id: 'institutional', label: 'Institutional Intelligence', group: 'Intelligence', icon: Landmark },
  { id: 'sentiment', label: 'Social Sentiment', group: 'Intelligence', icon: MessageSquare },
  { id: 'calendar', label: 'Economic Calendar', group: 'Macro & Market', icon: CalendarClock },
  { id: 'market', label: 'Market Intelligence', group: 'Macro & Market', icon: Activity },
  { id: 'technical', label: 'Technical Analysis', group: 'Macro & Market', icon: BarChart3 },
  { id: 'reports', label: 'AI Research Reports', group: 'Research & Audit', icon: FileText },
  { id: 'performance', label: 'Historical Performance', group: 'Research & Audit', icon: History },
  { id: 'sources', label: 'Data Sources', group: 'System', icon: Database },
  { id: 'settings', label: 'Settings', group: 'System', icon: Settings },
];

interface TerminalLayoutProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  theme: 'dark' | 'light';
  onToggleTheme: () => void;
  timezone: string;
  wsConnected: boolean;
  xauPrice?: number | null;
  xauDeltaPct?: number | null;
  syncing: boolean;
  onSyncAll: () => void;
  notifications: NotificationItem[];
  onMarkNotificationsRead: () => void;
  children: React.ReactNode;
}

export const TerminalLayout: React.FC<TerminalLayoutProps> = ({
  activePage,
  onSelectPage,
  theme,
  onToggleTheme,
  timezone,
  wsConnected,
  xauPrice,
  xauDeltaPct,
  syncing,
  onSyncAll,
  notifications,
  onMarkNotificationsRead,
  children,
}) => {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);

  const unreadCount = notifications.filter((n) => !n.is_read).length;
  const activeNav = NAV_ITEMS.find((n) => n.id === activePage);
  const groups = ['Core', 'Intelligence', 'Macro & Market', 'Research & Audit', 'System'];

  const sidebarContent = (
    <div className="flex flex-col h-full">
      <div className="px-4 py-3.5 border-b border-[var(--border-color)] flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-[var(--text-primary)]" />
            <span className="text-xs font-bold tracking-[0.12em] uppercase text-[var(--text-primary)]">
              GOLD AI
            </span>
          </div>
          <div className="text-[10px] tracking-[0.14em] uppercase text-[var(--text-secondary)] mt-0.5">
            INTELLIGENCE TERMINAL
          </div>
        </div>
        <button
          onClick={() => setMobileMenuOpen(false)}
          className="lg:hidden p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          aria-label="Close navigation"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto py-3 px-2 space-y-4">
        {groups.map((grp) => (
          <div key={grp}>
            <div className="px-2.5 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-[var(--text-secondary)]">
              {grp}
            </div>
            <div className="space-y-0.5">
              {NAV_ITEMS.filter((item) => item.group === grp).map((item) => {
                const Icon = item.icon;
                const active = activePage === item.id;
                return (
                  <button
                    key={item.id}
                    onClick={() => {
                      onSelectPage(item.id);
                      setMobileMenuOpen(false);
                    }}
                    className={cn(
                      'w-full flex items-center gap-2.5 px-2.5 py-2 text-xs rounded-sm transition-colors text-left',
                      active
                        ? 'bg-[var(--text-primary)] text-[var(--bg-primary)] font-semibold'
                        : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]'
                    )}
                  >
                    <Icon className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="p-3 border-t border-[var(--border-color)] text-[10px] text-[var(--text-secondary)] space-y-1">
        <div className="flex items-center justify-between">
          <span>EXECUTION</span>
          <span className="font-mono text-[var(--text-primary)]">DISABLED</span>
        </div>
        <div className="flex items-center justify-between">
          <span>ISOLATION</span>
          <span className="font-mono text-[var(--text-primary)]">STANDALONE</span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[var(--bg-primary)] text-[var(--text-primary)] flex">
      {/* Desktop Fixed Sidebar */}
      <aside className="hidden lg:block w-60 shrink-0 border-r border-[var(--border-color)] bg-[var(--bg-sidebar)] fixed inset-y-0 left-0 z-30">
        {sidebarContent}
      </aside>

      {/* Mobile / Tablet Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative w-64 max-w-[80vw] bg-[var(--bg-sidebar)] border-r border-[var(--border-color)] h-full z-10">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 lg:pl-60 flex flex-col min-w-0">
        {/* Top Header */}
        <header className="sticky top-0 z-20 h-13 border-b border-[var(--border-color)] bg-[var(--bg-primary)]/95 backdrop-blur-sm px-4 py-2.5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="lg:hidden p-1.5 border border-[var(--border-color)] rounded-sm text-[var(--text-primary)]"
              aria-label="Open navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="min-w-0">
              <h1 className="text-sm font-semibold tracking-tight text-[var(--text-primary)] truncate">
                {activeNav?.label}
              </h1>
              <div className="text-[10px] font-mono text-[var(--text-secondary)] uppercase tracking-wider hidden sm:block">
                XAUUSD RESEARCH TERMINAL • TZ: {timezone}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {/* Ticker Strip */}
            <div className="hidden md:flex items-center gap-2 px-2.5 py-1 border border-[var(--border-color)] bg-[var(--bg-card)] rounded-sm text-xs font-mono tabular-nums">
              <span className="text-[var(--text-secondary)]">XAUUSD</span>
              <span className="font-semibold text-[var(--text-primary)]">
                {xauPrice !== null && xauPrice !== undefined ? formatNum(xauPrice, 2, '$') : 'UNAVAILABLE'}
              </span>
              {xauDeltaPct !== null && xauDeltaPct !== undefined && (
                <span
                  className={cn(
                    xauDeltaPct >= 0 ? 'text-[var(--color-bull)]' : 'text-[var(--color-bear)]'
                  )}
                >
                  {xauDeltaPct >= 0 ? '+' : ''}
                  {xauDeltaPct.toFixed(2)}%
                </span>
              )}
            </div>

            {/* WebSocket Status */}
            <div
              className="hidden sm:flex items-center gap-1.5 px-2 py-1 border border-[var(--border-color)] rounded-sm text-[10px] font-mono uppercase"
              title="Real-time WebSocket stream status"
            >
              <span
                className={cn(
                  'w-1.5 h-1.5 rounded-full',
                  wsConnected ? 'bg-[var(--color-bull)]' : 'bg-[var(--color-warn)]'
                )}
              />
              <span className="text-[var(--text-secondary)]">{wsConnected ? 'STREAM' : 'POLL'}</span>
            </div>

            {/* Sync Button */}
            <button
              onClick={onSyncAll}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-[var(--text-primary)] transition-colors rounded-sm disabled:opacity-50"
            >
              <RefreshCw className={cn('w-3.5 h-3.5', syncing && 'animate-spin')} />
              <span className="hidden sm:inline">{syncing ? 'Syncing' : 'Sync Data'}</span>
            </button>

            {/* Notifications */}
            <div className="relative">
              <button
                onClick={() => setNotifOpen((v) => !v)}
                className="relative p-1.5 border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-[var(--text-primary)] transition-colors rounded-sm"
                aria-label="Notifications"
              >
                <Bell className="w-4 h-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 px-1 min-w-[14px] h-[14px] text-[9px] font-mono font-bold bg-[var(--color-warn)] text-black rounded-sm flex items-center justify-center">
                    {unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 max-w-[90vw] border border-[var(--border-color)] bg-[var(--bg-card)] shadow-xl rounded-sm z-40">
                  <div className="px-3 py-2 border-b border-[var(--border-color)] flex items-center justify-between">
                    <span className="text-[11px] font-semibold uppercase tracking-wider">
                      Intelligence Alerts ({notifications.length})
                    </span>
                    <button
                      onClick={onMarkNotificationsRead}
                      className="text-[10px] font-mono text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    >
                      MARK READ
                    </button>
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-[var(--border-color)]">
                    {notifications.length === 0 ? (
                      <div className="p-4 text-xs text-[var(--text-secondary)] text-center">
                        No system alerts recorded.
                      </div>
                    ) : (
                      notifications.slice(0, 15).map((n) => (
                        <div key={n.id} className="p-2.5 text-xs space-y-1">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-[var(--text-primary)] truncate">
                              {n.title}
                            </span>
                            <span className="text-[10px] font-mono text-[var(--text-secondary)] shrink-0">
                              {n.severity}
                            </span>
                          </div>
                          <p className="text-[11px] text-[var(--text-secondary)]">{n.message}</p>
                          <div className="text-[10px] font-mono text-[var(--text-secondary)]">
                            {formatUtcDate(n.created_at, timezone)}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Theme Toggle */}
            <button
              onClick={onToggleTheme}
              className="p-1.5 border border-[var(--border-color)] bg-[var(--bg-card)] hover:border-[var(--text-primary)] transition-colors rounded-sm"
              aria-label="Toggle color theme"
              title={`Switch to ${theme === 'dark' ? 'Light' : 'Dark'} Mode`}
            >
              {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </header>

        {/* Page Content */}
        <main className="flex-1 p-4 max-w-[1680px] w-full mx-auto">{children}</main>
      </div>
    </div>
  );
};
