import { SpendingControl } from "./SpendingControl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, Link, useLocation, useNavigate } from "react-router-dom";
import {
  Bell,
  ChevronRight,
  Coins,
  Eye,
  FolderKanban,
  Home,
  LogOut,
  Menu,
  Plus,
  Send,
  Settings,
  SlidersHorizontal,
  Sparkles,
  Tag,
  UserCheck,
  Video,
  Wrench,
  Zap,
} from "lucide-react";
import { cn } from "../lib/cn";
import { PRODUCT_NAME, PRODUCT_SHORT_NAME } from "../branding";
import { hasCapability, roleSummaryLabel, type Capability } from "../lib/permissions";
import { BrandLogo } from "../design-system/components/BrandLogo";
import { buttonVariants } from "../design-system/components/Button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../design-system/components/DropdownMenu";
import { Sheet, SheetContent } from "../design-system/components/Sheet";
import { useSession } from "./providers";

interface NavItem {
  to: string;
  label: string;
  icon: typeof Home;
  capability?: Capability;
  end?: boolean;
  badgeCount?: number;
}

const ROUTE_TITLES: Array<{ prefix: string; title: string; parent?: { label: string; to: string } }> = [
  { prefix: "/create", title: "Create video" },
  { prefix: "/videos/", title: "Video production", parent: { label: "My videos", to: "/videos" } },
  { prefix: "/jobs/", title: "Video production", parent: { label: "My videos", to: "/videos" } },
  { prefix: "/videos", title: "My videos" },
  { prefix: "/library", title: "My videos" },
  { prefix: "/jobs", title: "Activity & jobs" },
  { prefix: "/projects/", title: "Project workspace", parent: { label: "Projects", to: "/projects" } },
  { prefix: "/projects", title: "Projects" },
  { prefix: "/review", title: "Needs review" },
  { prefix: "/publishing", title: "Publishing" },
  { prefix: "/autopilot", title: "Autopilot" },
  { prefix: "/campaigns", title: "Campaign bank" },
  { prefix: "/skills", title: "Skills" },
  { prefix: "/connections/social", title: "Social Accounts", parent: { label: "Connections", to: "/connections/ai" } },
  { prefix: "/connections/ai", title: "AI Models" },
  { prefix: "/connections", title: "AI Models" },
  { prefix: "/usage", title: "Usage & costs" },
  { prefix: "/pricing", title: "Pricing (Beta)" },
  { prefix: "/settings", title: "Settings" },
  { prefix: "/notifications", title: "Notifications" },
  { prefix: "/", title: "Home" },
];

function getBreadcrumb(pathname: string): { prefix?: string; title: string; parent?: { label: string; to: string } } {
  return ROUTE_TITLES.find((entry) =>
    entry.prefix === "/" ? pathname === "/" : pathname.startsWith(entry.prefix)
  ) ?? { title: "Studio" };
}

