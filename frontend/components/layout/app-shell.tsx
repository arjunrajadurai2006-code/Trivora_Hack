'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Portal as TooltipPortal } from '@radix-ui/react-tooltip';
import {
  Activity,
  Bell,
  BrainCircuit,
  CalendarClock,
  ClipboardCheck,
  FolderKanban,
  HelpCircle,
  LayoutDashboard,
  Library,
  LogOut,
  Menu,
  Network,
  PanelLeftClose,
  Settings,
  ShieldCheck,
  Sparkles,
  User as UserIcon,
  X,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { useAuth } from '@/components/providers/auth-provider';
import { getInitials, ROLE_META, type AppRole } from '@/lib/auth/rbac';

interface NavItem {
  href: string;
  label: string;
  icon: React.ElementType;
  roles: AppRole[];
}

const navItems: NavItem[] = [
  { href: '/', label: 'Overview', icon: LayoutDashboard, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/projects', label: 'Projects & Teams', icon: FolderKanban, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/submissions', label: 'Submissions & Reviews', icon: ClipboardCheck, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/library', label: 'Knowledge Library', icon: Library, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/assistant', label: 'AI Knowledge Assistant', icon: Sparkles, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/discovery', label: 'Forgotten Knowledge', icon: HelpCircle, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/graph', label: 'Knowledge Graph', icon: Network, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/timeline', label: 'Timeline', icon: CalendarClock, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
  { href: '/insights', label: 'Insights & Analytics', icon: Activity, roles: ['ADMIN', 'MANAGER'] },
  { href: '/admin', label: 'Admin & Audit', icon: ShieldCheck, roles: ['ADMIN'] },
  { href: '/settings', label: 'Settings', icon: Settings, roles: ['ADMIN', 'MANAGER', 'EMPLOYEE'] },
];

const PUBLIC_SHELL_EXCLUDED = ['/login', '/forgot-password', '/reset-password'];

function NavLinks({
  role,
  collapsed = false,
  onNavigate,
}: {
  role: AppRole | null;
  collapsed?: boolean;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const visibleItems = useMemo(() => {
    if (!role) return navItems.filter((item) => item.roles.includes('EMPLOYEE'));
    return navItems.filter((item) => item.roles.includes(role));
  }, [role]);

  return (
    <nav
      aria-label="Primary navigation"
      className={cn('flex flex-col gap-1', collapsed ? 'px-2.5' : 'px-3')}
    >
      {visibleItems.map(({ href, label, icon: Icon }) => {
        const active =
          href === '/' ? pathname === '/' : pathname.startsWith(href);

        const linkEl = (
          <Link
            key={href}
            href={href}
            onClick={onNavigate}
            aria-label={collapsed ? label : undefined}
            aria-current={active ? 'page' : undefined}
            className={cn(
              'flex h-9 items-center rounded-xl text-sm transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus-ring)]',
              collapsed ? 'justify-center px-0' : 'gap-3 px-3',
              active
                ? 'border border-[rgba(183,138,232,0.34)] bg-[linear-gradient(90deg,rgba(140,55,182,0.24)_0%,rgba(98,59,190,0.08)_100%)] text-[#F4F3FF] font-medium shadow-[0_0_18px_rgba(140,55,182,0.16)]'
                : 'border border-transparent text-[#A8B4D6] hover:bg-[rgba(255,255,255,0.045)] hover:text-[#F4F3FF]'
            )}
          >
            <Icon
              className={cn(
                'h-4 w-4 shrink-0 transition-colors',
                active ? 'text-[#B78AE8]' : 'text-[#7885A8]'
              )}
            />
            {!collapsed && <span className="truncate">{label}</span>}
          </Link>
        );

        if (collapsed) {
          return (
            <Tooltip key={href} delayDuration={120}>
              <TooltipTrigger asChild>{linkEl}</TooltipTrigger>
              <TooltipPortal>
                <TooltipContent
                  side="right"
                  sideOffset={10}
                  className="glass-modal border-[rgba(183,138,232,0.3)] px-2.5 py-1 text-xs font-medium text-[#F4F3FF]"
                >
                  {label}
                </TooltipContent>
              </TooltipPortal>
            </Tooltip>
          );
        }

        return linkEl;
      })}
    </nav>
  );
}

function Brand({ collapsed = false }: { collapsed?: boolean }) {
  return (
    <div
      className={cn(
        'flex h-14 shrink-0 items-center border-b border-[rgba(201,200,221,0.12)]',
        collapsed ? 'justify-center px-2' : 'gap-3 px-4'
      )}
    >
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[rgba(183,138,232,0.32)] bg-[linear-gradient(135deg,rgba(140,55,182,0.24),rgba(98,59,190,0.12))] shadow-[0_0_16px_rgba(140,55,182,0.18)]">
        <BrainCircuit className="h-5 w-5 text-[#B78AE8]" />
      </div>
      {!collapsed && (
        <div className="min-w-0 overflow-hidden leading-tight">
          <p className="truncate text-[13px] font-semibold tracking-[0.12em] text-foreground">
            ECHO INTELLIGENCE
          </p>
          <p className="truncate text-[11px] text-muted-foreground">
            Your Organization Never Forgets.
          </p>
        </div>
      )}
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [pinnedOpen, setPinnedOpen] = useState(false);
  const [hoveredOpen, setHoveredOpen] = useState(false);
  const hoverCloseTimerRef = useRef<number | null>(null);
  const [notifications, setNotifications] = useState<
    { id: string; title: string; message: string; is_read: boolean; created_at: string }[]
  >([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const pathname = usePathname();
  const { user, loading, signOut } = useAuth();

  const desktopExpanded = pinnedOpen || hoveredOpen;

  const clearHoverTimer = useCallback(() => {
    if (hoverCloseTimerRef.current !== null) {
      window.clearTimeout(hoverCloseTimerRef.current);
      hoverCloseTimerRef.current = null;
    }
  }, []);

  const handleSidebarPointerEnter = useCallback(() => {
    clearHoverTimer();
    setHoveredOpen(true);
  }, [clearHoverTimer]);

  const handleSidebarPointerLeave = useCallback(() => {
    clearHoverTimer();
    hoverCloseTimerRef.current = window.setTimeout(() => {
      setHoveredOpen(false);
    }, 90);
  }, [clearHoverTimer]);

  const handleToggleDesktopSidebar = useCallback(() => {
    clearHoverTimer();
    if (pinnedOpen) {
      setPinnedOpen(false);
      setHoveredOpen(false);
    } else {
      setPinnedOpen(true);
    }
  }, [clearHoverTimer, pinnedOpen]);

  useEffect(() => {
    return () => {
      clearHoverTimer();
    };
  }, [clearHoverTimer]);

  useEffect(() => {
    if (!user) return;
    let active = true;
    fetch('/api/notifications', { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (active && d) {
          setNotifications(d.notifications ?? []);
          setUnreadCount(d.unreadCount ?? 0);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [user, pathname]);

  const markAllNotificationsRead = async () => {
    await fetch('/api/notifications', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ markAll: true }),
    }).catch(() => {});
    setUnreadCount(0);
    setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
  };

  if (PUBLIC_SHELL_EXCLUDED.includes(pathname)) {
    return <>{children}</>;
  }

  const roleMeta = user ? ROLE_META[user.role] : null;
  const initials = user ? getInitials(user.fullName, user.email) : '··';

  return (
    <TooltipProvider delayDuration={120}>
      <div className="flex min-h-screen">
        {/* Desktop collapsible navigation rail / sidebar */}
        <aside
          id="desktop-sidebar-nav"
          aria-label="Workspace sidebar"
          onMouseEnter={handleSidebarPointerEnter}
          onMouseLeave={handleSidebarPointerLeave}
          className={cn(
            'fixed inset-y-0 left-0 z-30 hidden flex-col glass-sidebar transition-[width] duration-200 ease-out lg:flex',
            desktopExpanded ? 'w-64' : 'w-16'
          )}
        >
          <Brand collapsed={!desktopExpanded} />

          <div className="flex-1 overflow-y-auto py-3 scrollbar-slim">
            <NavLinks role={user?.role ?? null} collapsed={!desktopExpanded} />
          </div>

          <div className={cn('mt-auto border-t border-[rgba(201,200,221,0.10)]', desktopExpanded ? 'p-3.5' : 'p-2.5')}>
            {desktopExpanded ? (
              <div className="glass-subtle rounded-xl p-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="truncate text-xs font-medium text-foreground">
                    {user ? roleMeta?.label : 'Session'}
                  </p>
                  {user && roleMeta ? (
                    <Badge variant="outline" className={cn('text-[10px]', roleMeta.badgeClass)}>
                      {user.role}
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="text-[10px] border-border text-muted-foreground">
                      {loading ? 'Checking…' : 'Guest'}
                    </Badge>
                  )}
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-muted-foreground">
                  {user
                    ? `${user.organizationName}${user.isDemo ? ' (Isolated Demo)' : ''} · ${
                        user.role === 'ADMIN'
                          ? 'Org-wide access'
                          : `${user.projectIds.length} assigned project${user.projectIds.length === 1 ? '' : 's'}`
                      }`
                    : 'Supabase Auth & RBAC active.'}
                </p>
              </div>
            ) : (
              <Tooltip delayDuration={120}>
                <TooltipTrigger asChild>
                  <div
                    className="glass-subtle flex h-9 w-full items-center justify-center rounded-xl text-[#B78AE8]"
                    aria-label={user ? `${roleMeta?.label} session` : 'Session status'}
                  >
                    <ShieldCheck className="h-4 w-4" />
                  </div>
                </TooltipTrigger>
                <TooltipPortal>
                  <TooltipContent
                    side="right"
                    sideOffset={10}
                    className="glass-modal border-[rgba(183,138,232,0.3)] px-2.5 py-1.5 text-xs text-[#F4F3FF]"
                  >
                    {user
                      ? `${roleMeta?.label} (${user.role}) · ${user.organizationName}`
                      : 'Supabase Auth & RBAC active'}
                  </TooltipContent>
                </TooltipPortal>
              </Tooltip>
            )}
          </div>
        </aside>

        {/* Mobile sidebar drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div
              className="absolute inset-0 bg-background/80 backdrop-blur-sm"
              onClick={() => setMobileOpen(false)}
            />
            <aside
              aria-label="Mobile navigation drawer"
              className="absolute inset-y-0 left-0 flex w-72 flex-col glass-sidebar"
            >
              <div className="flex items-center justify-between border-b border-[rgba(201,200,221,0.12)] pr-2">
                <div className="flex-1 [&>div]:border-b-0">
                  <Brand />
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setMobileOpen(false)}
                  aria-label="Close navigation"
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
              <div className="flex-1 overflow-y-auto py-3 scrollbar-slim">
                <NavLinks
                  role={user?.role ?? null}
                  collapsed={false}
                  onNavigate={() => setMobileOpen(false)}
                />
              </div>
            </aside>
          </div>
        )}

        <div
          className={cn(
            'flex min-w-0 flex-1 flex-col transition-[padding] duration-200 ease-out',
            desktopExpanded ? 'lg:pl-64' : 'lg:pl-16'
          )}
        >
          {/* Topbar */}
          <header className="sticky top-0 z-20 flex h-14 items-center gap-3 glass-navbar px-4 lg:px-7">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </Button>

            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="hidden h-8 w-8 rounded-lg border border-[rgba(201,200,221,0.16)] bg-[rgba(25,30,65,0.42)] text-[#A8B4D6] hover:border-[rgba(140,55,182,0.5)] hover:text-[#F4F3FF] lg:inline-flex"
              onClick={handleToggleDesktopSidebar}
              aria-label={pinnedOpen ? 'Collapse navigation sidebar' : 'Expand navigation sidebar'}
              aria-expanded={desktopExpanded}
              aria-controls="desktop-sidebar-nav"
              title={pinnedOpen ? 'Collapse navigation' : 'Pin sidebar open'}
            >
              {pinnedOpen ? (
                <PanelLeftClose className="h-4 w-4" />
              ) : (
                <Menu className="h-4 w-4" />
              )}
            </Button>

            <div className="ml-auto flex items-center gap-3">
              {user?.isDemo && (
                <Badge
                  variant="outline"
                  className="border-warning/50 bg-warning/10 text-[11px] font-semibold text-warning"
                >
                  DEMO MODE
                </Badge>
              )}
              {user && roleMeta && (
                <Badge
                  variant="outline"
                  className={cn('gap-1.5 text-[11px]', roleMeta.badgeClass)}
                >
                  <ShieldCheck className="h-3 w-3" />
                  {roleMeta.label}
                </Badge>
              )}

              {user && (
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="relative h-8 w-8 rounded-full border border-[rgba(201,200,221,0.18)] bg-[rgba(25,30,65,0.48)] hover:border-[rgba(140,55,182,0.55)]"
                      aria-label="Notifications"
                    >
                      <Bell className="h-4 w-4 text-muted-foreground" />
                      {unreadCount > 0 && (
                        <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-warning px-1 text-[10px] font-semibold text-background">
                          {unreadCount}
                        </span>
                      )}
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end" className="w-80">
                    <DropdownMenuLabel className="flex items-center justify-between">
                      <span className="text-xs font-semibold">Discovery Alerts</span>
                      {unreadCount > 0 && (
                        <button
                          type="button"
                          onClick={markAllNotificationsRead}
                          className="text-[11px] font-normal text-accent hover:text-[#67E8F9] hover:underline"
                        >
                          Mark all read
                        </button>
                      )}
                    </DropdownMenuLabel>
                    <DropdownMenuSeparator />
                    {notifications.length === 0 ? (
                      <div className="px-3 py-4 text-center text-xs text-muted-foreground">
                        No discovery notifications yet.
                      </div>
                    ) : (
                      notifications.slice(0, 5).map((n) => (
                        <DropdownMenuItem key={n.id} asChild>
                          <Link
                            href="/discovery"
                            className="flex cursor-pointer flex-col items-start gap-0.5 py-2"
                          >
                            <span className={cn('text-xs font-medium', !n.is_read && 'text-accent')}>
                              {n.title}
                            </span>
                            <span className="line-clamp-2 text-[11px] text-muted-foreground">
                              {n.message}
                            </span>
                          </Link>
                        </DropdownMenuItem>
                      ))
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              )}

              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    className="flex h-8 w-8 items-center justify-center rounded-full border border-[rgba(201,200,221,0.18)] bg-[rgba(25,30,65,0.48)] p-0 text-xs font-medium hover:border-[rgba(140,55,182,0.55)]"
                    aria-label="Account menu"
                  >
                    {initials}
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-60">
                  <DropdownMenuLabel className="font-normal">
                    <div className="flex flex-col space-y-1">
                      <p className="text-sm font-medium leading-none text-foreground">
                        {user?.fullName || 'Authenticated User'}
                      </p>
                      <p className="text-xs leading-none text-muted-foreground">
                        {user?.email || 'Loading session…'}
                      </p>
                    </div>
                  </DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem asChild>
                    <Link href="/settings" className="cursor-pointer">
                      <UserIcon className="mr-2 h-4 w-4" />
                      Preferences &amp; Settings
                    </Link>
                  </DropdownMenuItem>
                  {user?.role === 'ADMIN' && (
                    <DropdownMenuItem asChild>
                      <Link href="/admin" className="cursor-pointer">
                        <ShieldCheck className="mr-2 h-4 w-4" />
                        Admin &amp; Audit Logs
                      </Link>
                    </DropdownMenuItem>
                  )}
                  <DropdownMenuSeparator />
                  <DropdownMenuItem
                    onClick={() => signOut()}
                    className="cursor-pointer text-destructive focus:text-destructive"
                  >
                    <LogOut className="mr-2 h-4 w-4" />
                    Sign out
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </header>
          <main className="flex-1 px-4 py-5 lg:px-7">{children}</main>
        </div>
      </div>
    </TooltipProvider>
  );
}
