"""Settings must fail loudly when a secret is missing, and default to offline."""

import pytest
from pydantic import ValidationError

from app.config import Settings

BASE = {
    "THADAM_APP_DB_PASSWORD": "x" * 24,
    "REDIS_PASSWORD": "y" * 24,
}


def make(monkeypatch, **env):
    for key in ("THADAM_APP_DB_PASSWORD", "REDIS_PASSWORD", "NETWORK_MODE"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_network_mode_defaults_to_offline(monkeypatch):
    assert make(monkeypatch, **BASE).network_mode == "offline"


def test_network_mode_rejects_unknown_value(monkeypatch):
    with pytest.raises(ValidationError):
        make(monkeypatch, **BASE, NETWORK_MODE="internet")


@pytest.mark.parametrize("missing", ["THADAM_APP_DB_PASSWORD", "REDIS_PASSWORD"])
def test_missing_secret_is_an_error(monkeypatch, missing):
    env = {k: v for k, v in BASE.items() if k != missing}
    with pytest.raises(ValidationError):
        make(monkeypatch, **env)


def test_short_secret_is_an_error(monkeypatch):
    with pytest.raises(ValidationError):
        make(monkeypatch, THADAM_APP_DB_PASSWORD="short", REDIS_PASSWORD="y" * 24)


def test_secrets_are_hidden_in_repr(monkeypatch):
    s = make(monkeypatch, **BASE)
    assert "x" * 24 not in repr(s)
    assert "y" * 24 not in repr(s)
