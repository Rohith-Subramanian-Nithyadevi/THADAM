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
                "THADAM_APP_KEY", "THADAM_TEXT_KEY", "CAPTURE_BUS_PASSWORD", "CAPTURE_BUS_WORKER_PASSWORD")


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
                # Microsoft's Playwright image tags start with "v" (v1.66.0-noble); still an exact release.
                assert re.match(r"^v?\d+\.\d+\.\d+", tag), f"{dockerfile}: {line}"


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


def test_the_worker_gets_only_the_text_key():
    """F06 (owner decision 12 Dec): the worker reads complaint text with a key that can do nothing else."""
    holders = {n for n in SERVICES if "THADAM_TEXT_KEY" in _env(n)}
    assert holders == {"api", "worker", "llm-worker", "tests"}
    assert "THADAM_APP_KEY" not in _env("worker") and "THADAM_TEXT_KEY" not in _env("beat")
    assert "THADAM_APP_KEY" not in _env("llm-worker")


def test_model_calls_run_on_their_own_queue_one_at_a_time():
    """F07 (owner decision 12 Dec): slow model calls never hold up ingest or extraction."""
    llm_cmd, main_cmd = SERVICES["llm-worker"]["command"], SERVICES["worker"]["command"]
    assert llm_cmd[llm_cmd.index("-Q") + 1] == "llm" and "--concurrency=1" in llm_cmd
    assert main_cmd[main_cmd.index("-Q") + 1] == "celery"
    assert "host.docker.internal:host-gateway" in SERVICES["llm-worker"]["extra_hosts"]
    assert "ui" not in _nets("llm-worker") and "lab" not in _nets("llm-worker")
    from app.worker import celery_app

    assert celery_app.conf.task_routes["thadam.label_batch"] == {"queue": "llm"}
    assert celery_app.conf.task_routes["thadam.classify_tick"] == {"queue": "llm"}


def test_the_model_worker_reads_the_evidence_folder_but_never_writes_it():
    """F20: the website type suggestion reads the saved page text."""
    assert SERVICES["llm-worker"]["volumes"] == ["blobs:/data/blobs:ro"]


# ---------------------------------------------------------------- F03 scam lab

LAB_SERVICES = ("lab-infra", "lab-web")


def _nets(name: str) -> list:
    nets = SERVICES[name].get("networks") or []
    return list(nets) if isinstance(nets, (list, dict)) else [nets]


def test_lab_always_runs_so_the_switch_in_the_app_can_reach_it():  # C64
    for name in LAB_SERVICES:
        assert "profiles" not in SERVICES[name], name


def test_only_the_api_writes_the_network_mode():
    mounts = {n: [str(v) for v in s.get("volumes", []) if str(v).startswith("netmode:")] for n, s in SERVICES.items()}
    assert {n: v for n, v in mounts.items() if v} == {"api": ["netmode:/netmode"], "egress-proxy": ["netmode:/netmode:ro"]}


def test_lab_is_alone_on_an_internal_network():
    """The lab can reach nothing outside, and is not on the app's own networks."""
    assert COMPOSE["networks"]["lab"].get("internal") is True
    for name in LAB_SERVICES:
        assert _nets(name) == ["lab"], name


def test_lab_containers_are_locked_down():
    for name in LAB_SERVICES:
        svc = SERVICES[name]
        assert not svc.get("ports"), name
        assert svc.get("cap_drop") == ["ALL"], name
        assert svc.get("read_only") is True, name
        assert "no-new-privileges:true" in svc.get("security_opt", []), name
        env = _env(name)
        for secret in SECRET_NAMES:
            assert secret not in env, (name, secret)


def test_only_lab_infra_holds_the_lab_ca_key():
    holders = {n for n, s in SERVICES.items() if any(str(v).startswith("lab_ca_private:") for v in s.get("volumes", []))}
    assert holders == {"lab-infra"}
    web_mounts = [str(v) for v in SERVICES["lab-web"].get("volumes", [])]
    assert all(v.endswith(":ro") for v in web_mounts), web_mounts


def test_only_the_tests_the_egress_proxy_and_the_worker_join_the_lab():
    """F03: the tests container talks to the lab. F09: the egress-proxy joins it (lab mode visits go through it; the
    capture container itself never joins). F10: the worker joins it to ask the lab DNS in lab mode."""
    members = {n for n in SERVICES if "lab" in _nets(n)}
    assert members == {"lab-infra", "lab-web", "tests", "egress-proxy", "worker"}
    assert "lab" not in _nets("api") and "lab" not in _nets("llm-worker")
    assert "lab" not in _nets("capture")


# ---------------------------------------------------------------- F09 capture (DECISIONS C9, C10)

def test_capture_has_no_route_out_except_the_proxy():
    """The browser container sits only on internal networks: the capture-bus and its link to the egress-proxy."""
    assert sorted(_nets("capture")) == ["capture_bus", "capture_proxy"]
    for net in _nets("capture"):
        assert COMPOSE["networks"][net].get("internal") is True, net


