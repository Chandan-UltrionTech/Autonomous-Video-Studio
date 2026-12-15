/** Canonical workspace-scoped TanStack Query keys for AVS. */
export const queryKeys = {
  all: ["avs"] as const,
  me: () => [...queryKeys.all, "me"] as const,
  health: () => [...queryKeys.all, "health"] as const,

  home: (workspaceId?: string | null) => [...queryKeys.all, "home", workspaceId ?? "current"] as const,
  readiness: (workspaceId?: string | null) => [...queryKeys.all, "readiness", workspaceId ?? "current"] as const,

  videosRoot: () => [...queryKeys.all, "videos"] as const,
  videos: (params: Record<string, unknown>) => [...queryKeys.videosRoot(), "list", params] as const,
  video: (id: string) => [...queryKeys.videosRoot(), "detail", id] as const,
  videoProgress: (id: string) => [...queryKeys.videosRoot(), "progress", id] as const,
  videoEvents: (id: string) => [...queryKeys.videosRoot(), "events", id] as const,
  videoDeliveries: (id: string) => [...queryKeys.videosRoot(), "deliveries", id] as const,

  reviewQueue: (params?: Record<string, unknown>) => [...queryKeys.all, "reviews", "queue", params ?? {}] as const,

  projectsRoot: () => [...queryKeys.all, "projects"] as const,
  projects: (params: Record<string, unknown>) => [...queryKeys.projectsRoot(), "list", params] as const,
  project: (id: string) => [...queryKeys.projectsRoot(), "detail", id] as const,
  projectMedia: (id: string) => [...queryKeys.projectsRoot(), "media", id] as const,

  draft: (id: string) => [...queryKeys.all, "drafts", id] as const,

  styles: () => [...queryKeys.all, "styles"] as const,
  voices: (params?: Record<string, unknown>) => [...queryKeys.all, "voices", params ?? {}] as const,

  connectionsRoot: () => [...queryKeys.all, "connections"] as const,
  connections: () => [...queryKeys.connectionsRoot(), "list"] as const,
  capabilities: () => [...queryKeys.connectionsRoot(), "capabilities"] as const,
  models: (providerId?: string) => [...queryKeys.connectionsRoot(), "models", providerId ?? "all"] as const,

  publishingRoot: () => [...queryKeys.all, "publishing"] as const,
  publications: (params?: Record<string, unknown>) => [...queryKeys.publishingRoot(), "list", params ?? {}] as const,
  accounts: () => [...queryKeys.publishingRoot(), "accounts"] as const,

  usageRoot: () => [...queryKeys.all, "usage"] as const,
  usage: (params: Record<string, unknown>) => [...queryKeys.usageRoot(), "ledger", params] as const,
  usageForecast: (params?: Record<string, unknown>) => [...queryKeys.usageRoot(), "forecast", params ?? {}] as const,

  settingsRoot: () => [...queryKeys.all, "settings"] as const,
  settings: () => [...queryKeys.settingsRoot(), "workspace"] as const,
  members: () => [...queryKeys.settingsRoot(), "members"] as const,
  capacity: () => [...queryKeys.settingsRoot(), "capacity"] as const,

  autopilotRoot: () => [...queryKeys.all, "autopilot"] as const,
  autopilotRules: () => [...queryKeys.autopilotRoot(), "rules"] as const,
  autopilotDiscovery: (params?: Record<string, unknown>) => [...queryKeys.autopilotRoot(), "discovery", params ?? {}] as const,

  skillsRoot: () => [...queryKeys.all, "skills"] as const,
  skills: () => [...queryKeys.skillsRoot(), "list"] as const,

  notificationsRoot: () => [...queryKeys.all, "notifications"] as const,
  notifications: (params?: Record<string, unknown>) => [...queryKeys.notificationsRoot(), "list", params ?? {}] as const,
};
