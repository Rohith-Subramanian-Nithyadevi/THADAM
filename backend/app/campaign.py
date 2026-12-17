"""Links between websites and the campaigns they form (F22).

A node is a website: the registrable domain's indicator. Two websites are linked when they share something.
Only strong links (cfg.edge_type) put websites into one campaign; a weak link (same server, same registrar ...)
is shown but never merges, however many there are. An analyst's "keep apart" is never overridden by a link.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from html.parser import HTMLParser
from itertools import combinations

import psycopg

from app.audit import record_event
from app.blobstore import BlobStore
from app.config import Settings
from app.db import connect
from app.roles import BANK_OR_GOVERNMENT_HOSTS, FILE_SHARING_HOSTS

PAYMENT_TYPES = ("upi_vpa", "bank_account", "crypto_wallet", "payment_link")
CONTACT_TYPES = ("phone", "whatsapp", "telegram_handle")
# Big shared platforms: two complaints mentioning them says nothing. Lab twins are SYNTHETIC.
PLATFORMS = ("wa.me", "whatsapp.com", "t.me", "telegram.me", "instagram.com", "facebook.com", "fb.com", "youtube.com",
             "youtu.be", "x.com", "twitter.com", "google.com", "bit.ly", "tinyurl.com", "social-lab.test",
             ) + FILE_SHARING_HOSTS + BANK_OR_GOVERNMENT_HOSTS
MAX_SHARED = 50        # a value on more websites than this is too common to link them
MIN_TEMPLATE_TAGS = 50  # smaller pages (error pages, parking pages) look alike by chance
BURST_DAYS = 2
MAX_DOM_BYTES = 5_000_000
ANALYTICS = re.compile(r"\b(G-[A-Z0-9]{8,12}|UA-\d{5,10}-\d{1,3}|GTM-[A-Z0-9]{5,9})\b")


class Refused(Exception):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code, self.status = code, status


class _Shape(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        cls = next((v for k, v in attrs if k == "class" and v), "")
        self.tags.append(f"{tag}.{' '.join(sorted(cls.split()))}" if cls else tag)


def template_hash(html: str) -> str | None:
    """SHA-256 of the page's tag and class order, without any text; None for a page too small to compare."""
    shape = _Shape()
    shape.feed(html)
    if len(shape.tags) < MIN_TEMPLATE_TAGS:
        return None
    return hashlib.sha256("\n".join(shape.tags).encode()).hexdigest()


# ------------------------------------------------------------------ what each website has

SITES = """
SELECT d.indicator_id, d.registrable, i.value_norm FROM app.domain d JOIN app.indicator i ON i.id = d.indicator_id
WHERE NOT EXISTS (SELECT 1 FROM app.indicator_status_fact f WHERE f.indicator_id = d.indicator_id
                  AND f.status = 'whitelisted_benign' AND f.valid_to IS NULL)
ORDER BY d.indicator_id
"""
# Which website a URL or domain indicator stands for.
SITE_OF = """
SELECT u.indicator_id, u.domain_id FROM app.url u WHERE u.domain_id IS NOT NULL
UNION ALL SELECT indicator_id, indicator_id FROM app.domain
"""


def _sites(conn: psycopg.Connection) -> tuple[dict[int, int], dict[int, str], dict[str, int]]:
    """(indicator -> node, node -> name, host -> node). One node per registrable domain."""
    names: dict[int, str] = {}
    by_registrable: dict[str, int] = {}
    alias: dict[int, int] = {}
    hosts: dict[str, int] = {}
    for dom_id, registrable, value in conn.execute(SITES).fetchall():
        if any(value == p or value.endswith("." + p) for p in PLATFORMS):
            continue
        node = by_registrable.setdefault(registrable, dom_id)
        alias[dom_id] = node
        names[node] = registrable
        hosts[value] = hosts[registrable] = node
    site_of = {ind: alias[dom] for ind, dom in conn.execute(SITE_OF).fetchall() if dom in alias}
    return site_of, names, hosts


