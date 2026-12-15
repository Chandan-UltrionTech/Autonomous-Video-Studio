"""Isolated design experiments; not AVS integration tests. No network or paid providers."""
from __future__ import annotations
import concurrent.futures
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import threading
from PIL import Image, ImageDraw

ROOT=Path('/mnt/data/avs_arch_lab')
ROOT.mkdir(parents=True,exist_ok=True)

def run(*cmd):
    return subprocess.run(list(cmd),check=True,capture_output=True,text=True)

def render_frame(input_image:Path,output_video:Path,filtergraph:str|None=None):
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-loop','1','-framerate','24','-t','1','-i',str(input_image)]
    if filtergraph:cmd.extend(['-vf',filtergraph])
    cmd.extend(['-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-movflags','+faststart',str(output_video)])
    run(*cmd)

def decode(video:Path,path:Path):
    run('ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(video),'-frames:v','1',str(path))

def check_circle(path:Path):
    im=Image.open(path).convert('RGB')
    points=[(i%im.width,i//im.width) for i,(r,g,b) in enumerate(im.getdata()) if r>170 and g<110 and b<110]
    x0=min(p[0] for p in points);x1=max(p[0] for p in points)
    y0=min(p[1] for p in points);y1=max(p[1] for p in points)
    return round((x1-x0+1)/(y1-y0+1),3)

img=Image.new('RGB',(360,640),(15,22,45));d=ImageDraw.Draw(img)
d.ellipse((125,230,235,340),fill=(250,50,50));d.rectangle((18,20,342,75),fill=(35,80,160));d.text((25,32),'STORY • vertical source',fill='white')
img.save(ROOT/'source_portrait.png')
img2=Image.new('RGB',(640,360),(15,22,45));d=ImageDraw.Draw(img2)
d.ellipse((85,110,195,220),fill=(250,50,50));d.rectangle((245,105,615,170),fill=(35,80,160));d.text((258,128),'STORY • landscape reflow',fill='white')
img2.save(ROOT/'recomposed_16x9_source.png')
variants=[
('portrait_master','source_portrait.png',None),
('bad_stretched_16x9','source_portrait.png','scale=640:360'),
('letterboxed_16x9','source_portrait.png','scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2'),
('recomposed_16x9','recomposed_16x9_source.png',None),
]
results=[]
for name,source,vf in variants:
    f=ROOT/f'{name}.mp4'
    render_frame(ROOT/source,f,vf)
    run('ffmpeg','-hide_banner','-loglevel','error','-i',str(f),'-f','null','-')
    probe=json.loads(run('ffprobe','-v','error','-show_entries','stream=width,height,codec_name,pix_fmt','-of','json',str(f)).stdout)['streams'][0]
    png=ROOT/f'{name}.png';decode(f,png)
    results.append({'variant':name,'width':probe['width'],'height':probe['height'],'codec':probe['codec_name'],'circle_width_height_ratio':check_circle(png),'bytes':f.stat().st_size,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()[:18]})

# Economical grouping must include all render/QA-affecting properties: same W/H alone cannot imply equivalence.
profiles=[
{'name':'ig_reels','w':360,'h':640,'fps':24,'codec':'h264','bitrate':'vbr6m','safe':'ig_v1','edit':'shared_v1'},
{'name':'yt_shorts','w':360,'h':640,'fps':24,'codec':'h264','bitrate':'vbr6m','safe':'yt_v1','edit':'shared_v1'},
{'name':'yt_standard','w':640,'h':360,'fps':24,'codec':'h264','bitrate':'vbr6m','safe':'yt_std_v1','edit':'horizontal_v1'}]
# safe overlays belong to validation unless source burn-in requires a reframe; compare effective encoded inputs separately.
def encoded_key(p):return (p['w'],p['h'],p['fps'],p['codec'],p['bitrate'],p['edit'])
groups={}
for p in profiles:groups.setdefault(encoded_key(p),[]).append(p['name'])
assert len(groups)==2
assert set(next(v for v in groups.values() if len(v)==2))=={'ig_reels','yt_shorts'}

# Difference between per-platform *source-generation* and shared authoring, using arbitrary demonstration values.
source=Decimal('3.00');per_variant=Decimal('0.35');num=3
separate=(source+per_variant)*num
shared=source+num*per_variant
assert separate==Decimal('10.05') and shared==Decimal('4.05')

# Simulate concurrent reservations under the same SQLite quota with a short write transaction.
file=ROOT/'reservation_trial.sqlite'
if file.exists():file.unlink()
conn=sqlite3.connect(file)
conn.execute('CREATE TABLE budgets (workspace TEXT PRIMARY KEY, cap_cents INTEGER, reserved_cents INTEGER)')
conn.execute('CREATE TABLE reservations (request_key TEXT PRIMARY KEY, workspace TEXT, cents INTEGER)')
conn.execute('INSERT INTO budgets VALUES (?,?,?)',('team',1000,0));conn.commit();conn.close()
start=threading.Barrier(8)
def reserve(i):
    start.wait()
    con=sqlite3.connect(file,timeout=15,isolation_level=None)
    try:
        con.execute('BEGIN IMMEDIATE')
        p=con.execute('SELECT cap_cents,reserved_cents FROM budgets WHERE workspace=?',('team',)).fetchone()
        if p[1]+180>p[0]:
            con.execute('ROLLBACK');return False
        con.execute('UPDATE budgets SET reserved_cents=reserved_cents+? WHERE workspace=?',(180,'team'))
        con.execute('INSERT INTO reservations VALUES(?,?,?)',(f'run-{i}','team',180))
        con.execute('COMMIT');return True
    finally:con.close()
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:accepted=list(pool.map(reserve,range(8)))
con=sqlite3.connect(file)
tot=con.execute('SELECT reserved_cents FROM budgets').fetchone()[0]
count=con.execute('SELECT COUNT(*) FROM reservations').fetchone()[0]
assert sum(accepted)==5 and tot==900 and count==5
con.close()

# Uncertain remote acknowledgement should *not* cause a repeat dispatch.
accepted_operations={'provider-operation-42':{'state':'submitted','external_id':None,'acceptance':'unknown'}}
action='reconcile_or_block' if accepted_operations['provider-operation-42']['acceptance']=='unknown' else 'dispatch'
assert action=='reconcile_or_block'

report={
'purpose':'isolated architecture experiments, not AVS end-to-end tests',
'video_qa':results,
'equivalent_media_groups':list(groups.values()),
'illustrative_costs':{'three_full_independent_pipelines_usd':str(separate),'one_shared_pipeline_three_outputs_usd':str(shared),'relative_savings_pct':str(((separate-shared)/separate*100).quantize(Decimal('0.01')))},
'concurrency_trial':{'threads':8,'budget_cap_cents':1000,'requested_each_cents':180,'accepted':sum(accepted),'rejected':8-sum(accepted),'reserved_cents':tot,'duplicate_request_count':0},
'unknown_provider_acceptance':'reconcile_or_block',
'conclusions':[
'Blind scale to another aspect ratio visibly distorts shapes.',
'Aspect-preserving pad preserves geometry but leaves empty margins and does not accomplish artistic landscape reflow.',
'For a new composition ratio, source-authored re-layout is needed rather than mere transcode.',
'Distinct target rows can reuse byte-identical encoding where effective media requirements are equal, even when platform QA policies differ.',
'Atomic cap check plus reservation prevents concurrent overspending in this synthetic SQLite experiment.',
'An unknown remote acceptance must stop repeated paid dispatch and trigger reconciliation.'
]}
(ROOT/'trial_results.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
