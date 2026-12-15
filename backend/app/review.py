"""Human verification and maker-checker (F12, PS (l), DECISIONS C15, C27).

The AI classification is a recommendation only. An Analyst or Reviewer takes one of the PS (l) actions on a record
(one complaint x one website); a different Reviewer approves the final decision. The database enforces the same
rules in triggers (author = transaction user; maker worked out from the record; checker not a recent decider), so
this module mostly turns those rules into plain answers before they are hit. Every action is audited.
"""

from __future__ import annotations

import psycopg

from app.audit import record_event

FINAL = ("confirmed", "modified", "rejected", "benign_false_positive")
STATE_OF = {"accept": "confirmed", "reject": "rejected", "modify": "modified", "select_other_category": "modified",
            "requires_further_examination": "needs_examination",
            "mark_benign_false_positive": "benign_false_positive"}
KEEP_STATE = ("add_remark", "record_evidence")
ACTIONS = tuple(STATE_OF) + KEEP_STATE
NEEDS_PROPOSAL = ("accept", "reject", "modify")
FRAUD_TYPE_OFFICER = ("modify", "select_other_category")  # accept takes the AI's; others carry none (CHECK too)


class Refused(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


# ------------------------------------------------------------------ records

RECORDS_OF_BATCH = (
    "INSERT INTO app.record (complaint_id, indicator_id, batch_id) "
    "SELECT DISTINCT cr.complaint_id, s.indicator_id, br.batch_id FROM app.batch_row br "
    "JOIN app.complaint_revision cr ON cr.id = br.complaint_revision_id "
    "JOIN app.sighting s ON s.complaint_revision_id = cr.id "
    "JOIN app.indicator i ON i.id = s.indicator_id "
    "WHERE br.batch_id = %s AND i.type IN ('url', 'domain') ON CONFLICT DO NOTHING")


def create_records(conn: psycopg.Connection, batch_id: int) -> int:
    """One record per complaint x website named in it (URL or domain as written). Safe to run again."""
    return conn.execute(RECORDS_OF_BATCH, (batch_id,)).rowcount


# ------------------------------------------------------------------ decisions

RECORD_LOCK = 0x7265_6300_0000_0000  # + record id: one decision or approval on a record at a time


def _lock(conn, record_id: int) -> bool:
    """Serialise work on one record (an advisory lock: row locks would need UPDATE rights on insert-only rows)."""
    if conn.execute("SELECT 1 FROM app.record WHERE id = %s", (record_id,)).fetchone() is None:
        return False
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (RECORD_LOCK + record_id,))
    return True


def _top(top3):
    return top3[0]["code"] if top3 and isinstance(top3[0], dict) else None


def _proposal(conn, record_id: int):
    return conn.execute("SELECT id, website_type_top3, fraud_type_top3 FROM app.classification_proposal "
                        "WHERE record_id = %s "
                        "ORDER BY id DESC LIMIT 1", (record_id,)).fetchone()


def decide(conn: psycopg.Connection, record_id: int, user_id, action: str, website_type: str | None = None,
           remarks: str | None = None, evidence: list[str] | None = None,
           fraud_type: str | None = None) -> tuple[int, str]:
    """Store one PS (l) action. Returns (decision id, record state after it)."""
    if not _lock(conn, record_id):
        raise Refused(404, "not_found")
    if action not in ACTIONS:
        raise Refused(422, "unknown_action")
    evidence = evidence or []
    if fraud_type is not None and action not in FRAUD_TYPE_OFFICER:
        raise Refused(422, "fraud_type_not_allowed_here")
    if action == "add_remark" and not remarks:
        raise Refused(422, "remarks_required")
    if action == "record_evidence" and not evidence:
        raise Refused(422, "evidence_required")
    if evidence:
        found = conn.execute("SELECT count(*) FROM app.artifact_blob WHERE sha256 = ANY(%s::bytea[])",
                             ([bytes.fromhex(e) for e in evidence],)).fetchone()[0]
        if found != len(set(evidence)):
            raise Refused(422, "evidence_not_stored")
    proposal_id = None
    if action in NEEDS_PROPOSAL:
        prop = _proposal(conn, record_id)
        if prop is None:
            raise Refused(409, "no_ai_classification")
        proposal_id, top3, fraud_top3 = prop
        ai_choice = _top(top3)
        if action == "accept":
            website_type, fraud_type = ai_choice, _top(fraud_top3)
        elif action == "reject":
            website_type = None
        elif not website_type or website_type == ai_choice:
            raise Refused(422, "modify_needs_another_type")
    elif action == "select_other_category":
        if not website_type:
            raise Refused(422, "website_type_required")
    elif action == "mark_benign_false_positive":
        website_type = "benign_legitimate"
    else:
        website_type = None
    if website_type is not None and conn.execute("SELECT 1 FROM gov.website_type WHERE code = %s AND active",
                                                 (website_type,)).fetchone() is None:
        raise Refused(422, "unknown_website_type")
    if fraud_type is not None and conn.execute("SELECT 1 FROM gov.fraud_type WHERE code = %s AND active",
                                               (fraud_type,)).fetchone() is None:
        raise Refused(422, "unknown_fraud_type")
    current = conn.execute("SELECT app.record_state(%s)::text", (record_id,)).fetchone()[0]
    state = STATE_OF.get(action, current)
    did = conn.execute(
        "INSERT INTO app.review_decision (record_id, action, resulting_state, website_type_code, fraud_type_code, "
        "proposal_id, remarks, evidence_sha256, decided_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::bytea[], %s) "
        "RETURNING id", (record_id, action, state, website_type, fraud_type, proposal_id, remarks,
                         [bytes.fromhex(e) for e in evidence], user_id)).fetchone()[0]
    record_event(conn, action="review.decision", entity_type="record", entity_id=record_id, actor_id=user_id,
                 payload={"decision_id": did, "action": action, "state": state, "website_type": website_type,
                          "fraud_type": fraud_type, "proposal_id": proposal_id, "evidence": evidence, "has_remarks": bool(remarks)})
    return did, state


