import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createIdempotencyKey, request } from "../../lib/api-client";
import { queryKeys } from "../../lib/query-keys";
import { Button } from "../../design-system/components/Button";
import { Dialog, DialogContent, DialogFooter } from "../../design-system/components/Dialog";
import { Input } from "../../design-system/components/Input";
import { ErrorState } from "../../design-system/patterns/ErrorState";
import { FormField } from "../../design-system/patterns/FormField";

interface SourceOperation {
  id: string;
  status: "queued" | "running" | "completed" | "failed";
  result: { version_id: string; name: string; commit: string } | null;
  error: { message: string } | null;
}

const endpoint = "/skills/import-source";

export function SkillSourceImport({ workspaceId, onClose }: { workspaceId: string; onClose: () => void }) {
  const cache = useQueryClient();
  const [key] = useState(createIdempotencyKey);
  const [source, setSource] = useState("");
  const [operationId, setOperationId] = useState("");
  const query = useQuery({
    queryKey: ["skill-source-import", workspaceId, operationId],
    enabled: Boolean(operationId),
    queryFn: ({ signal }) => request<SourceOperation>(endpoint + "/" + encodeURIComponent(operationId), { signal }),
    refetchInterval: (current) => ["completed", "failed"].includes(current.state.data?.status ?? "") ? false : 1500,
  });
  const submit = useMutation({
    mutationFn: () => request<SourceOperation>(endpoint, { method: "POST", idempotencyKey: key, body: { source: source.trim() } }),
    onSuccess: (operation) => setOperationId(operation.id),
  });
  const result = query.data;
  const importedVersion = result?.result?.version_id;
  useEffect(() => {
    if (importedVersion) void cache.invalidateQueries({ queryKey: queryKeys.skillsRoot() });
  }, [cache, importedVersion]);
  return (
    <Dialog open onOpenChange={(open) => { if (!open && !submit.isPending) onClose(); }}>
      <DialogContent title="Import from GitHub"
        description="AVS downloads the selected skill package and sends it for security review. Installer commands are read as text.">
        {operationId ? (
          <div className="space-y-3">
            <p role="status">{result?.result
              ? result.result.name + " imported for review · " + result.result.commit.slice(0, 12)
              : result?.error?.message ?? "Import queued or running."}</p>
            {query.error ? <ErrorState error={query.error} /> : null}
            <Button variant="outline" onClick={onClose}>Done</Button>
          </div>
        ) : (
          <form className="space-y-4" onSubmit={(event) => {
            event.preventDefault();
            if (source.trim()) submit.mutate();
          }}>
            <FormField label="GitHub URL or skills command" helper="For repositories with multiple skills, include --skill followed by the skill name.">
              {({ id }) => <Input id={id} required value={source} maxLength={600}
                placeholder="npx skills add owner/repository --skill skill-name" onChange={(event) => setSource(event.target.value)} />}
            </FormField>
            {submit.error ? <ErrorState error={submit.error} /> : null}
            <DialogFooter><Button type="submit" pending={submit.isPending}>Queue import</Button></DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
