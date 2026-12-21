import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, ExternalLink, FlaskConical, KeyRound, ShieldCheck, Trash2 } from "lucide-react";
import {
  request,
  safeExternal,
  type Account,
  type Connection,
} from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { formatDateTime } from "../../lib/time";
import { Badge } from "../../design-system/components/Badge";
import { Button } from "../../design-system/components/Button";
import { Input } from "../../design-system/components/Input";
import { Sheet, SheetContent } from "../../design-system/components/Sheet";
import { StatusBadge } from "../../design-system/components/StatusBadge";
import { Surface } from "../../design-system/components/Surface";
import { ConfirmAction } from "../../design-system/patterns/ConfirmAction";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";
import {
  extractCapabilityTags,
  extractModelIds,
  getProviderMetaInfo,
  presentNormalizedProviderStatus,
  type EnrichedProvider,
} from "./connections-types";

export interface ProviderSetupSheetProps {
  provider: EnrichedProvider | null;
  connection: Connection | undefined;
  oauthAccounts: Account[];
  canManage: boolean;
  onOpenChange: (open: boolean) => void;
}

export function ProviderSetupSheet({
  provider,
  connection,
  oauthAccounts,
  canManage,
  onOpenChange,
}: ProviderSetupSheetProps) {
  const qc = useQueryClient();

  const meta = provider ? getProviderMetaInfo(provider) : null;
  const statusInfo = presentNormalizedProviderStatus(provider?.status);
  const models = provider ? extractModelIds(provider) : [];
  const capTags = provider ? extractCapabilityTags(provider) : [];

  // Separate nonsecret config state from write-only secret buffers; preserved on error!
  const [nonSecretFields, setNonSecretFields] = useState<Record<string, string>>({});
  const [secretFields, setSecretFields] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<unknown>(null);
  const [lastTestMessage, setLastTestMessage] = useState<string | null>(null);
  const [confirmDisconnectId, setConfirmDisconnectId] = useState<string | null>(null);

  useEffect(() => {
    if (!provider) return;
    setNonSecretFields({});
    setSecretFields({});
    setFormError(null);
    setLastTestMessage(null);
  }, [provider?.provider_id]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!provider || !meta) return;
      const credentials: Record<string, string> = {};
      for (const spec of meta.fields) {
        const val =
          spec.kind === "secret"
            ? (secretFields[spec.key] ?? "").trim()
            : (nonSecretFields[spec.key] ?? "").trim();
        if (spec.required && !val && !connection) {
          throw new Error(`Enter a valid value for ${spec.label}.`);
        }
        if (val) {
          credentials[spec.key] = val;
        }
      }
      if (Object.keys(credentials).length === 0) {
        throw new Error("Enter credentials or configuration fields before saving.");
      }
      return request("/connections", {
        method: "POST",
        body: { provider_id: provider.provider_id, credentials },
      });
    },
    onSuccess: () => {
      // Clear ONLY sensitive memory after confirmed server acceptance; preserve drawer clarity
      setSecretFields({});
      setFormError(null);
      toast.success(`${provider?.label} credentials saved. Run Test connection to verify live availability.`);
      void qc.invalidateQueries({ queryKey: queryKeys.connectionsRoot() });
      void qc.invalidateQueries({ queryKey: queryKeys.readiness() });
    },
    onError: (err) => {
      // Critical UX guarantee: keep nonSecretFields intact on failed submit
      setFormError(err);
    },
  });

  const testMutation = useMutation({
    mutationFn: async () => {
      if (!connection) {
        throw new Error("Save credentials first before testing this connection.");
      }
      return request<{ status?: string; reason?: string; checked_at?: string }>(
        `/connections/${encodeURIComponent(connection.id)}/test`,
        { method: "POST" }
      );
    },
    onSuccess: (res) => {
      setFormError(null);
      const checkedNote = res.checked_at ? `Verified at ${formatDateTime(res.checked_at)}` : "Connection check passed";
      setLastTestMessage(res.reason || checkedNote);
      toast.success(`${provider?.label} verified cleanly.`);
      void qc.invalidateQueries({ queryKey: queryKeys.connectionsRoot() });
      void qc.invalidateQueries({ queryKey: queryKeys.readiness() });
    },
    onError: (err) => {
      // Keep current inputs untouched when verification fails
      setFormError(err);
    },
  });

  const deleteConnectionMutation = useMutation({
    mutationFn: (connId: string) =>
      request(`/connections/${encodeURIComponent(connId)}`, { method: "DELETE" }),
    onSuccess: () => {
      setConfirmDisconnectId(null);
      setSecretFields({});
      toast.info(`${provider?.label} credentials removed.`);
      void qc.invalidateQueries({ queryKey: queryKeys.connectionsRoot() });
      void qc.invalidateQueries({ queryKey: queryKeys.readiness() });
    },
    onError: (err) => setFormError(err),
  });

  const oauthStartMutation = useMutation({
    mutationFn: async (platform: "youtube" | "instagram") => {
      const result = await request<{ authorization_url: string }>(
        `/publish-accounts/${platform}/connect`,
        { method: "POST" }
      );
      const url = new URL(result.authorization_url);
      const expectedOrigin =
        platform === "youtube" ? "https://accounts.google.com" : "https://www.instagram.com";
      if (url.origin !== expectedOrigin) {
        throw new Error(`Studio received an unexpected authorization URL origin for ${platform}.`);
      }
      window.location.assign(url.href);
    },
    onError: (err) => setFormError(err),
  });

  const disconnectAccountMutation = useMutation({
    mutationFn: (accountId: string) =>
      request(`/publish-accounts/${encodeURIComponent(accountId)}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.info("Publishing channel disconnected.");
      void qc.invalidateQueries({ queryKey: queryKeys.publishingRoot() });
      void qc.invalidateQueries({ queryKey: queryKeys.connectionsRoot() });
    },
    onError: (err) => setFormError(err),
  });

  const docUrl = safeExternal(provider?.documentation_url);
  const matchingAccounts = meta?.oauthPlatform
    ? oauthAccounts.filter(
        (acc) => (acc.platform ?? acc.provider ?? "").toLowerCase() === meta.oauthPlatform
      )
    : [];

  return (
    <>
      <Sheet open={Boolean(provider)} onOpenChange={onOpenChange}>
        <SheetContent
          side="right"
          title={provider?.label ?? "Configure provider"}
          description={meta?.role ?? provider?.reason ?? "Manage credentials and check service readiness."}
        >
          {!provider || !meta ? null : (
            <div className="space-y-5">
              {/* Current status card */}
              <Surface muted padded="sm" className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <StatusBadge
                    status={provider.status}
                    labelOverride={statusInfo.label}
                    intentOverride={statusInfo.intent}
                  />
                  {typeof provider.verification?.checked_at === "string" ? (
                    <span className="text-[12px] text-[var(--color-text-muted)]">
                      Last check: {formatDateTime(provider.verification.checked_at)}
                    </span>
                  ) : null}
                </div>
                <p className="text-[13px] text-[var(--color-text)]">
                  {provider.reason || statusInfo.detail}
                </p>
                {provider.credential_source === "environment" ? (
                  <p className="text-[12px] font-medium text-[var(--color-info-ink)]">
                    Environment-managed credentials are active on this host.
                  </p>
                ) : null}
                {lastTestMessage ? (
                  <div className="flex items-center gap-1.5 rounded-[6px] border border-[var(--color-border-success)] bg-[var(--color-success-soft)] px-2.5 py-1.5 text-[12px] text-[var(--color-success-ink)]">
                    <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{lastTestMessage}</span>
                  </div>
                ) : null}
              </Surface>

              {formError ? (
                <ErrorState error={formError} />
              ) : null}

              {/* Walkthrough instructions */}
              {meta.setupSteps.length > 0 ? (
                <div className="space-y-2">
                  <h3 className="text-[14px] font-semibold text-[var(--color-text)]">Setup steps</h3>
                  <ol className="list-decimal space-y-1 pl-5 text-[13px] text-[var(--color-text-muted)]">
                    {meta.setupSteps.map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ol>
                </div>
              ) : null}

              {/* OAuth flow for YouTube / Instagram */}
              {meta.oauthPlatform ? (
                <div className="space-y-3 rounded-[10px] border border-[var(--color-border)] p-4">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-[14px] font-semibold text-[var(--color-text)]">
                      Connected {meta.oauthPlatform === "youtube" ? "YouTube" : "Instagram"} channels
                    </h3>
                    {canManage ? (
                      <Button
                        variant="primary"
                        size="sm"
                        pending={oauthStartMutation.isPending}
                        pendingText="Redirecting..."
                        onClick={() => oauthStartMutation.mutate(meta.oauthPlatform!)}
                      >
                        Connect via OAuth
                      </Button>
                    ) : null}
                  </div>
                  {matchingAccounts.length === 0 ? (
                    <p className="text-[13px] text-[var(--color-text-muted)]">
                      No channel authorized yet. Connecting enables direct publishing while video creation & download always work without it.
                    </p>
                  ) : (
                    <div className="divide-y divide-[var(--color-border)] rounded-[8px] border border-[var(--color-border)]">
                      {matchingAccounts.map((acc) => (
                        <div key={acc.id} className="flex items-center justify-between gap-2 p-2.5 text-[13px]">
                          <div className="min-w-0">
                            <p className="truncate font-medium text-[var(--color-text)]">
                              {acc.label || acc.name || acc.id}
                            </p>
                            <p className="text-[12px] text-[var(--color-text-muted)]">{acc.status}</p>
                          </div>
                          {canManage ? (
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label={`Disconnect ${acc.label || acc.name || "channel"}`}
                              onClick={() => disconnectAccountMutation.mutate(acc.id)}
                            >
                              Disconnect
                            </Button>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : null}

              {/* Credential configuration form */}
              {!meta.noCredentialsNeeded && meta.fields.length > 0 ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    saveMutation.mutate();
                  }}
                  autoComplete="off"
                  className="space-y-4 rounded-[10px] border border-[var(--color-border)] p-4"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <KeyRound className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                      <h3 className="text-[14px] font-semibold text-[var(--color-text)]">
                        {connection ? "Update credentials" : "Connect credentials"}
                      </h3>
                    </div>
                    {connection ? <Badge intent="neutral">Stored encrypted on server</Badge> : null}
                  </div>

                  {!canManage ? (
                    <p className="text-[13px] text-[var(--color-text-muted)]">
                      Only workspace administrators can add or test provider credentials.
                    </p>
                  ) : (
                    <>
                      {meta.fields.map((field) => {
                        const isSecret = field.kind === "secret";
                        const value = isSecret
                          ? secretFields[field.key] ?? ""
                          : nonSecretFields[field.key] ?? "";
                        return (
                          <FormField
                            key={field.key}
                            label={field.label}
                            optional={!field.required}
                            helper={
                              isSecret && connection
                                ? `${field.helper ?? "Encrypted on server."} Leave blank to keep the existing secret.`
                                : field.helper
                            }
                          >
                            {({ id, describedBy }) => (
                              <Input
                                id={id}
                                aria-describedby={describedBy}
                                type={isSecret ? "password" : field.kind === "url" ? "url" : "text"}
                                value={value}
                                autoComplete="off"
                                spellCheck={false}
                                placeholder={
                                  isSecret && connection ? "•••••••• (saved securely)" : field.placeholder
                                }
                                onChange={(e) => {
                                  const next = e.target.value;
                                  if (isSecret) {
                                    setSecretFields((prev) => ({ ...prev, [field.key]: next }));
                                  } else {
                                    setNonSecretFields((prev) => ({ ...prev, [field.key]: next }));
                                  }
                                }}
                              />
                            )}
                          </FormField>
                        );
                      })}

                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        <Button
                          type="submit"
                          variant="primary"
                          pending={saveMutation.isPending}
                          pendingText="Saving..."
                        >
                          Save credentials
                        </Button>
                        {connection ? (
                          <Button
                            type="button"
                            variant="outline"
                            onClick={() => testMutation.mutate()}
                            pending={testMutation.isPending}
                            pendingText="Testing..."
                          >
                            <FlaskConical className="h-4 w-4" aria-hidden="true" />
                            <span>Test connection</span>
                          </Button>
                        ) : null}
                        {connection ? (
                          <Button
                            type="button"
                            variant="dangerOutline"
                            size="sm"
                            onClick={() => setConfirmDisconnectId(connection.id)}
                          >
                            <Trash2 className="h-4 w-4" aria-hidden="true" />
                            <span>Remove</span>
                          </Button>
                        ) : null}
                      </div>
                    </>
                  )}
                </form>
              ) : null}

              {/* Capabilities & supported models */}
              {(capTags.length > 0 || models.length > 0) ? (
                <div className="space-y-3 rounded-[10px] border border-[var(--color-border)] bg-[var(--color-surface-subtle)] p-4">
                  <div className="flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-[var(--color-primary)]" aria-hidden="true" />
                    <h3 className="text-[14px] font-semibold text-[var(--color-text)]">
                      Supported capabilities & models
                    </h3>
                  </div>
                  {capTags.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {capTags.map((tag) => (
                        <Badge key={tag} intent="neutral">
                          {tag}
                        </Badge>
                      ))}
                    </div>
                  ) : null}
                  {models.length > 0 ? (
                    <div className="space-y-1">
                      <p className="text-[12px] font-medium text-[var(--color-text-muted)]">
                        Authorized catalog models ({models.length}):
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {models.slice(0, 12).map((mdl) => (
                          <Badge key={mdl} intent="brand">
                            {mdl}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  ) : null}
                </div>
              ) : null}

              {docUrl ? (
                <a
                  href={docUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 text-[13px] font-medium text-[var(--color-primary)] hover:underline"
                >
                  <span>Official provider documentation</span>
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                </a>
              ) : null}
            </div>
          )}
        </SheetContent>
      </Sheet>

      <ConfirmAction
        open={Boolean(confirmDisconnectId)}
        onOpenChange={(open) => !open && setConfirmDisconnectId(null)}
        title={`Remove ${provider?.label ?? "provider"} credentials?`}
        description="Removing credentials immediately stops new work configured to use this provider."
        consequence="Running jobs with external references may pause until another compatible provider is configured."
        confirmLabel="Remove credentials"
        destructive
        pending={deleteConnectionMutation.isPending}
        onConfirm={() => {
          if (confirmDisconnectId) deleteConnectionMutation.mutate(confirmDisconnectId);
        }}
      />
    </>
  );
}
