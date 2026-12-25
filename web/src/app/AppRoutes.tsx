import { Component, lazy, Suspense, type ErrorInfo, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./AppShell";
import { useSession } from "./providers";
import { PRODUCT_NAME } from "../branding";
import { BrandLogo } from "../design-system/components/BrandLogo";
import { Button } from "../design-system/components/Button";
import { Surface } from "../design-system/components/Surface";
import { LoadingState } from "../design-system/patterns/LoadingState";
import { LoginPage } from "../features/auth/LoginPage";
import { HomePage } from "../features/home/HomePage";

const MyVideosPage = lazy(() =>
  import("../features/videos/MyVideosPage").then((m) => ({ default: m.MyVideosPage }))
);
const VideoProductionPage = lazy(() =>
  import("../features/production/VideoProductionPage").then((m) => ({ default: m.VideoProductionPage }))
);
const ProjectsPage = lazy(() =>
  import("../features/projects/ProjectsPage").then((m) => ({ default: m.ProjectsPage }))
);
const ProjectDetailPage = lazy(() =>
  import("../features/projects/ProjectDetailPage").then((m) => ({ default: m.ProjectDetailPage }))
);
const CreateVideoPage = lazy(() =>
  import("../features/create-video/CreateVideoPage").then((m) => ({ default: m.CreateVideoPage }))
);
const NeedsReviewPage = lazy(() =>
  import("../features/review/NeedsReviewPage").then((m) => ({ default: m.NeedsReviewPage }))
);
const PublishingPage = lazy(() =>
  import("../features/publishing/PublishingPage").then((m) => ({ default: m.PublishingPage }))
);
const ConnectionsPage = lazy(() =>
  import("../features/connections/ConnectionsPage").then((m) => ({ default: m.ConnectionsPage }))
);
const SocialAccountsPage = lazy(() =>
  import("../features/connections/SocialAccountsPage").then((m) => ({ default: m.SocialAccountsPage }))
);
const UsagePage = lazy(() =>
  import("../features/usage/UsagePage").then((m) => ({ default: m.UsagePage }))
);
const PricingPage = lazy(() =>
  import("../features/pricing/PricingPage").then((m) => ({ default: m.PricingPage }))
);
const SettingsPage = lazy(() =>
  import("../features/settings/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const AutopilotPage = lazy(() =>
  import("../features/autopilot/AutopilotPage").then((m) => ({ default: m.AutopilotPage }))
);
const OutcomesPage = lazy(() =>
  import("../features/campaigns/OutcomesPage").then((m) => ({ default: m.OutcomesPage }))
)
const CampaignBankPage = lazy(() =>
  import("../features/campaigns/CampaignBankPage").then((m) => ({ default: m.CampaignBankPage }))
);
const SkillsPage = lazy(() =>
  import("../features/skills/SkillsPage").then((m) => ({ default: m.SkillsPage }))
);
const NotificationsPage = lazy(() =>
  import("../features/notifications/NotificationsPage").then((m) => ({ default: m.NotificationsPage }))
);

class StudioErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean; message: string }
> {
  constructor(props: { children: ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, message: error.message || "Unexpected rendering error" };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    if ((import.meta as { env?: { DEV?: boolean } }).env?.DEV) {
      console.error("Studio render boundary caught:", error, info.componentStack);
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <Surface role="alert" padded="lg" className="mx-auto my-8 max-w-xl space-y-3 border-[var(--color-border-danger)] bg-[var(--color-danger-soft)]">
          <BrandLogo size={36} label="" />
          <h2 className="text-[18px] font-semibold text-[var(--color-danger-ink)]">
            This screen ran into an unexpected interface problem
          </h2>
          <p className="text-[14px] text-[var(--color-text)]">
            {this.state.message}
          </p>
          <div className="flex gap-2">
            <Button
              variant="outline"
              className="bg-white"
              onClick={() => {
                this.setState({ hasError: false, message: "" });
                window.location.assign("/");
              }}
            >
              Return to studio home
            </Button>
          </div>
        </Surface>
      );
    }
    return this.props.children;
  }
}

function LegacyConnectionsRedirect() {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  const tab = params.get("tab");
  const isSocial = tab === "publish" || tab === "publishing" || params.has("oauth_platform");
  if (isSocial) {
    params.delete("tab");
  }
  const qs = params.toString();
  const base = isSocial ? "/connections/social" : "/connections/ai";
  return <Navigate to={qs ? `${base}?${qs}` : base} replace />;
}

export function AppRoutes() {
  const campaignId = new URLSearchParams(useLocation().search).get("campaign") || "";
  const { identity, isLoading, isUnauthenticated } = useSession();

  if (isLoading) {
    return (
      <div className="mx-auto max-w-5xl space-y-6 p-8">
        <BrandLogo size={64} label="" />
        <LoadingState variant="detail" label={`Connecting to ${PRODUCT_NAME}`} />
      </div>
    );
  }

  if (isUnauthenticated || !identity) {
    return (
      <Routes>
        <Route
          path="/pricing"
          element={
            <Suspense fallback={<LoadingState variant="detail" label="Loading pricing" />}>
              <PricingPage standalone />
            </Suspense>
          }
        />
        <Route path="/login" element={<LoginPage />} />
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  }

  return (
    <AppShell>
      <StudioErrorBoundary>
        <Suspense fallback={<LoadingState variant="detail" label="Loading view" />}>
          <Routes>
            <Route path="/login" element={<Navigate to="/" replace />} />
            <Route path="/" element={<HomePage />} />
            <Route path="/videos" element={<MyVideosPage />} />
            <Route path="/library" element={<MyVideosPage />} />
            <Route path="/jobs" element={<MyVideosPage />} />
            <Route path="/videos/:id" element={<VideoProductionPage />} />
            <Route path="/jobs/:id" element={<VideoProductionPage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/projects/:id" element={<ProjectDetailPage />} />
            <Route path="/create" element={<CreateVideoPage />} />
            <Route path="/review" element={<NeedsReviewPage />} />
            <Route path="/publishing" element={<PublishingPage />} />
            <Route path="/connections" element={<LegacyConnectionsRedirect />} />
            <Route path="/connections/ai" element={<ConnectionsPage />} />
            <Route path="/connections/social" element={<SocialAccountsPage />} />
            <Route path="/usage" element={<UsagePage />} />
            <Route path="/pricing" element={<PricingPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/autopilot" element={<AutopilotPage />} />
            <Route path="/campaigns/outcomes" element={<OutcomesPage campaignId={campaignId} />} />
            <Route path="/campaigns" element={<CampaignBankPage />} />
            <Route path="/skills" element={<SkillsPage />} />
            <Route path="/notifications" element={<NotificationsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </StudioErrorBoundary>
    </AppShell>
  );
}
