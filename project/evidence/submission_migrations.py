import os,subprocess,sys,tempfile
from pathlib import Path
from p8_claim_race import with_cluster
def run(root,dsn):
    env=dict(os.environ,DATABASE_URL=dsn,STUDIO_DATA_DIR=str(root))
    for action in ["upgrade head","check","downgrade 0022_multi_account_and_schedules","upgrade head","check"]:
        p=subprocess.run([sys.executable,"-m","alembic",*action.split()],env=env,capture_output=True,text=True)
        print("Postgres" if dsn else "SQLite",action,p.returncode,flush=True)
        if p.returncode:
            print(p.stderr[-500:].replace(dsn,"[dsn]") if dsn else p.stderr[-500:])
            raise SystemExit(1)
if __name__=="__main__":
    assert os.environ["STUDIO_NO_SPEND"]=="1"
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp),"")
    with_cluster(run)
