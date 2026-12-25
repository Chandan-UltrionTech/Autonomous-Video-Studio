import { useMutation, useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "../../lib/api-client";
import { Surface } from "../../design-system/components/Surface";

interface Operations {
  admin: boolean;
  brand_name?: string;
  logo_sha256?: string;
  profile:Record<string,boolean> | null;
  members: {id:string; email:string}[];
  approver:string | null;
  reviewers:string[];
  allowed_accounts:string[];
  accounts:{id:string; name:string; platform:string; remote_account_id:string; status:string}[];
  releases: {creative_key:string; bank_id:string | null; pillar:number | null}[];
  calendar: {start_hour:number; end_hour:number; holidays:string[]; workdays:number[]} | null;
  owner:string | null;
  backup:string | null;
  next_page?: Record<string,string> | null;
  enquiries: {id:string; revision:number; contact_ref:string; owner_user_id:string | null;
    backup_user_id:string | null; reply_due_utc:string; first_replied_at_utc:string | null}[];
  incidents: {id:string; bank_id:string|null; resolution:string|null; evidence_ref:string|null; environment:string; issue_date:string; platform:string; symptom:string; minutes_lost:number; fixed:boolean}[];
}

export function useOperations(id:string) {
  return useInfiniteQuery({
    queryKey:["campaigns",id,"operations"], enabled:Boolean(id),
    initialPageParam: "",
    queryFn:({pageParam})=>request<Operations>(`/campaigns/${encodeURIComponent(id)}/operations${pageParam}`),
    getNextPageParam: page=>page.next_page ? "?" + new URLSearchParams(page.next_page) : undefined,
    select: ({pages})=>({
      ...pages[0],
      enquiries: pages.flatMap(page=>page.enquiries),
      releases: pages.flatMap(page=>page.releases),
      incidents: pages.flatMap(page=>page.incidents),
    }),
  });
}

export function OperationsPanel({id, data}:{id:string; data:Operations}) {
  const client = useQueryClient();
  const base = `/campaigns/${encodeURIComponent(id)}`;
  const save = useMutation({
    mutationFn: ({path, body}:{path:string;body:Record<string,unknown>}) =>
      request(path, {method:path.endsWith("/incidents") ? "POST" : "PATCH", body, idempotencyKey:crypto.randomUUID()}),
    onSuccess:()=>client.invalidateQueries({queryKey:["campaigns",id]}),
  });
  const calendar = data.calendar ?? {start_hour:9,end_hour:18,holidays:[],workdays:[0,1,2,3,4]};
  const checks = {bio:"Bio", website:"Website", contact_path:"Contact path",
    free_call:"Free 20-minute call", pinned_post:"Pinned Pillar 1 post"};
  const member = (name:string, selected:string|null) => (
    <label>{name} <select name={name} defaultValue={selected ?? ""}>
      <option value="">Unassigned</option>
      {data.members.map(m=><option key={m.id} value={m.id}>{m.email}</option>)}
    </select></label>
  );
  return <Surface padded="md" className="space-y-4 text-sm">
    {data.admin && data.brand_name === "Ultrion Tech" && <details>
      <summary>Ultrion Tech logo · {data.logo_sha256 ? "saved" : "missing"}</summary>
      <form className="grid gap-2 py-3" onSubmit={event => {
        event.preventDefault();
        const file = new FormData(event.currentTarget).get("logo");
        if (!(file instanceof File) || !file.size) return;
        const reader = new FileReader();
        reader.onload = () => save.mutate({path:base+"/policy", body:{logo_png:String(reader.result).split(",")[1]}});
        reader.readAsDataURL(file);
      }}>
        <label>Official black logo · transparent PNG up to 96 KiB
          <input required type="file" name="logo" accept="image/png" className="block max-w-full"
            onChange={e => e.target.setCustomValidity((e.target.files?.[0]?.size ?? 0) > 98304 ? "PNG exceeds 96 KiB" : "")} />
        </label>
        <p>New campaign renders and cuts use a white backing. Replacing the logo invalidates pending approvals.</p>
        {data.logo_sha256 && <p className="break-all">SHA-256 {data.logo_sha256}</p>}
        <button disabled={save.isPending} className="underline">Save campaign logo</button>
      </form>
    </details>}
    <details>
      <summary>Profile readiness · {Object.keys(checks).filter(k=>data.profile?.[k]).length}/5 confirmed</summary>
      <form className="grid gap-2 py-3" onSubmit={event=>{
        event.preventDefault();
        const f=new FormData(event.currentTarget);
        save.mutate({path:base+"/policy",body:{profile_readiness:Object.fromEntries(Object.keys(checks).map(k=>[k,f.has(k)]))}});
      }}>
        <p>Manual checks only. Saving does not connect or edit an account.</p>
        {Object.entries(checks).map(([k,label])=><label key={k}>
          <input type="checkbox" name={k} disabled={!data.admin} defaultChecked={data.profile?.[k] ?? false} /> {label}</label>)}
        {data.admin && <button className="underline" disabled={save.isPending}>Save profile checks</button>}
      </form>
    </details>
    {data.admin && <details>
      <summary>Release reviewer and destination accounts</summary>
      <form className="grid gap-3 py-3" onSubmit={event=>{
        event.preventDefault();
        const form=new FormData(event.currentTarget);
        save.mutate({path:base+"/policy",body:{approver_user_id:form.get("reviewer"),allowed_account_ids:form.getAll("account")}});
      }}>
        <label>Designated reviewer <select name="reviewer" required defaultValue={data.approver ?? ""}>
          <option value="">Choose the authorised reviewer</option>
          {data.members.filter(m=>data.reviewers.includes(m.id)).map(m=><option key={m.id} value={m.id}>{m.email}</option>)}
        </select></label>
        <fieldset><legend>Allowed accounts</legend>
          {data.accounts.length===0 && <p>No accounts configured. Release remains blocked.</p>}
          {data.accounts.map(a=><label className="block" key={a.id}>
            <input type="checkbox" name="account" value={a.id} defaultChecked={data.allowed_accounts?.includes(a.id)} />
            {" "}{a.platform} · {a.name} · {a.remote_account_id} · {a.status}
          </label>)}
        </fieldset>
        <p>Policy changes invalidate pending approvals. Saving this form cannot publish a video.</p>
        <button disabled={save.isPending || !data.reviewers.length} className="underline">Save release policy</button>
      </form>
    </details>}
    <h2 className="font-semibold">Enquiry follow-up · IST</h2>
    {!data.owner && <p>Default reply owner unassigned.</p>}
    {!data.backup && <p>Backup unassigned.</p>}
    {!data.calendar && <p>Using default business hours of 09:00–18:00 IST, Monday to Friday.</p>}
    {data.admin && <details>
      <summary>Reply team and business hours</summary>
      <form className="grid gap-3 py-3 sm:grid-cols-2" onSubmit={event=>{
        event.preventDefault();
        const f = new FormData(event.currentTarget);
        save.mutate({path:base+"/policy",body:{
          reply_owner_user_id:f.get("Owner") || null, reply_backup_user_id:f.get("Backup") || null,
          business_calendar:{start_hour:Number(f.get("open")), end_hour:Number(f.get("close")),
            holidays:String(f.get("holidays")).split(",").map(v=>v.trim()).filter(Boolean),
            workdays:f.getAll("weekday").map(Number)},
        }});
      }}>
        {member("Owner",data.owner)}{member("Backup",data.backup)}
        <label>Opening hour <input type="number" name="open" min="0" max="22" defaultValue={calendar.start_hour} required /></label>
        <label>Closing hour <input type="number" name="close" min="1" max="23" defaultValue={calendar.end_hour} required /></label>
        <fieldset className="flex flex-wrap gap-2"><legend>Working days</legend>
          {["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map((d,i)=>
            <label key={d}><input type="checkbox" name="weekday" value={i} defaultChecked={calendar.workdays.includes(i)} /> {d}</label>)}
        </fieldset>
        <label>Holidays (YYYY-MM-DD, comma separated) <input name="holidays" defaultValue={calendar.holidays.join(", ")} /></label>
        <button className="underline" disabled={save.isPending}>Save reply policy</button>
      </form>
    </details>}
    {data.enquiries.map(e=><form className="flex flex-wrap items-center gap-3 border-t py-3" key={e.id+":"+e.revision} onSubmit={event=>{
      event.preventDefault();
      const f = new FormData(event.currentTarget);
      save.mutate({path:"/enquiries/"+e.id, body:{expected_revision:e.revision,changes:{
        owner_user_id:f.get("Assigned to") || null, backup_user_id:f.get("Alternate") || null,
        ...(f.get("reply") ? {first_replied_at_utc:f.get("reply")+":00+05:30"} : {}),
      }}});
    }}>
      <strong>{e.contact_ref}</strong>
      {member("Assigned to",e.owner_user_id)}{member("Alternate",e.backup_user_id)}
      <span>{e.first_replied_at_utc ? "Replied" : "Due"} {new Date(e.first_replied_at_utc || e.reply_due_utc).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"})}</span>
      {!e.first_replied_at_utc && <label>First reply (IST) <input type="datetime-local" name="reply" /></label>}
      <button className="underline" disabled={save.isPending}>Save follow-up</button>
    </form>)}
    <h2 className="font-semibold">Incident register</h2>
    <form className="flex flex-wrap items-center gap-3" onSubmit={event=>{
      event.preventDefault();
      const form=event.currentTarget;
      const f=new FormData(form);
      save.mutate({path:base+"/incidents", body:{issue_date:f.get("date"),platform:f.get("platform"),
        bank_id:f.get("bank") || null, resolution:f.get("resolution") || null, evidence_ref:f.get("evidence") || null,
        symptom:f.get("symptom"),minutes_lost:Number(f.get("minutes")),fixed:f.has("fixed"),environment:"offline"}},
        {onSuccess:()=>form.reset()});
    }}>
      <label>Issue date <input name="date" type="date" required /></label>
      <label>Platform <input name="platform" maxLength={40} required /></label>
      <label>Bank ID <input name="bank" maxLength={16} /></label>
      <label>Resolution <input name="resolution" maxLength={500} /></label>
      <label>Evidence reference <input name="evidence" maxLength={120} /></label>
      <label>Symptom <input name="symptom" maxLength={1000} required /></label>
      <label>Minutes lost <input type="number" min="0" name="minutes" required /></label>
      <label><input type="checkbox" name="fixed" /> Fixed</label>
      <button className="underline" disabled={save.isPending}>Log incident</button>
    </form>
    {data.incidents.map(i=><p key={i.id}>{i.environment} · {i.issue_date} · {i.bank_id ?? "General"} · {i.platform} · {i.symptom} · {i.minutes_lost} min · {i.fixed ? "Fixed" : "Open"}
      {i.resolution && " · "+i.resolution}{i.evidence_ref && " · "+i.evidence_ref}</p>)}
    {save.isError && <p role="alert">{save.error.message}</p>}
    {save.isSuccess && <p role="status">Changes saved</p>}
  </Surface>;
}
