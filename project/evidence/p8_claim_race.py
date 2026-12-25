"""Offline P5 PostgreSQL interleaving check. Run from repository root with the project Python.

Creates a fresh loopback-only cluster. The only worker operation is _claim.
No provider processing, credentials, existing database or external service is needed.
"""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event

from cryptography.fernet import Fernet
from sqlalchemy import event


def exercise(folder, dsn):
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "backend"), str(root / "tests")]
    from test_youtube import _queued

    from backend.studio import youtube
    from backend.studio.config import Config
    from backend.studio.contracts import Error
    from backend.studio.db import (
        DeliverySet,
        DeliveryVariant,
        ProductionTarget,
        Publication,
        ReleaseReservation,
        Review,
        User,
        Workspace,
        create_schema,
        db,
        engine,
        now,
        uid,
    )
    from backend.studio.platform_profiles import resolve_profile
    from backend.studio.release_reservations import (
        cancel_release_reservation,
        claim_release_reservation,
        edit_release_reservation,
        reserve_release_slot,
    )

    conf = Config(data_dir=folder / "scratch", database_url=dsn, encryption_key=Fernet.generate_key().decode())
    create_schema(conf)
    pool = engine(conf.dsn)

    def run_case(edit, worker_first):
        with db(conf, write=True) as session:
            ws = Workspace(slug=uid(), name="Offline claim fixture")
            session.add(ws)
            session.flush()
            actor = User(workspace_id=ws.id, email="fixture@example.test", roles=["admin"], password_hash="unused")
            session.add(actor)
            session.flush()
        pub_id, _ = _queued((conf, actor))
        with db(conf, write=True) as session:
            pub = session.get(Publication, pub_id)
            profile = resolve_profile(session, platform="youtube", surface="standard")
            target = ProductionTarget(workspace_id=ws.id, job_id=pub.job_id, platform_profile_id=profile.id,
                                      profile_snapshot_hash=profile.profile_hash, publish_account_id=pub.account_id)
            group = DeliverySet(workspace_id=ws.id, job_id=pub.job_id, source_version_id=pub.version_id,
                                set_number=1, manifest_sha256=pub.asset_hash)
            session.add_all([group, target])
            session.flush()
            variant = DeliveryVariant(
                job_id=pub.job_id, workspace_id=ws.id, account_id=pub.account_id, delivery_set_id=group.id,
                target_id=target.id, source_version_id=pub.version_id, media_sha256=pub.asset_hash,
                platform="youtube", surface="standard", width=1280, height=720, fps=30, codec="h264",
                duration_ms=390000, storage_key="fixture", metadata_sha256=pub.metadata_hash,
                profile_snapshot_hash=profile.profile_hash, adaptation_strategy="copy",
                render_fingerprint=pub.asset_hash, file_size=100, status="scheduled",
            )
            session.add(variant)
            session.flush()
            slot = reserve_release_slot(session, workspace_id=ws.id, campaign_id=None, account_id=pub.account_id,
                                        variant_id=variant.id, scheduled_at=now())
            slot.approval_hash = pub.metadata_hash
            session.flush()
            slot = claim_release_reservation(session, workspace_id=ws.id, reservation_id=slot.id,
                                              expected_approval_hash=pub.metadata_hash)
            pub.status = "scheduled"
            pub.scheduled_at = slot.scheduled_at_utc
            pub.delivery_variant_id = variant.id
            args = dict(workspace_id=ws.id, reservation_id=slot.id, expected_revision=slot.revision)
            if edit:
                args["new_scheduled_at"] = (datetime.fromisoformat(pub.scheduled_at) + timedelta(minutes=1)).isoformat()

        locked, release, competing = Event(), Event(), Event()
        connections = set()

        def observe(conn, cursor, sql, params, ctx, many):
            if "FROM publications" in sql and "FOR UPDATE" in sql:
                connections.add(conn.connection.driver_connection.info.backend_pid)
                if ("SKIP LOCKED" in sql) != worker_first:
                    competing.set()

        def hold(conn, cursor, sql, params, ctx, many):
            if "FROM publications" in sql and "FOR UPDATE" in sql and ("SKIP LOCKED" in sql) == worker_first:
                locked.set()
                assert release.wait(15)

        def recall():
            try:
                with db(conf, write=True) as session:
                    return (edit_release_reservation if edit else cancel_release_reservation)(session, **args).status
            except Error as exc:
                return exc.code

        event.listen(pool, "before_cursor_execute", observe)
        event.listen(pool, "after_cursor_execute", hold)
        try:
            with ThreadPoolExecutor(max_workers=2) as threads:
                try:
                    first = threads.submit(youtube._claim, conf) if worker_first else threads.submit(recall)
                    assert locked.wait(15), "First transaction did not lock the publication"
                    second = threads.submit(recall) if worker_first else threads.submit(youtube._claim, conf)
                    assert competing.wait(15), "Second transaction never attempted the same publication"
                    if not worker_first:
                        assert second.result(timeout=10) is None
                finally:
                    release.set()
                claim, result = (first.result(), second.result()) if worker_first else (second.result(), first.result())
        finally:
            event.remove(pool, "before_cursor_execute", observe)
            event.remove(pool, "after_cursor_execute", hold)
        assert len(connections) == 2
        with db(conf) as session:
            pub = session.get(Publication, pub_id)
            current = session.get(ReleaseReservation, slot.id)
            review = session.get(Review, pub.review_id)
            if worker_first:
                assert claim[0] == pub_id and pub.lease_owner == claim[1] and pub.status == "dispatching"
                assert current.status == "consumed" and not review.revoked_at
                assert result == ("RESERVATION_ALREADY_CLAIMED" if edit else "RESERVATION_CANNOT_CANCEL")
            else:
                assert claim is None and pub.status == "canceled" and review.revoked_at
                assert current.status == result == ("held" if edit else "cancelled")
                assert not current.approval_hash
        print("edit" if edit else "cancel", "worker first" if worker_first else "operator first", result, "PASS")

    try:
        for edit in (True, False):
            for worker_first in (True, False):
                run_case(edit, worker_first)
    finally:
        pool.dispose()


def with_cluster(operation):
    if not __debug__ or os.environ.get("STUDIO_NO_SPEND") != "1":
        raise SystemExit("Enable assertions and set STUDIO_NO_SPEND=1")
    with tempfile.TemporaryDirectory(prefix="avs-p8-local-") as tmp:
        directory = Path(tmp)
        pw = directory / "pw"
        secret = secrets.token_hex(20)
        pw.write_text(secret)
        cluster = directory / "cluster"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        subprocess.run(["initdb", "-D", cluster, "-U", "fixture", "--auth=scram-sha-256",
                        "--pwfile", pw, "--encoding=UTF8", "--locale=C"], check=True, stdout=subprocess.DEVNULL)
        pw.unlink()
        ctl = ["pg_ctl", "-D", cluster, "-w"]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(ctl + ["-l", directory / "pg.log", "-o", f"-p {port} -h 127.0.0.1", "start"],
                       check=True, creationflags=flags)
        try:
            return operation(directory, f"postgresql+psycopg://fixture:{secret}@127.0.0.1:{port}/postgres")
        finally:
            subprocess.run(ctl + ["stop", "-m", "fast"], check=True, creationflags=flags)



if __name__ == "__main__":
    with_cluster(exercise)
