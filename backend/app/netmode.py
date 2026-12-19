"""The Online / Offline switch (DECISIONS C54).

NETWORK_MODE in .env says what is allowed. The switch can only pause "online"; it can never go beyond the setting, and it does
nothing in offline or lab mode. Everything that is about to use the internet asks effective() first.
"""

from __future__ import annotations

import logging

import psycopg

from app.audit import record_event
from app.config import Settings
from app.db import connect

log = logging.getLogger("thadam.netmode")


def _latest(conn: psycopg.Connection) -> tuple[int, str] | None:
    return conn.execute("SELECT id, mode FROM app.network_switch ORDER BY id DESC LIMIT 1").fetchone()


def effective(conn: psycopg.Connection, settings: Settings) -> Settings:
    """The settings as they count right now: offline while the switch is on Offline."""
    if settings.network_mode != "online":
        return settings
    row = _latest(conn)
    return settings.model_copy(update={"network_mode": "offline"}) if row and row[1] == "offline" else settings


def request_key(conn: psycopg.Connection, settings: Settings) -> str:
    """Added to the one-request-per-hour keys, so a request refused while Offline can be made again once Online."""
    row = _latest(conn) if settings.network_mode == "online" else None
    return f":s{row[0]}" if row else ""


def current_mode(settings: Settings) -> str | None:
    """For the health answer. None when the switch cannot be read: the mode is never guessed."""
    if settings.network_mode != "online":
        return settings.network_mode
    try:
        with connect(settings, "thadam-health") as conn:
            return effective(conn, settings).network_mode
    except Exception as exc:
        log.warning("cannot read the network switch (%s)", exc.__class__.__name__)
        return None


def switch(conn: psycopg.Connection, settings: Settings, mode: str, user_id) -> str:
    """Set the switch. The caller has checked that the setting allows it. Pressing the current mode changes nothing."""
    before = effective(conn, settings).network_mode
    if mode != before:
        row = conn.execute("INSERT INTO app.network_switch (mode, switched_by) VALUES (%s, %s) RETURNING id",
                           (mode, user_id)).fetchone()
        record_event(conn, action="network.switched", entity_type="network_switch", entity_id=row[0], actor_id=user_id,
                     payload={"from": before, "to": mode})
    return mode
