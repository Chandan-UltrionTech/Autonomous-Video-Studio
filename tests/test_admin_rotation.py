import pytest
from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.db import bootstrap, create_schema, rotate_admin_password


def test_password_rotation_revokes_only_the_matching_administrators_sessions(tmp_path):
    config = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(config)
    account = {"email": "owner@example.test", "password": "first-password-fixture"}
    first = bootstrap(config, "Affected Studio", account["email"], account["password"])
    second = bootstrap(config, "Separate Studio", account["email"], account["password"])
    app = create_app(config)
    headers = {"X-Studio-Request": "1"}
    with TestClient(app) as target, TestClient(app) as other:
        for client, workspace in [(target, first), (other, second)]:
            assert client.post(
                "/api/v1/auth/login", json=account | {"workspace": workspace}, headers=headers
            ).is_success
        with pytest.raises(ValueError, match="different password"):
            rotate_admin_password(config, first, account["email"], account["password"])
        assert target.get("/api/v1/me").status_code == 200
        replacement = "second-password-fixture"
        assert rotate_admin_password(config, first, account["email"], replacement) == 1
        assert target.get("/api/v1/me").status_code == 401
        assert other.get("/api/v1/me").status_code == 200
        assert (
            target.post("/api/v1/auth/login", json=account | {"workspace": first}, headers=headers).status_code == 401
        )
        assert target.post(
            "/api/v1/auth/login", json=account | {"workspace": first, "password": replacement}, headers=headers
        ).is_success