class _Features:
    def __init__(self) -> None:
        self.by_key: dict[tuple[str, str], dict[int, dict]] = defaultdict(dict)

    def add(self, edge_type: str, key: str | None, node: int | None, proof: dict) -> None:
        if key and node is not None:
            self.by_key[(edge_type, key)].setdefault(node, proof)


def _from_complaints(conn: psycopg.Connection, site_of: dict[int, int], f: _Features) -> None:
    """An ID in a complaint that names exactly one website is tied to that website. It is a strong link only when
    the ID's role there is a payment destination or a scam contact; with no confirmed role it is weak."""
    rows = conn.execute(
        "SELECT s.complaint_revision_id, s.indicator_id, i.type, i.value_display, s.role "
        "FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id "
        "JOIN app.complaint c ON c.latest_revision_id = s.complaint_revision_id").fetchall()
    per_revision: dict[int, list] = defaultdict(list)
    for rev, ind, type_, shown, role in rows:
        per_revision[rev].append((ind, type_, shown, role))
    for rev, seen in per_revision.items():
        nodes = {site_of[ind] for ind, type_, _, role in seen
                 if type_ in ("url", "domain") and ind in site_of
                 and role not in ("legitimate_reference", "evidence_link")}
        if len(nodes) != 1:
            continue
        node = nodes.pop()
        roles: dict[int, set] = defaultdict(set)
        for ind, _, _, role in seen:
            roles[ind].add(role)
        for ind, type_, shown, _ in seen:
            if type_ not in PAYMENT_TYPES + CONTACT_TYPES:
                continue
            got = roles[ind]
            if got & {"victim_own", "legitimate_reference", "evidence_link"}:
                continue
            kind = "payment_id" if type_ in PAYMENT_TYPES else "contact"
            edge_type = kind if got & {"payment_destination", "scam_contact"} else "named_together"
            f.add(edge_type, f"{type_}:{ind}", node,
                  {"source": "complaint", "revision_id": rev, "indicator_id": ind, "value": shown[:200]})


def _from_captures(conn: psycopg.Connection, store: BlobStore, site_of: dict[int, int], hosts: dict[str, int],
                   f: _Features) -> None:
    """The newest successful visit of each address: payment clues, certificate, page structure, redirects."""
    visits = conn.execute(
        "SELECT DISTINCT ON (j.indicator_id) c.id, j.indicator_id, c.tls FROM app.capture c "
        "JOIN app.capture_job j ON j.id = c.job_id WHERE c.outcome = 'success' "
        "ORDER BY j.indicator_id, c.id DESC").fetchall()
    nodes = {cap: site_of[ind] for cap, ind, _ in visits if ind in site_of}
    for cap, ind, tls in visits:
        if cap not in nodes:
            continue
        if tls and tls.get("valid") and tls.get("serial"):
            issuer = json.dumps(tls.get("issuer"), sort_keys=True)
            f.add("cert_serial", f"{issuer}|{tls['serial']}", nodes[cap],
                  {"source": "capture", "capture_id": cap, "value": str(tls["serial"])[:100]})
    ids = list(nodes)
    for cap, ident, type_, shown in conn.execute(
            "SELECT p.capture_id, i.id, i.type, i.value_display FROM app.payment_finding p "
            "JOIN app.indicator i ON i.id = p.identifier_id WHERE p.capture_id = ANY(%s)", (ids,)).fetchall():
        if type_ in PAYMENT_TYPES + CONTACT_TYPES:
            f.add("payment_id" if type_ in PAYMENT_TYPES else "contact", f"{type_}:{ident}", nodes[cap],
                  {"source": "capture", "capture_id": cap, "indicator_id": ident, "value": shown[:200]})
    for cap, url in conn.execute(
            "SELECT capture_id, url FROM app.capture_hop WHERE capture_id = ANY(%s) ORDER BY capture_id, hop_no",
            (ids,)).fetchall():
        host = (re.sub(r"^[a-z][a-z0-9+.-]*://", "", url, flags=re.I).split("/")[0].split("@")[-1]
                .split(":")[0].lower())
        other = hosts.get(host)
        if other is not None and other != nodes[cap]:
            key = "|".join(map(str, sorted((other, nodes[cap]))))
            for node in (nodes[cap], other):
                f.add("redirects_to", key, node, {"source": "capture", "capture_id": cap, "value": url[:200]})
    for cap, sha in conn.execute(
            "SELECT capture_id, sha256 FROM app.capture_artifact WHERE kind = 'dom_html' AND capture_id = ANY(%s)",
            (ids,)).fetchall():
        try:
            data = bytearray()
            for chunk in store.read_verified(bytes(sha).hex()):
                data += chunk
                if len(data) > MAX_DOM_BYTES:
                    break
        except Exception:  # a missing or altered file links nothing; blobcheck reports it
            continue
        html = data[:MAX_DOM_BYTES].decode("utf-8", "replace")
        proof = {"source": "capture", "capture_id": cap, "file_sha256": bytes(sha).hex()}
        shape = template_hash(html)
        f.add("same_template", shape, nodes[cap], {**proof, "value": (shape or "")[:16]})
        for ident in sorted(set(ANALYTICS.findall(html))):
            f.add("analytics_id", ident, nodes[cap], {**proof, "value": ident})


