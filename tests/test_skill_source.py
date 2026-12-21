import io
import json
import zipfile
from hashlib import sha1
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error
from studio.db import bootstrap, create_schema
from studio.skill_source import load_source, parse_source, process_skill_source

COMMIT = "1" * 40
API = "https://api.github.com/repos/owner/repo"
RAW = "https://raw.githubusercontent.com/owner/repo/" + COMMIT
TREE = API + "/git/trees/" + COMMIT + "?recursive=1"
ENDPOINT = "/api/v1/skills/import-source"
DEMO = "skills/demo/SKILL.md"
OTHER = "skills/other/SKILL.md"


@pytest.mark.parametrize("source", [
    "https://github.com@localhost/owner/repo",
    "http://169.254.169.254/",
    "npx skills add owner/repo --skill demo ; whoami",
    "npx skills add owner/repo --global",
    "https://github.com/owner/repo/tree/main/%2e%2e/demo",
    "https://github.com/owner/repo/tree/main/skills%2Fdemo",
    "https://github.com/owner/repo/blob/main/skills/demo/README.md",
    "https://github.com/owner/repo/tree/main/skills/%5Cdemo",
])
def test_unsupported_sources_never_reach_network(source):
    with pytest.raises(Error) as rejected:
        parse_source(source)
    assert rejected.value.code == "SKILL_SOURCE_INVALID"


@pytest.fixture
def github(monkeypatch):
    def declaration(name):
        return f"---\nname: {name}\ndescription: Director guidance\nlicense: MIT\n---\n\nUse frame addresses.".encode()

    files = {
        "LICENSE": b"Example upstream notice",
        DEMO: declaration("demo"),
        "skills/demo/references/style.md": b"Preserve composition continuity.",
        OTHER: declaration("other"),
    }
    tree = {"truncated": False, "tree": [
        {"path": path, "type": "blob", "mode": "100644", "size": len(data),
         "sha": sha1(f"blob {len(data)}\0".encode() + data).hexdigest()}
        for path, data in files.items()
    ] + [{"path": "examples/unrelated.mp4", "type": "blob", "mode": "100644", "size": 75_000_000}]}
    requested = []

    def fetch(_client, url, limit, _deadline):
        requested.append(url)
        if url in {API + "/commits?per_page=1", API + "/commits?per_page=1&sha=main",
                   API + "/commits?per_page=1&sha=release%2Fv2"}:
            return json.dumps([{"sha": COMMIT}]).encode()
        if url == API + "/commits?per_page=1&sha=release":
            raise Error("SKILL_SOURCE_NOT_FOUND", "Ref not found.", 422)
        if url == TREE:
            return json.dumps(tree).encode()
        data = files[url.removeprefix(RAW + "/")]
        assert len(data) <= limit
        return data

    monkeypatch.setattr("studio.skill_source._fetch", fetch)
    return requested, files, tree


@pytest.fixture
def client_and_worker(tmp_path):
    conf = Config(database_url="", data_dir=tmp_path, permit_http=True)
    create_schema(conf)
    bootstrap(conf, "Skill Studio", "skills@example.test", "A private fixture password")
    with TestClient(create_app(conf)) as client:
        response = client.post("/api/v1/auth/login", headers={"X-Studio-Request": "1"}, json={
            "workspace": "skill-studio", "email": "skills@example.test", "password": "A private fixture password",
        })
        assert response.status_code == 200
        yield client, conf


def queue(client, source, key=None):
    return client.post(ENDPOINT, headers={"X-Studio-Request": "1", "Idempotency-Key": key or uuid4().hex},
                       json={"source": source})


def result(client, operation):
    response = client.get(f"{ENDPOINT}/{operation['id']}")
    assert response.status_code == 200
    return response.json()["data"]