export function AppShell({ children }: { children: ReactNode }) {
  const { identity, unreadActionCount, unreadTotalCount, signOut } = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const mainRef = useRef<HTMLElement>(null);

  const canProduce = hasCapability(identity, "produce");
  const canReview = hasCapability(identity, "review");
  const canPublish = hasCapability(identity, "publish");
  const isAdmin = hasCapability(identity, "admin");

  const primaryItems: NavItem[] = [
    { to: "/", label: "Home", icon: Home, end: true },
    { to: "/videos", label: "My videos", icon: Video },
    { to: "/projects", label: "Projects", icon: FolderKanban },
    { to: "/campaigns", label: "Campaign bank", icon: Tag },
    { to: "/review", label: "Needs review", icon: Eye, capability: "review" },
    { to: "/publishing", label: "Publishing", icon: Send, capability: "publish" },
  ];
  const primaryNav = primaryItems.filter((item) => !item.capability || hasCapability(identity, item.capability));

  const automationItems: NavItem[] = [
    { to: "/autopilot", label: "Autopilot", icon: Zap, capability: "produce" },
    { to: "/skills", label: "Skills", icon: Sparkles },
  ];
  const automationNav = automationItems.filter((item) => !item.capability || hasCapability(identity, item.capability));

  const manageItems: NavItem[] = [
    { to: "/connections/ai", label: "AI Models", icon: Wrench },
    { to: "/connections/social", label: "Social Accounts", icon: UserCheck },
    { to: "/usage", label: "Usage & costs", icon: Coins, capability: "admin" },
    { to: "/pricing", label: "Pricing (Beta)", icon: Tag },
    { to: "/settings", label: "Settings", icon: Settings },
    {
      to: "/notifications",
      label: "Notifications",
      icon: Bell,
      badgeCount: unreadActionCount > 0 ? unreadActionCount : unreadTotalCount,
    },
  ];
  const manageNav = manageItems.filter((item) => !item.capability || hasCapability(identity, item.capability));

  const crumb = getBreadcrumb(location.pathname);

  useEffect(() => {
    setMobileNavOpen(false);
    document.title = `${crumb.title} · ${PRODUCT_NAME}`;
  }, [location.pathname, crumb.title]);

  const handleSignOut = async () => {
    await signOut();
    navigate("/login", { replace: true });
  };

  const renderNavSection = (label: string, items: NavItem[]) => {
    if (items.length === 0) return null;
    return (
      <div className="space-y-1">
        <div className="px-2.5 pb-1 text-[12px] font-medium text-[var(--color-text-muted)]">
          {label}
        </div>
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  "flex min-h-[38px] items-center justify-between gap-2 rounded-[8px] px-2.5 py-2 text-[14px] font-medium transition-colors",
                  isActive
                    ? "bg-[var(--color-primary-soft)] text-[var(--color-primary-ink)] border border-[var(--color-border-brand)]"
                    : "text-[var(--color-text-muted)] border border-transparent hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]"
                )
              }
            >
              <span className="flex min-w-0 items-center gap-2.5">
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{item.label}</span>
              </span>
              {item.badgeCount && item.badgeCount > 0 ? (
                <span
                  aria-label={`${item.badgeCount} unread notifications`}
                  className="tabular-nums rounded-[4px] bg-[var(--color-primary)] px-1.5 py-0.5 text-[11px] font-semibold text-[var(--color-on-primary)]"
                >
                  {item.badgeCount}
                </span>
              ) : null}
            </NavLink>
          );
        })}
      </div>
    );
  };

  const renderSidebarContent = (logoSize: number) => (
    <div className="flex h-full flex-col justify-between gap-4 p-4">
      <div className="space-y-5">
        <Link
          to="/"
          aria-label={`${PRODUCT_NAME} home`}
          className="flex items-center gap-2.5 rounded-[8px] px-1 py-1 text-left focus-visible:outline-2 focus-visible:outline-[var(--color-focus)]"
        >
          <BrandLogo size={logoSize} label="" />
          <span className="min-w-0">
            <span className="block truncate text-[14px] font-semibold text-[var(--color-text)]">
              {PRODUCT_SHORT_NAME}
            </span>
            <span className="block truncate text-[11px] text-[var(--color-text-muted)]">
              {identity?.workspace_name || "Creative workspace"}
            </span>
          </span>
        </Link>

        {canProduce ? (
          <Link
            to="/create"
            className={buttonVariants({ variant: "primary", size: "md", className: "w-full justify-center" })}
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            <span>Create video</span>
          </Link>
        ) : null}

        <nav aria-label="Primary studio navigation" className="space-y-5">
          {renderNavSection("Studio", primaryNav)}
          {renderNavSection("Automate", automationNav)}
          {renderNavSection("Manage", manageNav)}
        </nav>
      </div>

      <div className="border-t border-[var(--color-border)] pt-3 text-[12px] text-[var(--color-text-muted)]">
        <div className="truncate font-medium text-[var(--color-text)]">{identity?.email}</div>
        <div className="mt-0.5 flex items-center gap-1.5">
          <UserCheck className="h-3.5 w-3.5 shrink-0 text-[var(--color-primary)]" aria-hidden="true" />
          <span className="truncate">{roleSummaryLabel(identity?.roles)}</span>
        </div>
        {!canReview && !canPublish && !isAdmin ? (
          <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">Read-only workspace access</p>
        ) : null}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[var(--color-canvas)] text-[var(--color-text)]">
      <a href="#main-content" className="avs-skip-link">
        Skip to main content
      </a>

      {/* Desktop persistent sidebar */}
      <aside
        aria-label="Studio sidebar"
        className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 lg:flex lg:w-[236px] lg:flex-col lg:border-r lg:border-[var(--color-border)] lg:bg-[var(--color-surface)]"
      >
        {renderSidebarContent(36)}
      </aside>

      {/* Mobile navigation sheet */}
      <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <SheetContent side="left" title="Navigation" description="Move between studio workflows and settings">
          <div className="-mx-5 -my-4 h-full">{renderSidebarContent(32)}</div>
        </SheetContent>
      </Sheet>

      <div className="flex min-h-screen flex-col lg:pl-[236px]">
        <header className="sticky top-0 z-20 flex h-[60px] items-center justify-between gap-3 border-b border-[var(--color-border)] bg-[var(--color-surface)] px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileNavOpen(true)}
              className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text)] hover:bg-[var(--color-surface-muted)] lg:hidden cursor-pointer"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>

            <Link
              to="/"
              aria-label={`${PRODUCT_NAME} home`}
              className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-[8px] focus-visible:outline-2 focus-visible:outline-[var(--color-focus)] lg:hidden"
            >
              <BrandLogo size={32} label="" />
            </Link>

            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-[14px]">
              {crumb.parent ? (
                <>
                  <Link
                    to={crumb.parent.to}
                    className="truncate text-[var(--color-text-muted)] hover:text-[var(--color-primary)]"
                  >
                    {crumb.parent.label}
                  </Link>
                  <ChevronRight className="h-4 w-4 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />
                </>
              ) : null}
              <span className="truncate font-semibold text-[var(--color-text)]">{crumb.title}</span>
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {canProduce && location.pathname !== "/create" ? (
              <Link
                to="/create"
                className={cn(buttonVariants({ variant: "primary", size: "sm" }), "hidden sm:inline-flex lg:hidden")}
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Create video</span>
              </Link>
            ) : null}

            <Link
              to="/notifications"
              aria-label={
                unreadActionCount > 0
                  ? `Notifications (${unreadActionCount} needing action)`
                  : `Notifications (${unreadTotalCount} unread)`
              }
              className="relative inline-flex h-10 items-center gap-1.5 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"
            >
              <Bell className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" />
              <span className="hidden sm:inline">Alerts</span>
              {unreadTotalCount > 0 ? (
                <span
                  className={cn(
                    "tabular-nums rounded-[4px] px-1.5 py-0.5 text-[11px] font-semibold text-[var(--color-on-primary)]",
                    unreadActionCount > 0 ? "bg-[var(--color-warning)]" : "bg-[var(--color-primary)]"
                  )}
                >
                  {unreadTotalCount}
                </span>
              ) : null}
            </Link>

            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  type="button"
                  aria-label="Workspace and account menu"
                  className="inline-flex h-10 items-center gap-2 rounded-[8px] border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[13px] font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-muted)] cursor-pointer"
                >
                  <SlidersHorizontal className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                  <span className="hidden max-w-[140px] truncate md:inline">
                    {identity?.workspace_name || "Workspace"}
                  </span>
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-60">
                <div className="px-2.5 py-2 text-[12px]">
                  <p className="font-semibold text-[var(--color-text)] truncate">{identity?.email}</p>
                  <p className="text-[var(--color-text-muted)] truncate">
                    {identity?.workspace_name}, {roleSummaryLabel(identity?.roles)}
                  </p>
                </div>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <Link to="/connections/ai">
                    <Wrench className="h-4 w-4" aria-hidden="true" />
                    <span>Connections</span>
                  </Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link to="/settings">
                    <Settings className="h-4 w-4" aria-hidden="true" />
                    <span>Settings</span>
                  </Link>
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem danger onSelect={() => void handleSignOut()}>
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  <span>Sign out</span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>

        <main
          id="main-content"
          ref={mainRef}
          tabIndex={-1}
          className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 focus:outline-none sm:px-6 lg:px-8"
        >
          {identity && <SpendingControl identity={identity} />}
          {children}
        </main>
      </div>
    </div>
  );
}
