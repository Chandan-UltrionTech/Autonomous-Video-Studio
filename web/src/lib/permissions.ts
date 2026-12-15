/**
 * UI permission affordance helpers derived from backend actor roles.
 * Backend endpoints always remain authoritative; these flags prevent dead controls.
 */
export interface ActorLike {
  roles?: string[] | null;
}

const CAPABILITY_MAP: Record<string, ReadonlyArray<string>> = {
  admin: ["read", "produce", "review", "publish", "admin"],
  producer: ["read", "produce"],
  reviewer: ["read", "review"],
  publisher: ["read", "publish"],
  viewer: ["read"],
};

export type Capability = "read" | "produce" | "review" | "publish" | "admin";

export function hasCapability(actor: ActorLike | null | undefined, capability: Capability): boolean {
  const roles = actor?.roles;
  if (!roles || roles.length === 0) return false;
  return roles.some((role) => (CAPABILITY_MAP[role] ?? []).includes(capability));
}

export function roleSummaryLabel(roles: string[] | null | undefined): string {
  if (!roles || roles.length === 0) return "Member";
  if (roles.includes("admin")) return "Workspace admin";
  const labels = roles.map((r) => {
    switch (r) {
      case "producer":
        return "Creator";
      case "reviewer":
        return "Reviewer";
      case "publisher":
        return "Publisher";
      case "viewer":
        return "Viewer";
      default:
        return r;
    }
  });
  return labels.join(", ");
}
