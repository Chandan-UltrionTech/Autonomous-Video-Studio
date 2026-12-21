import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createIdempotencyKey, request } from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { Button } from "../../design-system/components/Button";
import { Dialog, DialogContent, DialogFooter } from "../../design-system/components/Dialog";
import { Input, SelectNative } from "../../design-system/components/Input";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";

interface ImportedSkill {
  version_id: string;
  name: string;
  commit: string;
  approval_status: string;
}

interface SkillSelection {
  choices: { path: string; source: string }[];
}

interface SourceOperation {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  result: ImportedSkill | SkillSelection | null;
  error: { message: string } | null;
}

const endpoint = "/skills/import-source";

export function SkillSourceImport({ workspaceId, onClose }: { workspaceId: string; onClose: () => void }) {
  const cache = useQueryClient();
  const attempt = useRef<{ source: string; key: string; retryOf?: string }>(null);
  const [source, setSource] = useState("");
  const [selected, setSelected] = useState("");
  const [operationId, setOperationId] = useState("");
  const query = useQuery({
    queryKey: ["skill-source-import", workspaceId, operationId],
    enabled: Boolean(operationId),
    queryFn: ({ signal }) => request<SourceOperation>(endpoint + "/" + encodeURIComponent(operationId), { signal }),
    refetchInterval: (current) => ["completed", "failed"].includes(current.state.data?.status ?? "") ? false : 1500,
  });
  const submit = useMutation({
    mutationFn: ({ source, key }: { source: string; key: string }) => request<SourceOperation>(
      endpoint, { method: "POST", idempotencyKey: key, body: { source } },
    ),
    onSuccess: (operation) => setOperationId(operation.id),
  });
  const startImport = (link: string, retryOf?: string) => {
    if (attempt.current?.source !== link || attempt.current.retryOf !== retryOf) {
      attempt.current = { source: link, key: createIdempotencyKey(), retryOf };
    }
    submit.mutate(attempt.current);
  };
  const reset = (clearLink = false) => {
    setOperationId("");
    setSelected("");
    if (clearLink) setSource("");
    attempt.current = null;
    submit.reset();
  };

  const result = query.data?.result;
  const imported = result && "version_id" in result ? result : null;
  const choices = result && "choices" in result ? result.choices : null;
  const importedVersion = imported?.version_id;
  useEffect(() => {
    if (importedVersion) void cache.invalidateQueries({ queryKey: queryKeys.skillsRoot() });
  }, [cache, importedVersion]);

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !submit.isPending) onClose(); }}>
      <DialogContent title="Import from GitHub"
        description="AVS saves the selected skill folder, including its references and scripts. After review, agents can use the instructions and supported text references. Scripts are kept for download.">
        {!operationId ? (
          <form className="space-y-4" onSubmit={(event) => {
            event.preventDefault();
            if (source.trim()) startImport(source.trim());
          }}>
            <FormField label="GitHub URL or skills command" helper="Paste a repository, skill folder, or SKILL.md link.">
              {({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} required value={source} maxLength={600}
                placeholder="https://github.com/owner/repository" onChange={(event) => setSource(event.target.value)} />}
            </FormField>
            {submit.error ? <ErrorState error={submit.error} /> : null}
            <DialogFooter><Button type="submit" pending={submit.isPending}>Continue</Button></DialogFooter>
          </form>
        ) : choices ? (
          <form className="space-y-4" onSubmit={(event) => {
            event.preventDefault();
            if (selected) startImport(selected);
          }}>
            <p role="status">This repository contains multiple skills.</p>
            <FormField label="Choose a skill">
              {({ id }) => (
                <SelectNative id={id} autoFocus required value={selected} onChange={(event) => setSelected(event.target.value)}>
                  <option value="" disabled>Select a skill</option>
                  {choices.map(({ source: link, path }) => <option key={link} value={link}>{path}</option>)}
                </SelectNative>
              )}
            </FormField>
            {submit.error ? <ErrorState error={submit.error} /> : null}
            <DialogFooter>
              <Button variant="outline" disabled={submit.isPending} onClick={() => reset()}>Change link</Button>
              <Button type="submit" pending={submit.isPending} disabled={!selected}>Import selected skill</Button>
            </DialogFooter>
          </form>
        ) : imported ? (
          <div className="space-y-3">
            <p role="status">{imported.name} imported for review · {imported.commit.slice(0, 12)}</p>
            <p>{imported.approval_status === "flagged"
              ? "AVS flagged this package during security screening and blocked it from use. See the package in Skills for the findings."
              : "You’ll find it in Skills with its review status."}</p>
            <DialogFooter>
              <Button variant="outline" onClick={() => reset(true)}>Import another</Button>
              <Button onClick={onClose}>Done</Button>
            </DialogFooter>
          </div>
        ) : query.data?.status === "failed" ? (
          <div className="space-y-3">
            <p role="alert">{query.data.error?.message ?? "The import failed. Try again or change the link."}</p>
            {submit.error ? <ErrorState error={submit.error} /> : null}
            <DialogFooter>
              <Button variant="outline" disabled={submit.isPending} onClick={() => reset()}>Change link</Button>
              <Button pending={submit.isPending} onClick={() => {
                if (attempt.current) startImport(attempt.current.source, operationId);
              }}>Try again</Button>
            </DialogFooter>
          </div>
        ) : (
          <div className="space-y-3">
            {query.error ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> : (
              <p role="status">{query.data?.status === "running" ? "Reading the repository from GitHub…" : "Waiting for the import to start…"}</p>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