# ------------------------------------------------------------------ approval

def approve(conn: psycopg.Connection, record_id: int, user_id, decision: str, remark: str | None) -> int:
    if not _lock(conn, record_id):
        raise Refused(404, "not_found")
    if decision not in ("approved", "returned"):
        raise Refused(422, "unknown_decision")
    if decision == "returned" and not remark:
        raise Refused(422, "remark_required")
    try:
        with conn.transaction():
            aid, maker, decision_id = conn.execute(
                "INSERT INTO app.approval (subject_type, subject_id, maker_id, checker_id, decision, remark) "
                "VALUES ('record', %s, %s, %s, %s, %s) RETURNING id, maker_id, decision_id",
                (record_id, user_id, user_id, decision, remark)).fetchone()
    except psycopg.errors.RaiseException as exc:
        raise _refusal(str(exc)) from None
    except psycopg.errors.CheckViolation:
        raise Refused(403, "checker_is_the_maker") from None
    record_event(conn, action="review.approval", entity_type="record", entity_id=record_id, actor_id=user_id,
                 payload={"approval_id": aid, "decision": decision, "decision_id": decision_id, "maker": str(maker),
                          "has_remark": bool(remark)})
    return aid


def _refusal(message: str) -> Refused:
    if "nothing to approve" in message:
        return Refused(409, "nothing_to_approve")
    if "decided on this record" in message or "author" in message:
        return Refused(403, "checker_made_a_decision")
    return Refused(403, "checker_not_allowed")


def approve_rule_config(conn: psycopg.Connection, config_id: int, user_id) -> int:
    """F11 activation goes through the same maker-checker trigger (maker = the config's author)."""
    try:
        with conn.transaction():
            return conn.execute(
                "INSERT INTO app.approval (subject_type, subject_id, maker_id, checker_id, decision) "
                "VALUES ('rule_config', %s, %s, %s, 'approved') RETURNING id", (config_id, user_id, user_id)
            ).fetchone()[0]
    except psycopg.errors.RaiseException as exc:
        raise _refusal(str(exc)) from None


# ------------------------------------------------------------------ red flags

def confirm_flag(conn: psycopg.Connection, flag_id: int, user_id, state: str, remark: str | None) -> int:
    row = conn.execute("SELECT f.result, f.rule_code, r.indicator_id, r.id FROM app.flag_result f "
                       "JOIN app.score_run r ON r.id = f.score_run_id WHERE f.id = %s", (flag_id,)).fetchone()
    if row is None:
        raise Refused(404, "not_found")
    if state not in ("confirmed", "rejected"):
        raise Refused(422, "unknown_state")
    if row[0] is None:
        raise Refused(422, "unknown_outcome_cannot_be_confirmed")
    cid = conn.execute("INSERT INTO app.flag_confirmation (flag_result_id, state, remark, confirmed_by) "
                       "VALUES (%s, %s, %s, %s) RETURNING id", (flag_id, state, remark, user_id)).fetchone()[0]
    record_event(conn, action="review.flag", entity_type="flag_result", entity_id=flag_id, actor_id=user_id,
                 payload={"confirmation_id": cid, "state": state, "rule_code": row[1], "indicator_id": row[2],
                          "score_run_id": row[3], "result": row[0], "has_remark": bool(remark)})
    return cid