def test_the_proxy_is_alone_on_the_outside_network():
    members = sorted(n for n in SERVICES if "proxy_egress" in _nets(n))
    assert members == ["egress-proxy"]
    assert COMPOSE["networks"]["proxy_egress"].get("internal") is not True
    assert sorted(n for n in SERVICES if "capture_proxy" in _nets(n)) == ["capture", "egress-proxy"]


def test_capture_holds_only_its_capture_bus_password():
    env = _env("capture")
    assert [s for s in SECRET_NAMES if s in env] == ["CAPTURE_BUS_PASSWORD"]
    assert not any(str(v).startswith(("blobs:", "pgdata:", "redisdata:")) for v in SERVICES["capture"].get("volumes", []))
    assert "internal" not in _nets("capture")  # no database, no main Redis


def test_only_the_bus_and_the_capture_service_know_the_capture_password():
    assert {n for n in SERVICES if "CAPTURE_BUS_PASSWORD" in _env(n)} == {"capture", "capture-bus"}
    assert {n for n in SERVICES if "CAPTURE_BUS_WORKER_PASSWORD" in _env(n)} == {"capture-bus", "worker", "tests"}


def test_capture_bus_is_internal_and_separate_from_the_main_redis():
    assert _nets("capture-bus") == ["capture_bus"]
    assert COMPOSE["networks"]["capture_bus"].get("internal") is True
    assert "REDIS_PASSWORD" not in _env("capture-bus") and "REDIS_PASSWORD" not in _env("capture")


def test_capture_and_proxy_are_locked_down():
    for name in ("capture", "egress-proxy"):
        svc = SERVICES[name]
        assert not svc.get("ports"), name
        assert svc.get("cap_drop") == ["ALL"], name
        assert svc.get("read_only") is True, name
        assert "no-new-privileges:true" in svc.get("security_opt", []), name


def test_live_visits_are_off_by_default():
    assert "CAPTURE_ONLINE=false" in (REPO / ".env.example").read_text(encoding="utf-8").splitlines()
    assert _env("worker")["CAPTURE_ONLINE"] == "${CAPTURE_ONLINE:-false}"


def test_chromium_sandbox_on_with_the_reviewed_seccomp_profile():
    """Owner decision 13 Dec: Chromium's own sandbox stays on; Docker's default seccomp + two reviewed rules."""
    import hashlib
    import json

    assert _env("capture")["CHROMIUM_SANDBOX"] == "${CHROMIUM_SANDBOX:-1}"
    users = {n for n, s in SERVICES.items() if any("seccomp=" in o for o in s.get("security_opt", []))}
    assert users == {"capture"}
    path = REPO / "capture" / "seccomp" / "chromium.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == \
        "360320158fabd319e8bf2b1b3e8ce0efa69ae290d0487a3d3004ce7df0d52ec1"
    added = [r for r in json.loads(path.read_text(encoding="utf-8"))["syscalls"] if "THADAM" in r.get("comment", "")]
    assert [r["names"] for r in added] == [["clone", "unshare"], ["chroot"]]


# ---------------------------------------------------------------- F10 domain lookups

def test_lookups_reach_the_proxy_on_their_own_internal_network():
    """The worker's RDAP/WHOIS lookups go through the egress-proxy, on a network the capture container is not on."""
    assert COMPOSE["networks"]["lookup_proxy"].get("internal") is True
    assert sorted(n for n in SERVICES if "lookup_proxy" in _nets(n)) == ["egress-proxy", "worker"]


def test_internet_lookups_are_off_by_default():
    """F10: DNS, RDAP and WHOIS each have their own switch, off unless the owner turns it on (only the worker)."""
    example = (REPO / ".env.example").read_text(encoding="utf-8").splitlines()
    for switch in ("DNS_ONLINE", "RDAP_ONLINE", "WHOIS_ONLINE"):
        assert f"{switch}=false" in example, switch
        assert _env("worker")[switch] == f"${{{switch}:-false}}", switch
        for name in ("api", "beat", "llm-worker", "capture", "egress-proxy"):
            assert switch not in _env(name), (name, switch)


def test_the_document_converter_is_locked_in():
    """F14: LibreOffice reads text that came from complaints and pages: no internet, no keys, read-only disk."""
    d = SERVICES["doc-worker"]
    assert set(_nets("doc-worker")) == {"internal"}
    assert d["read_only"] is True and d["cap_drop"] == ["ALL"] and "no-new-privileges:true" in d["security_opt"]
    assert not {k for k in _env("doc-worker") if "KEY" in k or "CAPTURE" in k or "OWNER" in k}
    assert d["command"][d["command"].index("-Q") + 1] == "docs"
    assert "ports" not in d and d["volumes"] == ["blobs:/data/blobs"]


def test_one_setting_decides_how_many_reports_are_made_at_once():
    docs = COMPOSE["services"]["doc-worker"]
    assert "--concurrency=${REPORT_PROCESSES:-1}" in docs["command"]
    for name in ("worker", "doc-worker"):
        assert COMPOSE["services"][name]["environment"]["REPORT_PROCESSES"] == "${REPORT_PROCESSES:-1}"
