import io
import json
import zipfile
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error
from studio.db import bootstrap, create_schema
from studio.skill_source import parse_source, process_skill_source


@pytest.mark.parametrize("source", [
    "https://github.com@localhost/owner/repo",
    "http://169.254.169.254/",
    "npx skills add owner/repo --skill demo ; whoami",
    "npx skills add owner/repo --global",
    "https://github.com/owner/repo/tree/main/skills/demo",
])
def test_unsupported_sources_never_reach_network(source):
    with pytest.raises(Error) as rejected:
        parse_source(source)
    assert rejected.value.code == "SKILL_SOURCE_INVALID"


def test_repository_import_is_durable_and_pins_the_reviewed_package(tmp_path, monkeypatch):
    conf = Config(database_url="", data_dir=tmp_path, permit_http=True)
    create_schema(conf)
    bootstrap(conf, "Skill Studio", "skills@example.test", "A private fixture password")
    commit = "1" * 40
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("repo-abcd/LICENSE", "Example upstream notice")
        archive.writestr("repo-abcd/skills/demo/SKILL.md",
                         "---\nname: demo\ndescription: Director guidance\nlicense: MIT\n---\n\nUse frame addresses.")
        archive.writestr("repo-abcd/skills/demo/references/style.md", "Preserve composition continuity.")
        archive.writestr("repo-abcd/skills/other/SKILL.md", "Unselected fixture.")
    requested = []

    def fetch(url, limit):
        requested.append((url, limit))
        if url.startswith("https://api.github.com/"):
            return json.dumps([{"sha": commit}]).encode()
        return buffer.getvalue()

    monkeypatch.setattr("studio.skill_source._fetch", fetch)
    endpoint = "/api/v1/skills/import-source"
    headers = {"X-Studio-Request": "1", "Idempotency-Key": uuid4().hex}
    with TestClient(create_app(conf)) as client:
        assert client.post("/api/v1/auth/login", headers=headers, json={
            "workspace": "skill-studio", "email": "skills@example.test", "password": "A private fixture password",
        }).status_code == 200
        inputs = {"source": "npx skills add owner/repo --skill demo"}
        response = client.post(endpoint, headers=headers, json=inputs)
        assert response.status_code == 202, response.text
        accepted = response.json()["data"]
        assert requested == []
        assert client.post(endpoint, headers=headers, json=inputs).json()["data"] == accepted
        assert process_skill_source(conf)
        assert not process_skill_source(conf)
        result = client.get(f"{endpoint}/{accepted['id']}").json()["data"]
        assert result["status"] == "completed", result
        assert result["result"]["commit"] == commit
        assert result["result"]["approval_status"] == "pending_review"
        assert [name for name, _ in requested] == [
            "https://api.github.com/repos/owner/repo/commits?per_page=1",
            "https://codeload.github.com/owner/repo/zip/" + commit,
        ]
        package = client.get("/api/v1/skills/library").json()["data"]["my_skills"][0]
        assert package["active_version"]["file_manifest"] == ["LICENSE", "SKILL.md", "references/style.md"]
        assert package["active_version"]["frontmatter"]["source_commit"] == commit