def _from_lookups(conn: psycopg.Connection, alias: dict[int, int], f: _Features) -> None:
    for dom, snap, a, ns in conn.execute(
            "SELECT DISTINCT ON (domain_id) domain_id, id, a, ns FROM app.dns_snapshot WHERE status = 'ok' "
            "ORDER BY domain_id, id DESC").fetchall():
        node = alias.get(dom)
        proof = {"source": "dns", "snapshot_id": snap}
        for ip in a or []:
            addr = str(ip).split("/")[0]
            f.add("same_ip", addr, node, {**proof, "value": addr})
            asn = conn.execute("SELECT asn, id FROM app.ip_snapshot WHERE ip = %s AND asn IS NOT NULL "
                               "ORDER BY id DESC LIMIT 1", (addr,)).fetchone()
            if asn:
                f.add("same_asn", str(asn[0]), node, {"source": "ip_rdap", "snapshot_id": asn[1], "value": f"AS{asn[0]}"})
        for name in ns or []:
            f.add("same_nameserver", name.lower().rstrip("."), node, {**proof, "value": name})


def _from_registration(conn: psycopg.Connection, alias: dict[int, int], f: _Features) -> list[tuple]:
    created: list[tuple] = []
    for dom, snap, registrar, made in conn.execute(
            "SELECT DISTINCT ON (domain_id) domain_id, id, registrar, created_on FROM app.registration_snapshot "
            "WHERE rdap_status = 'ok' OR whois_status = 'ok' ORDER BY domain_id, id DESC").fetchall():
        node = alias.get(dom)
        proof = {"source": "registration", "snapshot_id": snap}
        if node is None:
            continue
        if registrar:
            f.add("same_registrar", registrar.strip().lower(), node, {**proof, "value": registrar[:200]})
        if made:
            created.append((made, node, {**proof, "value": str(made)[:10]}))
    return sorted(created, key=lambda x: (x[0], x[1]))


