"""Unit tests for how component results combine into one overall status.

Rule being tested: the system is "ok" only when every REQUIRED component was
actually checked and answered "ok". "unknown" is never treated as "ok".
"""

from app.health import Component, overall_status


def comp(name: str, status: str, required: bool = True) -> Component:
    return Component(name=name, label=name, required=required, status=status, detail="", reason_code="db_ok")


def test_all_required_ok_is_ok():
    assert overall_status([comp("a", "ok"), comp("b", "ok")]) == "ok"


def test_required_down_is_degraded():
    assert overall_status([comp("a", "ok"), comp("b", "down")]) == "degraded"


def test_required_unknown_is_degraded_not_ok():
    # Unknown must never silently count as healthy.
    assert overall_status([comp("a", "ok"), comp("b", "unknown")]) == "degraded"


def test_optional_down_does_not_degrade():
    assert overall_status([comp("a", "ok"), comp("llm", "down", required=False)]) == "ok"


def test_empty_list_is_degraded():
    # Nothing checked means nothing is known to work.
    assert overall_status([]) == "degraded"