def test_repository_picker_pins_selection_and_imports_only_selected_package(client_and_worker, github):
    client, conf = client_and_worker
    requested, _, _ = github
    source = "https://github.com/owner/repo"
    key = uuid4().hex
    response = queue(client, source, key)
    assert response.status_code == 202, response.text
    accepted = response.json()["data"]
    assert requested == []
    assert queue(client, source, key).json()["data"] == accepted

    assert process_skill_source(conf)
    selection = result(client, accepted)
    assert selection["schema_version"] == "1.1"
    assert selection["status"] == "completed"
    assert selection["result"]["commit"] == COMMIT
    assert [item["path"] for item in selection["result"]["choices"]] == [DEMO, OTHER]
    assert requested == [API + "/commits?per_page=1", TREE]
    assert not client.get("/api/v1/skills/library").json()["data"]["my_skills"]

    request = queue(client, selection["result"]["choices"][0]["source"])
    assert request.status_code == 202, request.text
    assert process_skill_source(conf)
    assert not process_skill_source(conf)
    imported = result(client, request.json()["data"])
    assert imported["status"] == "completed", imported
    assert imported["result"]["commit"] == COMMIT
    assert imported["result"]["approval_status"] == "pending_review"
    assert requested[2:] == [TREE, RAW + "/LICENSE", RAW + "/" + DEMO, RAW + "/skills/demo/references/style.md"]
    package = client.get("/api/v1/skills/library").json()["data"]["my_skills"][0]
    assert package["active_version"]["file_manifest"] == ["LICENSE", "SKILL.md", "references/style.md"]
    assert package["active_version"]["frontmatter"]["source_commit"] == COMMIT


@pytest.mark.parametrize(("source", "commit_fetches"), [
    ("https://github.com/owner/repo/tree/main/skills/demo", ["main"]),
    ("https://github.com/owner/repo/blob/main/skills/demo/SKILL.md?plain=1#L1", ["main"]),
    ("https://github.com/owner/repo/tree/release/v2/skills/demo", ["release", "release%2Fv2"]),
    ("https://github.com/owner/repo/tree/release%2Fv2/skills/demo", ["release%2Fv2"]),
    ("https://github.com/owner/repo/tree/" + COMMIT + "/skills/demo", []),
    ("npx skills add owner/repo --skill demo", [""]),
])
def test_direct_import_links_and_existing_cli_resolve_to_the_pinned_skill(source, commit_fetches, github):
    requested, _, _ = github
    parsed = load_source(parse_source(source))
    assert parsed["frontmatter"]["name"] == "demo"
    assert parsed["frontmatter"]["source_commit"] == COMMIT
    assert requested[:len(commit_fetches) + 1] == [
        *(API + "/commits?per_page=1" + ("&sha=" + ref if ref else "") for ref in commit_fetches),
        TREE,
    ]


def test_mismatched_blob_never_becomes_a_package(github):
    _, files, _ = github
    files[DEMO] = files[DEMO].replace(b"Director", b"Injected")
    with pytest.raises(Error, match="did not match the pinned GitHub commit"):
        load_source(parse_source("https://github.com/owner/repo/tree/main/skills/demo"))


def test_symlink_inside_selected_skill_is_rejected_before_download(github):
    requested, _, tree = github
    tree["tree"].append({"path": "skills/demo/unsafe", "type": "blob", "mode": "120000", "size": 5})
    with pytest.raises(Error, match="unsupported file type"):
        load_source(parse_source("https://github.com/owner/repo/tree/main/skills/demo"))
    assert requested == [API + "/commits?per_page=1&sha=main", TREE]


def test_github_package_preserves_script_bytes_and_executable_mode(github):
    _, files, tree = github
    path = "skills/demo/scripts/render.sh"
    data = b"#!/bin/sh\nprintf demo\n"
    files[path] = data
    tree["tree"].append({"path": path, "type": "blob", "mode": "100755", "size": len(data),
                         "sha": sha1(f"blob {len(data)}\0".encode() + data).hexdigest()})
    parsed = load_source(parse_source("https://github.com/owner/repo/tree/main/skills/demo"))
    with zipfile.ZipFile(io.BytesIO(parsed["archive_bytes"])) as archive:
        assert archive.read("scripts/render.sh") == data
        assert archive.getinfo("scripts/render.sh").external_attr >> 16 == 0o100755


def test_github_lfs_pointer_requires_the_original_file(github):
    _, files, tree = github
    path = "skills/demo/assets/sample.png"
    data = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"1" * 64 + b"\nsize 4096\n"
    files[path] = data
    tree["tree"].append({"path": path, "type": "blob", "mode": "100644", "size": len(data),
                         "sha": sha1(f"blob {len(data)}\0".encode() + data).hexdigest()})
    with pytest.raises(Error, match="actual files") as error:
        load_source(parse_source("https://github.com/owner/repo/tree/main/skills/demo"))
    assert error.value.code == "SKILL_SOURCE_LFS"