def find_edges(conn: psycopg.Connection, store: BlobStore) -> tuple[dict[tuple[int, int, str], dict], dict[int, str]]:
    site_of, names, hosts = _sites(conn)
    alias = {ind: node for ind, node in site_of.items()}
    f = _Features()
    _from_complaints(conn, site_of, f)
    _from_captures(conn, store, site_of, hosts, f)
    _from_lookups(conn, alias, f)
    created = _from_registration(conn, alias, f)
    edges: dict[tuple[int, int, str], dict] = {}
    for (edge_type, _key), members in f.by_key.items():
        if not 2 <= len(members) <= MAX_SHARED:
            continue
        for a, b in combinations(sorted(members), 2):
            edges.setdefault((a, b, edge_type), {"a": members[a], "b": members[b]})
    for i, (day, node, proof) in enumerate(created):
        for other_day, other, other_proof in created[i + 1:i + 1 + MAX_SHARED]:
            if (other_day - day).days > BURST_DAYS:
                break
            if other != node:
                a, b = sorted((node, other))
                pa, pb = (proof, other_proof) if a == node else (other_proof, proof)
                edges.setdefault((a, b, "registration_burst"), {"a": pa, "b": pb})
    return edges, names


# ------------------------------------------------------------------ grouping

def group(strong: list[tuple[int, int]], overrides: dict[tuple[int, int], str]) -> list[set[int]]:
    """Connected websites (2 or more). Analyst 'together' pairs first, then strong links; a join that would put an
    'apart' pair into one group is not made."""
    parent: dict[int, int] = {}
    members: dict[int, set[int]] = {}

    def find(x: int) -> int:
        if x not in parent:
            parent[x], members[x] = x, {x}
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    apart = [pair for pair, kind in overrides.items() if kind == "apart"]

    def join(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        union = members[ra] | members[rb]
        if any(x in union and y in union for x, y in apart):
            return
        parent[rb], members[ra] = ra, union
        del members[rb]

    for pair, kind in sorted(overrides.items()):
        if kind == "together":
            join(*pair)
    for pair in sorted(strong):
        join(*pair)
    return sorted((m for m in members.values() if len(m) > 1), key=min)


def _event(conn: psycopg.Connection, campaign_id: int, kind: str, detail: dict, actor=None) -> None:
    conn.execute("INSERT INTO app.campaign_event (campaign_id, kind, actor_id, detail) VALUES (%s, %s, %s, %s)",
                 (campaign_id, kind, actor, json.dumps(detail)))


def regroup(conn: psycopg.Connection, actor=None) -> int:
    """Rebuild membership from the active strong links and the analyst decisions. Returns the number of changes."""
    strong = conn.execute("SELECT e.src_id, e.dst_id FROM app.edge e JOIN cfg.edge_type t ON t.code = e.edge_type "
                          "WHERE e.active AND t.strength = 'strong'").fetchall()
    overrides = {(a, b): kind for a, b, kind in conn.execute(
        "SELECT DISTINCT ON (a_id, b_id) a_id, b_id, kind FROM app.campaign_override "
        "ORDER BY a_id, b_id, id DESC").fetchall()}
    old: dict[int, set[int]] = defaultdict(set)
    for cid, ind in conn.execute("SELECT campaign_id, indicator_id FROM app.campaign_member WHERE removed_at IS NULL").fetchall():
        old[cid].add(ind)
    groups = group([tuple(s) for s in strong], overrides)
    taken: set[int] = set()
    target: list[tuple[int | None, set[int]]] = []
    for g in sorted(groups, key=lambda g: (-len(g), min(g))):
        best = sorted(((-len(g & m), cid) for cid, m in old.items() if g & m and cid not in taken))
        cid = best[0][1] if best else None
        if cid is not None:
            taken.add(cid)
        target.append((cid, g))
    new: dict[int, set[int]] = {}
    changes = 0
    for cid, g in target:
        if cid is None:
            cid = conn.execute("INSERT INTO app.campaign DEFAULT VALUES RETURNING id").fetchone()[0]
            _event(conn, cid, "created", {"websites": sorted(g)}, actor)
            changes += 1
        new[cid] = g
    for cid, members in old.items():
        for ind in sorted(members - new.get(cid, set())):
            conn.execute("UPDATE app.campaign_member SET removed_at = now() WHERE campaign_id = %s AND indicator_id = %s "
                         "AND removed_at IS NULL", (cid, ind))
            moved = next((c for c, g in new.items() if ind in g), None)
            _event(conn, cid, "member_removed" if moved is None else "merged_into",
                   {"website": ind} if moved is None else {"website": ind, "into": moved}, actor)
            changes += 1
    for cid, g in new.items():
        for ind in sorted(g - old.get(cid, set())):
            conn.execute("INSERT INTO app.campaign_member (campaign_id, indicator_id) VALUES (%s, %s)", (cid, ind))
            _event(conn, cid, "member_added", {"website": ind}, actor)
            _reemerged(conn, cid, ind, g - {ind})
            changes += 1
    return changes


def _reemerged(conn: psycopg.Connection, campaign_id: int, website: int, others: set[int]) -> None:
    """F24: a website joining a campaign that was already actioned or closed is a re-emergence lead."""
    status = conn.execute("SELECT status FROM app.campaign WHERE id = %s", (campaign_id,)).fetchone()[0]
    if status not in ("actioned", "closed"):
        return
    at = conn.execute("SELECT max(at) FROM app.campaign_event WHERE campaign_id = %s AND kind = 'status' "
                      "AND detail->>'to' IN ('actioned', 'closed')", (campaign_id,)).fetchone()[0]
    rows = conn.execute(
        "SELECT e.edge_type, t.description_en, e.src_id, e.dst_id, e.evidence FROM app.edge e "
        "JOIN cfg.edge_type t ON t.code = e.edge_type WHERE t.strength = 'strong' AND e.active AND "
        "((e.src_id = %(w)s AND e.dst_id = ANY(%(o)s)) OR (e.dst_id = %(w)s AND e.src_id = ANY(%(o)s))) "
        "ORDER BY e.id", {"w": website, "o": sorted(others)}).fetchall()
    reasons = [{"type": t, "label_en": en, "other": b if a == website else a,
                "value": (ev["a"] if a == website else ev["b"]).get("value")} for t, en, a, b, ev in rows]
    if at is None or not reasons:
        return  # joined only through an analyst decision: not a re-emergence found by THADAM
    lead = conn.execute("INSERT INTO app.reemergence_lead (campaign_id, website_id, campaign_status, actioned_at, reasons) "
                        "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (campaign_id, website_id) DO NOTHING RETURNING id",
                        (campaign_id, website, status, at, json.dumps(reasons))).fetchone()
    if lead:
        record_event(conn, action="campaign.reemerged", entity_type="campaign", entity_id=str(campaign_id),
                     payload={"website": website, "lead": lead[0], "reasons": len(reasons)})


LOCK = 770022  # one rebuild or analyst change at a time


def rebuild(conn: psycopg.Connection, store: BlobStore) -> dict:
    """Find the links again and regroup. Safe to run at any time; a run that changes nothing writes nothing new."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
    edges, _ = find_edges(conn, store)
    before = conn.execute("SELECT count(*) FROM app.edge WHERE active").fetchone()[0]
    fresh = 0
    conn.execute("UPDATE app.edge SET active = false WHERE active AND NOT (src_id::text || ':' || dst_id::text || ':' "
                 "|| edge_type) = ANY(%s)", ([f"{a}:{b}:{t}" for a, b, t in edges],))
    for (a, b, edge_type), proof in edges.items():
        row = conn.execute(
            "INSERT INTO app.edge (src_id, dst_id, edge_type, evidence) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (src_id, dst_id, edge_type) DO UPDATE SET last_seen_at = now(), active = true, "
            "evidence = EXCLUDED.evidence RETURNING (xmax = 0)", (a, b, edge_type, json.dumps(proof))).fetchone()
        fresh += bool(row[0])
    changes = regroup(conn)
    if fresh or changes or before != len(edges):
        record_event(conn, action="campaign.rebuilt", entity_type="campaign", entity_id="all",
                     payload={"links": len(edges), "new_links": fresh, "membership_changes": changes})
    return {"links": len(edges), "new_links": fresh, "membership_changes": changes}


# ------------------------------------------------------------------ analyst actions

def _members(conn: psycopg.Connection, campaign_id: int) -> list[int]:
    return [r[0] for r in conn.execute("SELECT indicator_id FROM app.campaign_member WHERE campaign_id = %s AND removed_at IS NULL",
                                       (campaign_id,)).fetchall()]


def _override(conn: psycopg.Connection, a: int, b: int, kind: str, actor, reason: str) -> None:
    conn.execute("INSERT INTO app.campaign_override (a_id, b_id, kind, actor_id, reason) VALUES (%s, %s, %s, %s, %s)",
                 (min(a, b), max(a, b), kind, actor, reason))


def split(conn: psycopg.Connection, campaign_id: int, website_id: int, actor, reason: str) -> None:
    """Take one website out of a campaign and keep it out."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
    members = _members(conn, campaign_id)
    if website_id not in members:
        raise Refused("not_a_member", 404)
    for other in members:
        if other != website_id:
            _override(conn, website_id, other, "apart", actor, reason)
    _event(conn, campaign_id, "split", {"website": website_id, "reason": reason}, actor)
    record_event(conn, action="campaign.split", entity_type="campaign", entity_id=str(campaign_id), actor_id=actor,
                 payload={"website": website_id})
    regroup(conn, actor)


def merge(conn: psycopg.Connection, first: int, second: int, actor, reason: str) -> int:
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK,))
    if first == second:
        raise Refused("same_campaign", 422)
    a, b = _members(conn, first), _members(conn, second)
    if not a or not b:
        raise Refused("not_found", 404)
    for x in a:
        for y in b:
            _override(conn, x, y, "together", actor, reason)
    for cid, other in ((first, second), (second, first)):
        _event(conn, cid, "merge", {"with": other, "reason": reason}, actor)
    record_event(conn, action="campaign.merged", entity_type="campaign", entity_id=str(first), actor_id=actor,
                 payload={"other": second})
    regroup(conn, actor)
    return conn.execute("SELECT campaign_id FROM app.campaign_member WHERE indicator_id = %s AND removed_at IS NULL", (a[0],)).fetchone()[0]


