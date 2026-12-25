import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "../../lib/api-client";

interface Recording {
  id: string;
  label: string;
  sha256: string;
  duration_ms: number;
  url: string;
}
interface Span {
  id: string;
  source_sha256: string;
  in_ms: number;
  out_ms: number;
  claim: string;
  clearance_status: string;
}

export function RecordingReview({ideaId, bankId}:{ideaId:string; bankId:string}) {
  const qc = useQueryClient();
  const base = "/ideas/"+encodeURIComponent(ideaId);
  const [id,setId] = useState("");
  const [start,setStart] = useState(0);
  const recordings = useQuery({
    queryKey:["recordings",ideaId], queryFn:()=>request<Recording[]>(base+"/recordings"),
  });
  const spans = useQuery({
    queryKey:["evidence",ideaId], queryFn:()=>request<Span[]>(base+"/evidence-spans"),
  });
  const clip = recordings.data?.find(r=>r.id===id);
  const verify = useMutation({
    mutationFn:()=>request(base+"/verify-evidence",{method:"POST",body:[]}),
  });
  const clear = useMutation({
    mutationFn:()=>request(base+"/evidence-status",{method:"PATCH",body:{status:"cleared"}}),
    onSuccess:()=>qc.invalidateQueries({queryKey:["ideas",ideaId]}),
  });
  const save = useMutation({
    mutationFn:(form:FormData)=>{
      if (!clip) throw Error("Select a recording first.");
      return request(base+"/evidence-spans",{method:"POST",idempotencyKey:crypto.randomUUID(),body:{
        source_artifact_id:clip.id, source_sha256:clip.sha256, source_duration_ms:clip.duration_ms,
        in_ms:start, out_ms:Number(form.get("end")), feature_name:form.get("feature"),
        claim:form.get("claim"), event_tags:form.getAll("events"),
        dataset_kind:form.get("dataset"), permission_ref:form.get("permission") || null,
        clearance_status:form.has("reviewed") ? "cleared" : "pending",
      }});
    },
    onSuccess:()=>{verify.reset();return spans.refetch();},
  });
  return <section className="space-y-3 border-t py-3 text-sm">
    <h3 className="font-semibold">Recording evidence</h3>
    <p>Use an authorised working product recording. Keep personal details out of the claim. Generation stays blocked until the final footage can be checked.</p>
    <label>Project recording
      <select className="w-full" value={id} onChange={e=>{setId(e.target.value);setStart(0);verify.reset();save.reset();}}>
        <option value="">Choose a saved recording</option>
        {recordings.data?.map(r=><option key={r.id} value={r.id}>{r.label} · {r.sha256.slice(0,8)}</option>)}
      </select>
    </label>
    {recordings.data?.length===0 && <p>No authorised videos in saved projects.</p>}
    {clip && <form key={clip.id} className="grid gap-2" onSubmit={event=>{
      event.preventDefault();
      save.mutate(new FormData(event.currentTarget));
    }}>
      <video className="w-full" controls preload="metadata" src={clip.url+"#t="+start/1000} aria-label="Original recording" />
      <label>In (ms) <input type="number" min="0" max={clip.duration_ms-1} required value={start} onChange={e=>setStart(Number(e.target.value))} /></label>
      <label>Out (ms) <input type="number" name="end" min={start+1} max={clip.duration_ms} required defaultValue={clip.duration_ms} /></label>
      <label>Feature <input name="feature" required maxLength={120} /></label>
      <label>Observed claim <textarea name="claim" required maxLength={1000} /></label>
      {bankId==="S25" && <fieldset><legend>Visible in this range</legend>
        {["invoice_input","extracted_fields","uncertain_field","human_check"].map(tag=>
          <label className="block" key={tag}><input type="checkbox" name="events" value={tag} /> {tag.replaceAll("_"," ")}</label>)}
      </fieldset>}
      <label>Data <select name="dataset"><option value="fictional">Fictional</option>
        <option value="client_exception">Client exception with permission</option></select></label>
      <label>Written permission reference <input name="permission" maxLength={180} /></label>
      <label><input type="checkbox" name="reviewed" /> I reviewed the source and clear this range for reuse</label>
      <button className="underline" disabled={save.isPending}>Save evidence span</button>
    </form>}
    {spans.data?.map(s=><p key={s.id}>{s.source_sha256.slice(0,8)} · {s.in_ms}–{s.out_ms} ms · {s.clearance_status} · {s.claim}</p>)}
    <button className="underline" disabled={save.isPending || verify.isPending} onClick={()=>verify.mutate()}>Verify recording coverage</button>
    {verify.isSuccess && <p role="status">Recording coverage verified. Final frame review pending.</p>}
    {bankId === "S25" && verify.isSuccess && <button className="underline" disabled={clear.isPending}
      onClick={()=>clear.mutate()}>Clear verified footage for draft</button>}
    {[recordings.error,spans.error,save.error,verify.error,clear.error].map((err,i)=>err && <p key={i} role="alert">{err.message}</p>)}
  </section>;
}