def human_states(conn: psycopg.Connection, indicator_id: int, run_id: int) -> dict[str, dict]:
    """Latest confirmation per rule for a website, over all its runs. `current` is true only when it was made on
    this run; one made on an older score is shown, marked not current, for the officer to look at again."""
    rows = conn.execute(
        "SELECT DISTINCT ON (f.rule_code) f.rule_code, c.state::text, u.username, c.at, c.remark, f.score_run_id "
        "FROM app.flag_confirmation c JOIN app.flag_result f ON f.id = c.flag_result_id "
        "JOIN app.score_run r ON r.id = f.score_run_id JOIN app.app_user u ON u.id = c.confirmed_by "
        "WHERE r.indicator_id = %s ORDER BY f.rule_code, c.id DESC", (indicator_id,)).fetchall()
    return {r[0]: {"state": r[1], "by": r[2], "at": r[3], "remark": r[4], "run_id": r[5],
                   "current": r[5] == run_id} for r in rows}


# ------------------------------------------------------------------ reading

def view(conn: psycopg.Connection, record_id: int) -> dict | None:
    row = conn.execute(
        "SELECT r.id, r.created_at, c.id, c.ncrp_ack_no, i.id, i.type::text, i.value_norm, app.record_state(r.id)::text, "
        "(SELECT max(cr.id) FROM app.complaint_revision cr WHERE cr.complaint_id = c.id), c.is_synthetic "
        "FROM app.record r JOIN app.complaint c ON c.id = r.complaint_id JOIN app.indicator i ON i.id = r.indicator_id "
        "WHERE r.id = %s", (record_id,)).fetchone()
    if row is None:
        return None
    decisions = conn.execute(
        "SELECT d.id, d.action::text, d.resulting_state::text, d.website_type_code, d.proposal_id, d.remarks, "
        "ARRAY(SELECT encode(e, 'hex') FROM unnest(d.evidence_sha256) e), u.username, u.role::text, d.decided_at, "
        "d.fraud_type_code "
        "FROM app.review_decision d JOIN app.app_user u ON u.id = d.decided_by WHERE d.record_id = %s ORDER BY d.id",
        (record_id,)).fetchall()
    approvals = conn.execute(
        "SELECT a.id, a.decision, a.decision_id, a.remark, u.username, a.at FROM app.approval a "
        "JOIN app.app_user u ON u.id = a.checker_id WHERE a.subject_type = 'record' AND a.subject_id = %s "
        "ORDER BY a.id", (record_id,)).fetchall()
    prop = conn.execute("SELECT id, created_at, website_type_top3, confidence::text, abstained, is_synthetic "
                        "FROM app.classification_proposal WHERE record_id = %s ORDER BY id DESC LIMIT 1",
                        (record_id,)).fetchone()
    others = conn.execute("SELECT o.id, i.value_norm FROM app.record o JOIN app.indicator i ON i.id = o.indicator_id "
                          "WHERE o.complaint_id = %s AND o.id <> %s ORDER BY o.id LIMIT 50", (row[2], record_id)).fetchall()
    final = [d for d in decisions if d[1] not in KEEP_STATE]
    wt = None
    if final and final[-1][3]:
        t = conn.execute("SELECT code, label_ps, label_ta FROM gov.website_type WHERE code = %s",
                         (final[-1][3],)).fetchone()
        wt = {"code": t[0], "label_ps": t[1], "label_ta": t[2]}
    ft = None
    if final and final[-1][10]:
        t = conn.execute("SELECT t.code, t.label, t.label_ta, t.is_placeholder, c.code, c.label, c.label_ta "
                         "FROM gov.fraud_type t LEFT JOIN gov.fraud_category c ON c.code = t.category_code "
                         "WHERE t.code = %s", (final[-1][10],)).fetchone()
        ft = {"code": t[0], "label": t[1], "label_ta": t[2], "placeholder": t[3],
              "category": None if t[4] is None else {"code": t[4], "label": t[5], "label_ta": t[6]}}
    approval = {"state": "none"}
    if final and final[-1][2] in FINAL:
        on_latest = [a for a in approvals if a[2] == final[-1][0]]
        if on_latest:
            a = on_latest[-1]
            approval = {"state": a[1], "by": a[4], "at": a[5], "remark": a[3]}
        else:
            approval = {"state": "pending"}
    return {
        "id": row[0], "created_at": row[1], "complaint": {"id": row[2], "ncrp_ack_no": row[3],
                                                                     "revision_id": row[8], "synthetic": row[9]},
        "other_websites": [{"id": o[0], "value": o[1]} for o in others],
        "website": {"id": row[4], "type": row[5], "value": row[6]}, "state": row[7], "website_type": wt, "fraud_type": ft,
        "approval": approval,
        "proposal": None if prop is None else {"id": prop[0], "created_at": prop[1], "website_type_top3": prop[2],
                                               "confidence": prop[3], "abstained": prop[4], "synthetic": prop[5]},
        "decisions": [dict(zip(("id", "action", "state", "website_type", "proposal_id", "remarks", "evidence", "by",
                                "by_role", "at", "fraud_type"), d)) for d in decisions],
        "approvals": [dict(zip(("id", "decision", "decision_id", "remark", "by", "at"), a)) for a in approvals],
    }
