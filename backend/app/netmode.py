"""The Lab / Offline / Online switch (DECISIONS C54, C64).

The newest row of app.network_switch decides; before the first press NETWORK_MODE from .env is the starting mode (owner,
22 Dec: the app decides, .env is no upper limit). Everything that is about to use the network asks effective() first.

Two more things follow the switch:
- the egress-proxy (no database access) reads the mode from a small file that publish() writes; no file = offline;
- lab data (app.batch.is_lab) is shown only in Lab mode: scope() sets thadam.hide_lab for one connection.
"""

from __future__ import annotations

import logging
import os
import tempfile

import psycopg

from app.audit import record_event
from app.config import Settings
from app.db import connect, hide_lab_data

log = logging.getLogger("thadam.netmode")


def _latest(conn: psycopg.Connection) -> tuple[int, str] | None:
    return conn.execute("SELECT id, mode FROM app.network_switch ORDER BY id DESC LIMIT 1").fetchone()


def effective(conn: psycopg.Connection, settings: Settings) -> Settings:
    """The settings as they count right now."""
    row = _latest(conn)
    if row is None or row[1] == settings.network_mode:
        return settings
    return settings.model_copy(update={"network_mode": row[1]})


def request_key(conn: psycopg.Connection, settings: Settings) -> str:
    """Added to the one-request-per-hour keys, so a request refused in one mode can be made again after a switch."""
    row = _latest(conn)
    return f":s{row[0]}" if row else ""


def scope(conn: psycopg.Connection, settings: Settings) -> None:
    """Hide lab data from this connection unless Lab mode is on."""
    hide_lab_data(conn, settings.network_mode)


def show_all(conn: psycopg.Connection) -> None:
    conn.execute("SELECT set_config('thadam.hide_lab', 'off', false)")


def publish(settings: Settings, mode: str) -> bool:
    """Tell the egress-proxy the mode. False when the file could not be written (the proxy then keeps the old mode)."""
    path = settings.network_mode_file
    if not path:
        return True
    try:
        try:
            with open(path, encoding="ascii") as fh:
                if fh.read(16).strip() == mode:
                    return True
        except FileNotFoundError:
            pass
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(mode)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        return True
    except OSError as exc:
        log.error("cannot write the network mode for the egress-proxy (%s)", exc.__class__.__name__)
        return False


def current_mode(settings: Settings) -> str | None:
    """For the health answer. None when the switch cannot be read: the mode is never guessed. Each reading also repairs the
    egress-proxy's file (first start, or a failed write)."""
    try:
        with connect(settings, "thadam-health") as conn:
            mode = effective(conn, settings).network_mode
    except Exception as exc:
        log.warning("cannot read the network switch (%s)", exc.__class__.__name__)
        return None
    publish(settings, mode)
    return mode


def switch(conn: psycopg.Connection, settings: Settings, mode: str, user_id) -> str:
    """Set the switch. Pressing the current mode changes nothing. The caller commits, then calls publish()."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('thadam.network_switch'))")
    before = effective(conn, settings).network_mode
    if mode != before:
        row = conn.execute("INSERT INTO app.network_switch (mode, switched_by) VALUES (%s, %s) RETURNING id",
                           (mode, user_id)).fetchone()
        record_event(conn, action="network.switched", entity_type="network_switch", entity_id=row[0], actor_id=user_id,
                     payload={"from": before, "to": mode})
    return mode
