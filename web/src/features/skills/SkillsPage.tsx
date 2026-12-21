import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";
import {
  request,
  type Skill,
  type SkillDryRunResult,
  type SkillPackageInfo,
  type SkillVersionInfo,
  type SkillsLibraryResponse,
} from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { presentError } from "../../lib/error-messages";
import { hasCapability } from "../../lib/permissions";
import { useSession } from "../../app/providers";
import { PRODUCT_INITIALS } from "../../branding";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Dialog, DialogContent, DialogFooter } from "../../design-system/components/Dialog";
import { Input, SelectNative, Textarea } from "../../design-system/components/Input";
import { Surface } from "../../design-system/components/Surface";
import { SegmentedFilter } from "../../design-system/components/Tabs";
import { DiagnosticsPanel } from "../../design-system/patterns/DiagnosticsPanel";
import { EmptyState } from "../../design-system/patterns/EmptyState";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import { LoadingState } from "../../design-system/patterns/LoadingState";
import { PageHeader } from "../../design-system/patterns/PageHeader";
import { PaidIntelligenceDialog } from "../intelligence/PaidIntelligenceDialog";
import { SkillSourceImport } from "./SkillSourceImport";

type SkillCategory = "all" | "storytelling" | "research" | "visual" | "audio" | "platform";
type ReviewDecision = "approved" | "rejected" | "revoked";
type ReviewVersion = SkillVersionInfo & { package_name: string };
type SkillUpload = { file: File } | { folder: File[] };
const SKILL_UPLOAD_LIMIT = 2 * 1024 * 1024;

async function encodeSkillFolder(files: File[]) {
  if (!files.length || files.length > 250 || files.reduce((sum, file) => sum + file.size, 0) > SKILL_UPLOAD_LIMIT) {
    throw new Error("Choose a skill folder with up to 250 files and 2 MB of content.");
  }
  return Promise.all(files.map(async (file) => {
    const path = file.webkitRelativePath.split("/").slice(1).join("/");
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let index = 0; index < bytes.length; index += 8192) {
      binary += String.fromCharCode(...bytes.subarray(index, index + 8192));
    }
    return { path, content_base64: btoa(binary) };
  }));
}

function classifySkillCategory(skill: { id?: string; name?: string; description?: string; supported_roles?: string[] }): Exclude<SkillCategory, "all"> {
  const hay = `${skill.id ?? ""} ${skill.name ?? ""} ${skill.description ?? ""} ${(skill.supported_roles ?? []).join(" ")}`.toLowerCase();
  if (hay.includes("research") || hay.includes("fact") || hay.includes("claim")) return "research";
  if (hay.includes("audio") || hay.includes("voice") || hay.includes("caption") || hay.includes("pacing")) return "audio";
  if (hay.includes("platform") || hay.includes("short") || hay.includes("reel") || hay.includes("publish")) return "platform";
  if (hay.includes("visual") || hay.includes("motion") || hay.includes("design") || hay.includes("coder")) return "visual";
  return "storytelling";
}

function categoryLabel(cat: SkillCategory): string {
  switch (cat) {
    case "all":
      return "All skills";
    case "storytelling":
      return "Storytelling";
    case "research":
      return "Research";
    case "visual":
      return "Visual design";
    case "audio":
      return "Audio & timing";
    case "platform":
      return "Platform adaptation";
  }
}

