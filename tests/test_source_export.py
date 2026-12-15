"""Regression coverage for the owner-operated project sharing script."""

from zipfile import ZipFile

import compress


def test_source_archive_includes_untracked_files_and_public_media(tmp_path, monkeypatch):
    checkout = tmp_path / "workspace"
    checkout.mkdir()
    contents = {
        "README.md": b"owner notes",
        "backend/new_module.py": b"# untracked work",
        "web/public/style-previews/mascot.mp4": b"media fixture",
        ".env.example": b"example settings",
    }
    excluded = {
        ".git/index": b"git fixture",
        ".env": b"secret fixture",
        ".studio-data/objects/fixture": b"local artifact fixture",
        "web/node_modules/module/index.js": b"dependency fixture",
        "web/dist/index.html": b"output fixture",
        "backend/__pycache__/new_module.pyc": b"cache fixture",
    }
    for name, payload in (contents | excluded).items():
        member = checkout / name
        member.parent.mkdir(parents=True, exist_ok=True)
        member.write_bytes(payload)

    archive = checkout / "output.zip"
    monkeypatch.setattr(compress, "PROJECT_DIR", checkout)
    monkeypatch.setattr(compress, "OUTPUT_ZIP", archive)
    compress.compress_project()

    with ZipFile(archive) as output:
        assert set(output.namelist()) == contents.keys()
        assert {name: output.read(name) for name in output.namelist()} == contents
        assert output.testzip() is None
