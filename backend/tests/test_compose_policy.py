"""Static checks on docker-compose.yml and repository hygiene.

These protect promises made in docs/ARCHITECTURE.md:
- only the api publishes a port, and only on 127.0.0.1;
- the database and job queue sit on an internal network with no internet;
- every image is pinned to an exact version (no "latest");
- no container runs privileged;
- secrets come from the .env file, never written into compose or .env.example.
"""

import os
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
COMPOSE = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]

SECRET_NAMES = ("POSTGRES_PASSWORD", "THADAM_OWNER_DB_PASSWORD", "THADAM_APP_DB_PASSWORD", "REDIS_PASSWORD",
                "THADAM_APP_KEY")


def test_only_api_publishes_ports():
    publishing = sorted(name for name, svc in SERVICES.items() if svc.get("ports"))
    assert publishing == ["api"]


def test_api_port_bound_to_localhost_only():
    for port in SERVICES["api"]["ports"]:
        assert str(port).startswith("127.0.0.1:"), port


@pytest.mark.parametrize("name", ["db", "redis"])
def test_data_services_only_on_internal_networks(name):
    nets = SERVICES[name]["networks"]
    nets = list(nets) if isinstance(nets, (list, dict)) else [nets]
    for net in nets:
        assert COMPOSE["networks"][net].get("internal") is True, f"{name} on non-internal network {net}"


# PostgreSQL (since v10) numbers exact releases as MAJOR.MINOR, e.g. 16.16. Every other image here uses
# MAJOR.MINOR.PATCH, so for them a two-part tag like "8.2" would float and is refused.
TWO_PART_RELEASES = {"postgres"}


def test_images_pinned_to_exact_versions():
    for name, svc in SERVICES.items():
        image = svc.get("image")
        if image is None:
            continue  # built from our Dockerfile, which pins its own base image
        repo, _, tag = image.rpartition(":")
        assert tag and tag != "latest", f"{name}: {image}"
        exact = r"^\d+\.\d+(-|$)" if repo.split("/")[-1] in TWO_PART_RELEASES else r"^\d+\.\d+\.\d+(-|$)"
        assert re.match(exact, tag), f"{name}: tag {tag} is not an exact release"


def test_two_part_rule_still_refuses_floating_tags():
    # Guard the guard: "16" alone must not pass for postgres, "8.2" must not pass for redis.
    assert not re.match(r"^\d+\.\d+(-|$)", "16-bookworm")
    assert not re.match(r"^\d+\.\d+\.\d+(-|$)", "8.2-bookworm")


def test_dockerfile_base_images_pinned():
    for dockerfile in REPO.rglob("Dockerfile"):
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            if line.strip().upper().startswith("FROM "):
                image = line.split()[1]
                if ":" not in image:
                    continue  # stage name like "FROM base AS test"
                tag = image.split(":", 1)[1]
                assert re.match(r"^\d+\.\d+\.\d+", tag), f"{dockerfile}: {line}"


def test_no_privileged_containers():
    for name, svc in SERVICES.items():
        assert not svc.get("privileged"), name


def test_compose_has_no_literal_secrets():
    text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    for secret in SECRET_NAMES:
        for match in re.finditer(rf"{secret}\s*[:=]\s*(\S+)", text):
            value = match.group(1)
            assert value.startswith("${"), f"{secret} must come from .env, found {value}"


def test_env_example_has_empty_secrets():
    lines = (REPO / ".env.example").read_text(encoding="utf-8").splitlines()
    values = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    for secret in SECRET_NAMES:
        assert secret in values, f"{secret} missing from .env.example"
        assert values[secret].strip() == "", f"{secret} must be empty in .env.example"


def test_env_file_is_git_ignored():
    ignored = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored


def test_env_file_never_enters_an_image():
    ignored = (REPO / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored


def test_ui_tests_gate_the_ui_build():
    text = (REPO / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM frontend-test AS frontend-build" in text
    assert "npm test" in text.split("FROM frontend-test AS frontend-build")[0]


def _env(name: str) -> dict:
    env = SERVICES[name].get("environment") or {}
    return env if isinstance(env, dict) else dict(item.split("=", 1) for item in env)


def test_long_running_services_never_get_owner_or_superuser_passwords():
    """api, worker and beat use the limited app role only (DATABASE_DESIGN §11)."""
    for name in ("api", "worker", "beat"):
        env = _env(name)
        assert "POSTGRES_PASSWORD" not in env, name
        assert "THADAM_OWNER_DB_PASSWORD" not in env, name


def test_only_db_migrate_and_tests_see_the_owner_password():
    holders = {n for n in SERVICES if "THADAM_OWNER_DB_PASSWORD" in _env(n)}
    assert holders == {"db", "migrate", "tests"}


def test_migrate_runs_before_the_app_and_has_no_internet():
    assert SERVICES["migrate"]["networks"] == ["internal"]
    for name in ("api", "worker", "beat"):
        assert SERVICES[name]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"


def test_only_api_and_tests_get_the_app_key():
    """The key that encrypts TOTP secrets (F02) is given only where it is used."""
    holders = {n for n in SERVICES if "THADAM_APP_KEY" in _env(n)}
    assert holders == {"api", "tests"}