def set_status(conn: psycopg.Connection, campaign_id: int, status: str, actor, reason: str) -> None:
    row = conn.execute("SELECT status FROM app.campaign WHERE id = %s FOR UPDATE", (campaign_id,)).fetchone()
    if row is None:
        raise Refused("not_found", 404)
    if row[0] == status:
        raise Refused("already_in_that_status")
    conn.execute("UPDATE app.campaign SET status = %s WHERE id = %s", (status, campaign_id))
    _event(conn, campaign_id, "status", {"from": row[0], "to": status, "reason": reason}, actor)
    record_event(conn, action="campaign.status", entity_type="campaign", entity_id=str(campaign_id), actor_id=actor,
                 payload={"from": row[0], "to": status})


# ------------------------------------------------------------------ reading

def code(campaign_id: int, created_at) -> str:
    return f"CMP-{created_at.year}-{campaign_id:04d}"


SUMMARY = """
WITH site AS (SELECT u.indicator_id, d2.registrable FROM app.url u JOIN app.domain d2 ON d2.indicator_id = u.domain_id
              UNION ALL SELECT indicator_id, registrable FROM app.domain),
m AS (SELECT cm.campaign_id, d.registrable FROM app.campaign_member cm JOIN app.domain d USING (indicator_id)
      WHERE cm.removed_at IS NULL),
r AS (SELECT DISTINCT m.campaign_id, rec.complaint_id FROM m JOIN site ON site.registrable = m.registrable
      JOIN app.record rec ON rec.indicator_id = site.indicator_id)
SELECT c.id, c.status, c.created_at,
       (SELECT count(*) FROM m WHERE m.campaign_id = c.id),
       (SELECT count(*) FROM r WHERE r.campaign_id = c.id),
       (SELECT coalesce(sum(v.fraud_amount), 0) FROM r JOIN app.complaint p ON p.id = r.complaint_id
        JOIN app.complaint_revision v ON v.id = p.latest_revision_id WHERE r.campaign_id = c.id),
       (SELECT array_agg(m.registrable ORDER BY m.registrable) FROM m WHERE m.campaign_id = c.id),
       (SELECT count(*) FROM app.reemergence_lead l WHERE l.campaign_id = c.id)
FROM app.campaign c WHERE EXISTS (SELECT 1 FROM m WHERE m.campaign_id = c.id)
  AND (%(id)s::bigint IS NULL OR c.id = %(id)s)
ORDER BY 5 DESC, 4 DESC, c.id LIMIT 500
"""