export function SkillsPage() {
  const qc = useQueryClient();
  const { identity } = useSession();
  const canProduce = hasCapability(identity, "produce");
  const isAdmin = hasCapability(identity, "admin");

  const [category, setCategory] = useState<SkillCategory>("all");
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [sourceOpen, setSourceOpen] = useState(false);
  const [evaluationVersion, setEvaluationVersion] = useState<ReviewVersion | null>(null);
  const [skillUpload, setSkillUpload] = useState<SkillUpload | null>(null);
  const [reviewVersion, setReviewVersion] = useState<ReviewVersion | null>(null);
  const [reviewReason, setReviewReason] = useState("");
  const [newSlug, setNewSlug] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newInstructions, setNewInstructions] = useState("");
  const [newRole, setNewRole] = useState<"screenwriter" | "video_coder">("video_coder");
  const [dryRunResult, setDryRunResult] = useState<{ name: string; result: SkillDryRunResult } | null>(null);

  const libraryQuery = useQuery({
    queryKey: [...queryKeys.skillsRoot(), "library", "none"],
    queryFn: () => request<SkillsLibraryResponse>("/skills/library"),
    enabled: canProduce,
  });
  const securityQuery = useQuery({
    queryKey: [...queryKeys.skillsRoot(), "security-review"],
    queryFn: () => request<ReviewVersion[]>("/skills/security-review"),
    enabled: isAdmin,
  });
  const reviewMutation = useMutation({
    mutationFn: ({ version, decision }: { version: ReviewVersion; decision: ReviewDecision }) =>
      request(`/skills/${encodeURIComponent(version.package_id)}/versions/${encodeURIComponent(version.id)}/security-review`, {
        method: "POST",
        body: { decision, package_sha256: version.package_sha256, reason: reviewReason.trim() },
      }),
    onSuccess: () => {
      setReviewVersion(null);
      toast.success("Security review recorded.");
      void qc.invalidateQueries({ queryKey: queryKeys.skillsRoot() });
    },
  });
  function openReview(version: ReviewVersion) {
    reviewMutation.reset();
    setReviewReason("");
    setReviewVersion(version);
  }

  const publicSkillsQuery = useQuery({
    queryKey: queryKeys.skills(),
    queryFn: () => request<Skill[]>("/skills"),
    enabled: !canProduce,
  });

  const createMutation = useMutation({
    mutationFn: () =>
      request("/skills", {
        method: "POST",
        body: {
          slug: newSlug.trim(),
          name: newTitle.trim(),
          description: newDescription.trim(),
          instructions: newInstructions.trim(),
          scope: "personal",
          supported_roles: [newRole],
        },
      }),
    onSuccess: () => {
      toast.success("Skill saved for security review.");
      setCreateOpen(false);
      setNewSlug("");
      setNewTitle("");
      setNewDescription("");
      setNewInstructions("");
      void qc.invalidateQueries({ queryKey: queryKeys.skillsRoot() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const importMutation = useMutation({
    mutationFn: async (upload: SkillUpload) => {
      if ("folder" in upload) {
        return request<SkillPackageInfo>("/skills/import", {
          method: "POST", body: { folder_files: await encodeSkillFolder(upload.folder) },
        });
      }
      const { file } = upload;
      if (!/\.(md|zip)$/i.test(file.name) || file.size === 0 || file.size > SKILL_UPLOAD_LIMIT) {
        throw new Error("Choose a Markdown skill or ZIP archive up to 2 MB.");
      }
      const params = new URLSearchParams({ filename: file.name, scope: "personal" });
      return request<SkillPackageInfo>(`/skills/import?${params}`, { method: "POST", body: file });
    },
    onSuccess: (pkg) => {
      const version = pkg.active_version;
      const files = version?.file_manifest?.length ?? 0;
      const status = version?.approval_status === "flagged" ? "Agent use blocked by security review." : "Pending security review.";
      toast.success(`Saved ${files} ${files === 1 ? "file" : "files"}. ${status}`);
      setImportOpen(false);
      setSkillUpload(null);
      void qc.invalidateQueries({ queryKey: queryKeys.skillsRoot() });
    },
  });

  const toggleStateMutation = useMutation({
    mutationFn: ({ pkgId, status }: { pkgId: string; status: "active" | "disabled" }) =>
      request(`/skills/${encodeURIComponent(pkgId)}`, {
        method: "PATCH",
        body: { status },
      }),
    onSuccess: () => {
      toast.success("Skill activation state updated.");
      void qc.invalidateQueries({ queryKey: queryKeys.skillsRoot() });
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const dryRunMutation = useMutation({
    mutationFn: async (pkg: SkillPackageInfo) => {
      const targetVer = pkg.active_version ?? pkg.versions?.[0];
      const res = await request<SkillDryRunResult>(`/skills/${encodeURIComponent(pkg.id)}/test`, {
        method: "POST",
        body: { provider: "auto", role: targetVer?.supported_roles?.[0] ?? "video_coder" },
      });
      return { name: pkg.name, result: res };
    },
    onSuccess: (payload) => {
      setDryRunResult(payload);
      toast.info(`Dry-run test checked for ${payload.name}.`);
    },
    onError: (err) => toast.error(presentError(err).explanation),
  });

  const builtIn = useMemo<Skill[]>(() => {
    if (canProduce) return libraryQuery.data?.built_in ?? [];
    return publicSkillsQuery.data ?? [];
  }, [canProduce, libraryQuery.data?.built_in, publicSkillsQuery.data]);

  const workspacePackages = useMemo<SkillPackageInfo[]>(() => {
    if (!libraryQuery.data) return [];
    return [...(libraryQuery.data.my_skills ?? []), ...(libraryQuery.data.team_skills ?? [])];
  }, [libraryQuery.data]);

  const filteredBuiltIn = useMemo(() => {
    const q = search.trim().toLowerCase();
    return builtIn.filter((s) => {
      if (category !== "all" && classifySkillCategory(s) !== category) return false;
      if (!q) return true;
      return `${s.name} ${s.description} ${s.publisher}`.toLowerCase().includes(q);
    });
  }, [builtIn, category, search]);

  const filteredPackages = useMemo(() => {
    const q = search.trim().toLowerCase();
    return workspacePackages.filter((p) => {
      if (category !== "all" && classifySkillCategory(p) !== category) return false;
      if (!q) return true;
      return `${p.name} ${p.description} ${p.slug}`.toLowerCase().includes(q);
    });
  }, [workspacePackages, category, search]);

  const loading = canProduce ? libraryQuery.isLoading : publicSkillsQuery.isLoading;
  const loadError = canProduce ? libraryQuery.error : publicSkillsQuery.error;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Creative & agent skills"
        subtitle={`Reusable capabilities that guide how ${PRODUCT_INITIALS} researches topics, writes scenes, renders motion, and checks security compatibility.`}
        actions={
          canProduce ? (
            <>
              <Button variant="outline" onClick={() => setCreateOpen(true)}>Write a skill</Button>
              <Button variant="outline" onClick={() => setSourceOpen(true)}>Import from GitHub</Button>
              <Button onClick={() => setImportOpen(true)}>
                <Upload className="h-4 w-4" aria-hidden="true" />
                <span>Import skill</span>
              </Button>
            </>
          ) : null
        }
      />

      {isAdmin && securityQuery.error ? <ErrorState error={securityQuery.error} /> : null}
      {isAdmin && Boolean(securityQuery.data?.length) ? (
        <Surface className="space-y-3">
          <h2 className="text-[18px] font-semibold">Skill packages awaiting security review</h2>
          <ul className="space-y-2">
            {securityQuery.data?.map((version) => (
              <li key={version.id} className="flex flex-wrap items-center justify-between gap-2">
                <span>{version.package_name} · v{version.version_label}</span>
                <Button variant="outline" onClick={() => openReview(version)}>Review package</Button>
              </li>
            ))}
          </ul>
        </Surface>
      ) : null}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <SegmentedFilter
          ariaLabel="Filter skills by creative purpose"
          value={category}
          options={(["all", "storytelling", "research", "visual", "audio", "platform"] as SkillCategory[]).map(
            (cat) => ({ value: cat, label: categoryLabel(cat) })
          )}
          onChange={(v) => setCategory(v)}
        />

        <div className="relative w-full sm:w-72">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]"
            aria-hidden="true"
          />
          <Input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter skills..."
            aria-label="Filter skills by name or capability"
            className="pl-9"
          />
        </div>
      </div>

      {loading ? (
        <LoadingState variant="cards" count={6} label="Loading skills library" />
      ) : loadError ? (
        <ErrorState
          error={loadError}
          onRetry={() => (canProduce ? void libraryQuery.refetch() : void publicSkillsQuery.refetch())}
        />
      ) : (
        <div className="space-y-8">
          {filteredPackages.length > 0 ? (
            <section className="space-y-3">
              <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
                Workspace & custom skill packages ({filteredPackages.length})
              </h2>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                {filteredPackages.map((pkg) => {
                  const latest = pkg.active_version ?? pkg.versions?.[0];
                  const packageFiles = latest?.file_manifest ?? [];
                  const isSupported = Boolean(latest && (latest.compatible_providers?.length ?? 0) > 0);
                  const sec = latest?.approval_status ?? "pending";
                  const isApprovedSec = sec === "approved" || sec === "verified";
                  const isActive = pkg.status === "active";

                  return (
                    <Surface key={pkg.id} className="flex flex-col justify-between gap-4">
                      <div className="space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Badge intent="neutral">
                            {categoryLabel(
                              classifySkillCategory({
                                ...pkg,
                                supported_roles: latest?.supported_roles,
                              })
                            )}
                          </Badge>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {isSupported && isApprovedSec ? (
                              <Badge intent={isActive ? "success" : "neutral"}>
                                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>{isActive ? "Active & compatible" : "Ready (disabled)"}</span>
                              </Badge>
                            ) : (
                              <Badge intent="attention">
                                <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                                <span>{isApprovedSec ? "Compatibility unverified" : `Security review: ${sec}`}</span>
                              </Badge>
                            )}
                          </div>
                        </div>

                        <div>
                          <h3 className="text-[16px] font-semibold text-[var(--color-text)]">{pkg.name}</h3>
                          <p className="mt-1 text-[13px] leading-relaxed text-[var(--color-text-muted)]">
                            {pkg.description || "Custom workspace instructions package."}
                          </p>
                        </div>

                        {latest ? (
                          <details className="text-[13px] text-[var(--color-text-muted)]">
                            <summary className="cursor-pointer">Package files ({packageFiles.length})</summary>
                            <ul className="mt-2 max-h-36 list-disc space-y-1 overflow-y-auto break-all pl-5">
                              {packageFiles.map((path) => <li key={path}>{path}</li>)}
                            </ul>
                            <a className="mt-2 inline-block underline"
                              href={`/api/v1/skills/${encodeURIComponent(pkg.id)}/download?version_id=${encodeURIComponent(latest.id)}`} download>
                              Download complete package
                            </a>
                          </details>
                        ) : null}
                        {latest?.security_warnings && latest.security_warnings.length > 0 ? (
                          <div className="rounded-[8px] border border-[var(--color-border-warning)] bg-[var(--color-warning-soft)] p-2.5 text-[12px] text-[var(--color-warning-ink)]">
                            <div className="flex items-center gap-1.5 font-semibold">
                              <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Security inspection notice</span>
                            </div>
                            <p className="mt-0.5">
                              {latest.security_warnings[0]?.message || latest.security_warnings[0]?.code}
                            </p>
                          </div>
                        ) : null}
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)] pt-3">
                        <span className="text-[12px] text-[var(--color-text-muted)]">
                          Scope: {pkg.scope} · Role: {(latest?.supported_roles ?? []).join(", ") || "All"}
                        </span>
                        <div className="flex items-center gap-2">
                          {isAdmin && latest?.approval_status === "approved" ? (
                            <Button variant="outline" size="sm" onClick={() => openReview({ ...latest, package_name: pkg.name })}>
                              Review approval
                            </Button>
                          ) : null}
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => dryRunMutation.mutate(pkg)}
                            pending={dryRunMutation.isPending}
                          >
                            <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
                            <span>Test</span>
                          </Button>
                          {canProduce && latest ? (
                            <Button variant="outline" size="sm" onClick={() => setEvaluationVersion({ ...latest, package_name: pkg.name })}>
                              Evaluate
                            </Button>
                          ) : null}
                          {canProduce ? (
                            <Button
                              variant={isActive ? "outline" : "primary"}
                              size="sm"
                              disabled={!isActive && (!isSupported || !isApprovedSec)}
                              onClick={() =>
                                toggleStateMutation.mutate({
                                  pkgId: pkg.id,
                                  status: isActive ? "disabled" : "active",
                                })
                              }
                            >
                              {isActive ? "Disable" : "Enable"}
                            </Button>
                          ) : null}
                        </div>
                      </div>
                    </Surface>
                  );
                })}
              </div>
            </section>
          ) : null}

          <section className="space-y-3">
            <h2 className="text-[18px] font-semibold text-[var(--color-text)]">
              Built-in verified skills ({filteredBuiltIn.length})
            </h2>
            {filteredBuiltIn.length === 0 ? (
              <EmptyState
                compact
                icon={<Sparkles className="h-5 w-5" aria-hidden="true" />}
                title="No skills match that filter"
                description="Choose another creative purpose or clear your search filter."
                action={
                  <Button
                    variant="outline"
                    onClick={() => {
                      setCategory("all");
                      setSearch("");
                    }}
                  >
                    Show all skills
                  </Button>
                }
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
                {filteredBuiltIn.map((skill) => (
                  <Surface key={skill.id} className="flex flex-col justify-between gap-4">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge intent="brand">{categoryLabel(classifySkillCategory(skill))}</Badge>
                        <Badge intent={skill.runtime_status === "blocked_review" ? "attention" : "success"}>
                          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>{skill.upstream ? "Original package" : "Verified"} · v{skill.version}</span>
                        </Badge>
                      </div>
                      <h3 className="text-[16px] font-semibold text-[var(--color-text)]">{skill.name}</h3>
                      <p className="text-[13px] leading-relaxed text-[var(--color-text-muted)]">
                        {skill.description}
                      </p>
                    </div>
                    <div className="space-y-2 border-t border-[var(--color-border)] pt-3 text-[12px] text-[var(--color-text-muted)]">
                      <div>
                        Supported engines:{" "}
                        <span className="font-medium text-[var(--color-text)]">
                          {(skill.compatible_providers ?? []).join(", ") || "All video engines"}
                        </span>
                      </div>
                      {skill.upstream ? (
                        <div className="space-y-2">
                          <p>{skill.upstream.license} · {skill.file_manifest?.length ?? 1} files</p>
                          <p>{skill.runtime_status === "blocked_review"
                            ? "Agent use is blocked by security review. " + (skill.runtime_note ?? "")
                            : skill.runtime_note}</p>
                          <div className="flex flex-wrap gap-x-3">
                            <a className="underline" href={`/api/v1/skills/built-in/${encodeURIComponent(skill.id)}/download`} download>
                              Download original package
                            </a>
                            <a className="underline" href={skill.upstream.url} target="_blank" rel="noreferrer">
                              Upstream skill
                            </a>
                          </div>
                        </div>
                      ) : <div>Publisher: {skill.publisher}</div>}
                    </div>
                  </Surface>
                ))}
              </div>
            )}
          </section>

          {dryRunResult ? (
            <Surface className="space-y-3 border-[var(--color-info)]">
              <div className="flex items-center justify-between">
                <h3 className="text-[15px] font-semibold text-[var(--color-text)]">
                  Dry-run result: {dryRunResult.name}
                </h3>
                <Badge intent={dryRunResult.result.provider_compatible && dryRunResult.result.role_supported ? "success" : "attention"}>
                  {dryRunResult.result.provider_compatible && dryRunResult.result.role_supported
                    ? "Compatible"
                    : "Incompatible"}
                </Badge>
              </div>
              <p className="text-[13px] text-[var(--color-text-muted)]">{dryRunResult.result.advisory_note}</p>
              {dryRunResult.result.security_warnings.length > 0 ? (
                <ul className="list-disc pl-5 text-[13px] text-[var(--color-text)]">
                  {dryRunResult.result.security_warnings.map((w, i) => (
                    <li key={i}>{w.message || w.code}</li>
                  ))}
                </ul>
              ) : null}
              {isAdmin ? (
                <DiagnosticsPanel title="Full compatibility output" data={dryRunResult.result} />
              ) : null}
            </Surface>
          ) : null}
        </div>
      )}

      {sourceOpen && identity ? (
        <SkillSourceImport workspaceId={identity.workspace_id} onClose={() => setSourceOpen(false)} />
      ) : null}
      {evaluationVersion && identity ? (
        <PaidIntelligenceDialog subject={{ kind: "skill", packageId: evaluationVersion.package_id, versionId: evaluationVersion.id }}
          name={evaluationVersion.package_name}
          workspaceId={identity.workspace_id} onClose={() => setEvaluationVersion(null)} />
      ) : null}
      <Dialog open={Boolean(reviewVersion)} onOpenChange={(open) => {
        if (!open && !reviewMutation.isPending) setReviewVersion(null);
      }}>
        {reviewVersion ? (
          <DialogContent title={`Review ${reviewVersion.package_name}`} description="Your decision applies to this exact package hash.">
            <div className="space-y-3">
              <p className="break-all font-mono text-xs">{reviewVersion.package_sha256}</p>
              <p className="text-sm">Execution policy · {reviewVersion.execution_policy === "motion_v1" ? "Approval allows motion.avs to generate 61 easing samples for the video coder. No network, file access or shell commands." : reviewVersion.execution_policy}</p>
              <ul className="list-disc pl-5 text-sm">
                {reviewVersion.file_manifest.map((file) => <li key={file}>{file}</li>)}
              </ul>
              {reviewVersion.security_warnings.map((warning, index) => (
                <p key={index} className="text-sm">{warning.message}</p>
              ))}
              <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words text-xs">{reviewVersion.instructions}</pre>
              <FormField label="Review reason">
                {({ id }) => (
                  <Input id={id} value={reviewReason} maxLength={1000} onChange={(event) => setReviewReason(event.target.value)} />
                )}
              </FormField>
              {reviewMutation.error ? <ErrorState error={reviewMutation.error} /> : null}
              <DialogFooter>
                {(reviewVersion.approval_status === "approved"
                  ? ["revoked"] as const
                  : reviewVersion.approval_status === "flagged"
                    ? ["rejected"] as const
                    : ["rejected", "approved"] as const
                ).map((decision) => (
                  <Button key={decision} variant={decision === "approved" ? "primary" : "outline"}
                    disabled={!reviewReason.trim() || reviewMutation.isPending}
                    onClick={() => reviewMutation.mutate({ version: reviewVersion, decision })}
                  >
                    {{ approved: "Approve version", rejected: "Reject version", revoked: "Revoke approval" }[decision]}
                  </Button>
                ))}
              </DialogFooter>
            </div>
          </DialogContent>
        ) : null}
      </Dialog>

      <Dialog open={importOpen} onOpenChange={(open) => {
        if (importMutation.isPending) return;
        setImportOpen(open);
        if (!open) {
          setSkillUpload(null);
          importMutation.reset();
        }
      }}>
        <DialogContent title="Import skill package" description="Use a ZIP or folder to include references and other files. After review, agents can use the instructions and supported text references. Scripts are kept for download.">
          <form className="space-y-4" onSubmit={(event) => {
            event.preventDefault();
            if (skillUpload) importMutation.mutate(skillUpload);
          }}>
            <FormField label="Skill file" helper="Maximum upload size is 2 MB.">
              {({ id }) => (
                <Input id={id} type="file" accept=".md,.zip" disabled={importMutation.isPending}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    setSkillUpload(file ? { file } : null);
                    importMutation.reset();
                  }} />
              )}
            </FormField>
            <FormField label="Skill folder" helper="Select the folder containing SKILL.md.">
              {({ id }) => (
                <Input id={id} type="file" webkitdirectory="" multiple disabled={importMutation.isPending}
                  onChange={(event) => {
                    const folder = Array.from(event.target.files ?? []);
                    setSkillUpload(folder.length ? { folder } : null);
                    importMutation.reset();
                  }} />
              )}
            </FormField>
            {skillUpload ? (
              <p className="text-sm">Selected · {"file" in skillUpload ? skillUpload.file.name : `${skillUpload.folder.length} folder files`}</p>
            ) : null}
            {importMutation.error ? <ErrorState error={importMutation.error} /> : null}
            <DialogFooter>
              <Button type="submit" disabled={!skillUpload} pending={importMutation.isPending}>Import package</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent
          title="Create custom creative skill"
          description="Write reusable Markdown instructions for screenwriters or video coding agents."
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              createMutation.mutate();
            }}
            className="space-y-4"
          >
            <FormField label="Skill name">
              {({ id }) => (
                <Input
                  id={id}
                  required
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="Editorial Documentary Pacing"
                />
              )}
            </FormField>
            <FormField label="Slug identifier" helper="Lowercase letters, numbers, and hyphens only.">
              {({ id }) => (
                <Input
                  id={id}
                  required
                  value={newSlug}
                  onChange={(e) => setNewSlug(e.target.value)}
                  placeholder="editorial-documentary-pacing"
                />
              )}
            </FormField>
            <FormField label="Target AI stage">
              {({ id }) => (
                <SelectNative
                  id={id}
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as "screenwriter" | "video_coder")}
                >
                  <option value="video_coder">Video coding agent (visual authoring)</option>
                  <option value="screenwriter">Screenwriter</option>
                </SelectNative>
              )}
            </FormField>
            <FormField label="What improves">
              {({ id }) => (
                <Input
                  id={id}
                  required
                  value={newDescription}
                  onChange={(e) => setNewDescription(e.target.value)}
                  placeholder="Enforces calm caption typography and 15% breathing margin."
                />
              )}
            </FormField>
            <FormField label="Skill instructions (Markdown)">
              {({ id }) => (
                <Textarea
                  id={id}
                  required
                  rows={4}
                  value={newInstructions}
                  onChange={(e) => setNewInstructions(e.target.value)}
                  placeholder="Use slow ease-out transitions and keep lower-third titles under 6 words."
                />
              )}
            </FormField>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" pending={createMutation.isPending} pendingText="Saving...">
                Save custom skill
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