def summaries(conn: psycopg.Connection, campaign_id: int | None = None) -> list[dict]:
    return [{"id": i, "code": code(i, made), "status": status, "websites": n, "complaints": comp,
             "reported_amount": float(amount), "names": names[:20], "leads": leads}
            for i, status, made, n, comp, amount, names, leads in conn.execute(SUMMARY, {"id": campaign_id}).fetchall()]


def detail(conn: psycopg.Connection, campaign_id: int) -> dict | None:
    """One campaign with its websites, every link that has an end inside it (strong and weak) and its history."""
    found = summaries(conn, campaign_id)
    if not found:
        return None
    members = _members(conn, campaign_id)
    links = conn.execute(
        "SELECT e.src_id, e.dst_id, e.edge_type, t.strength, t.description_en, t.description_ta, e.evidence "
        "FROM app.edge e JOIN cfg.edge_type t ON t.code = e.edge_type "
        "WHERE e.active AND (e.src_id = ANY(%(m)s) OR e.dst_id = ANY(%(m)s)) ORDER BY t.strength, e.edge_type, e.id",
        {"m": members}).fetchall()
    ids = sorted({x for row in links for x in row[:2]} | set(members))
    names = dict(conn.execute("SELECT indicator_id, registrable FROM app.domain WHERE indicator_id = ANY(%s)",
                              (ids,)).fetchall())
    inside = set(members)
    events = conn.execute(
        "SELECT e.kind, u.username, e.detail, e.at FROM app.campaign_event e "
        "LEFT JOIN app.app_user u ON u.id = e.actor_id WHERE e.campaign_id = %s ORDER BY e.id DESC LIMIT 200",
        (campaign_id,)).fetchall()
    leads = conn.execute(
        "SELECT l.id, d.registrable, l.campaign_status, l.actioned_at, l.detected_at, l.reasons FROM app.reemergence_lead l "
        "JOIN app.domain d ON d.indicator_id = l.website_id WHERE l.campaign_id = %s ORDER BY l.id DESC",
        (campaign_id,)).fetchall()
    return {**found[0],
            "leads": [{"id": i, "website": w, "campaign_status": st, "actioned_at": a.isoformat(),
                       "detected_at": d.isoformat(), "gap_days": round((d - a).total_seconds() / 86400, 1),
                       "reasons": r} for i, w, st, a, d, r in leads],
            "members": [{"id": m, "name": names[m]} for m in sorted(members, key=lambda x: names[x])],
            "links": [{"a": {"id": a, "name": names[a], "member": a in inside, "proof": proof["a"]},
                       "b": {"id": b, "name": names[b], "member": b in inside, "proof": proof["b"]},
                       "type": t, "strength": s, "label_en": en, "label_ta": ta}
                      for a, b, t, s, en, ta, proof in links],
            "history": [{"kind": k, "by": who, "detail": d, "at": at.isoformat()} for k, who, d, at in events]}


def tick(settings: Settings) -> dict:
    with connect(settings, "thadam-campaign") as conn:
        out = rebuild(conn, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes))
        conn.commit()
    return out
