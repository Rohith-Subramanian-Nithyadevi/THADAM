"""Correlation (F08, ARCHITECTURE step S3): domain parts, Previously Reported, allow-list, look-alikes.

For every indicator found in a batch's complaints:
- a domain gets its parts: the registrable name from the Public Suffix List (private suffixes included, so
  `x.netlify.app` is its own site), the name without its ending (the look-alike key), the ending, the readable
  form of an international name and its homoglyph skeleton; a URL gets scheme, host, path and kept query;
- an indicator also seen in an EARLIER batch gets the fact "previously_reported" (repeats inside one batch only
  raise the count);
- a domain on the allow-list gets "whitelisted_benign"; the database shows it only when no fact ranked 30 or
  more exists (app.primary_status), so an allow-list never hides intelligence;
- a domain is compared with brands' genuine sites and with domains seen before; every match stores which
  similarity fired and its score.

Data files (downloaded once on 13 Dec 2026 with the owner's permission, never refreshed online):
`data/public_suffix_list.dat` (publicsuffix.org, MPL-2.0) and `data/confusables.txt` (unicode.org, Unicode licence).
Nothing here calls the network or the model.
"""
from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

import psycopg

from app.audit import record_event
from app.config import Settings
from app.db import connect

log = logging.getLogger("thadam.correlate")

DATA = Path(__file__).parent / "data"
IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


# ------------------------------------------------------------------ Public Suffix List
@lru_cache(maxsize=1)
def _psl() -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """(rules, wildcard bases, exceptions), all in ASCII (punycode) form like our stored hosts."""
    rules, wild, exc = set(), set(), set()
    for line in (DATA / "public_suffix_list.dat").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        rule = line.split()[0].lower()
        target = rules
        if rule.startswith("!"):
            target, rule = exc, rule[1:]
        elif rule.startswith("*."):
            target, rule = wild, rule[2:]
        try:
            rule = ".".join(lab if lab.isascii() else lab.encode("idna").decode("ascii") for lab in rule.split("."))
        except UnicodeError:
            continue
        target.add(rule)
    return frozenset(rules), frozenset(wild), frozenset(exc)


def psl_version() -> str:
    for line in (DATA / "public_suffix_list.dat").read_text(encoding="utf-8").splitlines()[:40]:
        if line.startswith("// VERSION:"):
            return line.split(":", 1)[1].strip()
    return "unknown"


def _suffix_labels(labels: list[str]) -> int:
    """How many trailing labels form the public suffix (PSL algorithm; the default rule "*" gives 1)."""
    rules, wild, exc = _psl()
    best = 1
    for i in range(len(labels)):
        cand = labels[i:]
        name = ".".join(cand)
        if name in exc:
            return len(cand) - 1
        if name in rules:
            best = max(best, len(cand))
        if len(cand) >= 2 and ".".join(cand[1:]) in wild:
            best = max(best, len(cand))
    return best


# ------------------------------------------------------------------ Unicode confusables skeleton (D5)
@lru_cache(maxsize=1)
def _confusables() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (DATA / "confusables.txt").read_text(encoding="utf-8-sig").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(";")]
        if len(parts) < 2:
            continue
        out[chr(int(parts[0], 16))] = "".join(chr(int(h, 16)) for h in parts[1].split())
    return out


def confusables_version() -> str:
    for line in (DATA / "confusables.txt").read_text(encoding="utf-8-sig").splitlines()[:20]:
        if line.startswith("# Version:"):
            return line.split(":", 1)[1].strip()
    return "unknown"


def skeleton(text: str) -> str:
    """UTS #39 skeleton (NFD, map each character to its prototype, NFD again), then lower case so that a digit
    mapped to a capital letter ("0" -> "O") compares with the lower-case letter used in domain names."""
    table = _confusables()
    s = unicodedata.normalize("NFD", text)
    s = unicodedata.normalize("NFD", "".join(table.get(ch, ch) for ch in s))
    return s.casefold()


# ------------------------------------------------------------------ domain parts
@dataclass(frozen=True)
class DomainParts:
    registrable: str   # ASCII (punycode) form, e.g. sbi-kyc.top
    label: str         # registrable minus suffix, ASCII form: the trigram look-alike key
    suffix: str
    unicode_form: str  # readable form of the registrable name
    ulabel: str        # readable form of the label: edit distance and Jaro-Winkler compare this
    skeleton: str
    label_len: int


def _to_unicode(label: str) -> str:
    if label.startswith("xn--"):
        try:
            return label[4:].encode("ascii").decode("punycode")
        except (UnicodeError, ValueError):
            return label
    return label


def domain_parts(host: str) -> DomainParts | None:
    """Parts of a host name already normalised by the F06 rules (lower case, punycode). None for an IP address,
    an empty name or a name that is only a public suffix."""
    host = host.strip().rstrip(".").lower()
    if not host or IPV4.match(host):
        return None
    labels = host.split(".")
    if any(not lab for lab in labels):
        return None
    n = _suffix_labels(labels)
    if n >= len(labels):
        return None
    reg = labels[-(n + 1):]
    ulabel = _to_unicode(reg[0])
    return DomainParts(registrable=".".join(reg), label=reg[0], suffix=".".join(reg[1:]),
                       unicode_form=".".join(_to_unicode(lab) for lab in reg), ulabel=ulabel,
                       skeleton=skeleton(ulabel), label_len=len(ulabel))


# ------------------------------------------------------------------ distances (own code; no RapidFuzz)
def levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def jaro_winkler(a: str, b: str, prefix_scale: float = 0.1) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    window = max(0, max(len(a), len(b)) // 2 - 1)
    am, bm = [False] * len(a), [False] * len(b)
    matches = 0
    for i, ca in enumerate(a):
        for j in range(max(0, i - window), min(len(b), i + window + 1)):
            if not bm[j] and b[j] == ca:
                am[i] = bm[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    bs = [b[j] for j in range(len(b)) if bm[j]]
    t = sum(ca != bs[k] for k, ca in enumerate(c for i, c in enumerate(a) if am[i])) / 2
    jaro = (matches / len(a) + matches / len(b) + (matches - t) / matches) / 3
    prefix = 0
    for ca, cb in zip(a[:4], b[:4]):
        if ca != cb:
            break
        prefix += 1
    return jaro + prefix * prefix_scale * (1 - jaro)


# ------------------------------------------------------------------ look-alike rules
@dataclass(frozen=True)
class Match:
    method: str
    score: float


def compare(new: DomainParts, known: DomainParts, max_edit: int = 2, min_jw: float = 0.90,
            short_label: int = 5) -> list[Match]:
    """Which similarities fire between two different sites. A short name (either label at most `short_label`
    characters) needs two signals before edit distance or Jaro-Winkler counts (dossier F3 pitfall)."""
    if new.registrable == known.registrable:
        return []
    if new.label == known.label:
        return [Match("tld_variant", 1.0)] if new.suffix != known.suffix else []
    a, b = new.ulabel, known.ulabel
    short = min(len(a), len(b)) <= short_label
    skel = new.skeleton == known.skeleton
    d = levenshtein(a, b)
    ed = 1 <= d <= (1 if short else max_edit)
    jw = jaro_winkler(a, b)
    jw_ok = jw >= min_jw
    out = [Match("confusable_skeleton", 1.0)] if skel else []
    if short and (skel + ed + jw_ok) < 2:
        return out
    if ed:
        out.append(Match("edit_distance", round(1 - d / max(len(a), len(b)), 4)))
    if jw_ok:
        out.append(Match("jaro_winkler", round(jw, 4)))
    return out


def brand_lure(parts: DomainParts, keywords: list[str]) -> float | None:
    """A brand keyword (3+ characters) as a whole part of the label ("labbank-kyc-update"). Score = the share
    of the label that is the brand name."""
    best = None
    for kw in keywords:
        kw = kw.lower()
        if len(kw) < 3:
            continue
        if re.search(rf"(?:^|[-0-9]){re.escape(kw)}(?:$|[-0-9])", parts.ulabel):
            score = round(len(kw) / len(parts.ulabel), 4)
            best = score if best is None else max(best, score)
    return best


# ------------------------------------------------------------------ the worker job
def dispatch(settings: Settings, batch_id: int) -> None:
    """Send the correlation task. If the queue is down, the work item stays queued and the reaper sends it later."""
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.correlate_batch", args=[batch_id, settings.postgres_db])
    except Exception as exc:  # pragma: no cover - depends on Redis being down
        log.warning("could not queue correlation of batch %s now (%s); the reaper will retry", batch_id,
                    exc.__class__.__name__)


def _lease(conn: psycopg.Connection, settings: Settings, batch_id: int, worker_id: str):
    return conn.execute(
        "UPDATE app.work_item SET state = 'leased', lease_owner = %s, lease_until = now() + make_interval(secs => %s), "
        "attempts = attempts + 1, updated_at = now() "
        "WHERE stage = 'correlate' AND subject_type = 'batch' AND subject_id = %s AND attempts < max_attempts "
        "AND (state = 'queued' OR (state = 'leased' AND lease_until < now())) RETURNING id",
        (worker_id[:100], settings.lease_seconds, batch_id)).fetchone()


BATCH_INDICATORS = (
    "SELECT DISTINCT i.id, i.type::text, i.value_norm FROM app.sighting s "
    "JOIN app.batch_row br ON br.complaint_revision_id = s.complaint_revision_id "
    "JOIN app.indicator i ON i.id = s.indicator_id WHERE br.batch_id = %s ORDER BY i.id")

PREVIOUSLY_REPORTED = (
    "INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) "
    "SELECT s.indicator_id, 'previously_reported', 'internal_complaints', "
    "'Seen in an earlier batch (first on ' || to_char(min(b.uploaded_at) AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD') || ')' "
    "FROM app.sighting s JOIN app.batch_row br ON br.complaint_revision_id = s.complaint_revision_id "
    "JOIN app.batch b ON b.id = br.batch_id "
    "WHERE s.indicator_id = ANY(%s) AND (b.uploaded_at, b.id) < (SELECT uploaded_at, id FROM app.batch WHERE id = %s) "
    "GROUP BY s.indicator_id "
    "ON CONFLICT (indicator_id, status, source) WHERE valid_to IS NULL DO NOTHING")

# Three separate lookups joined by UNION so each uses its own index (label b-tree, skeleton b-tree, label trigram).
# Run only through candidates() below.
CANDIDATES = (
    "SELECT d.indicator_id, i.value_norm, d.registrable FROM ("
    " SELECT indicator_id FROM app.domain WHERE label = %(label)s"
    " UNION SELECT indicator_id FROM app.domain WHERE skeleton = %(skel)s"
    " UNION SELECT indicator_id FROM app.domain WHERE label %% %(label)s"
    ") c JOIN app.domain d ON d.indicator_id = c.indicator_id JOIN app.indicator i ON i.id = d.indicator_id "
    "WHERE d.indicator_id < %(id)s AND d.registrable <> %(reg)s AND NOT (d.registrable = ANY(%(brand_sites)s)) "
    "ORDER BY similarity(d.label, %(label)s) DESC, d.indicator_id LIMIT 200")

def candidates(conn: psycopg.Connection, ind_id: int, p: DomainParts, brand_sites: list[str]) -> list[tuple]:
    """Earlier domains that may resemble `p` (same label, same skeleton, or trigram-similar label).

    Planner note (MEASURED at 50,000 SYNTHETIC domains, tools/bench_lookalike.py): one WHERE with OR read the whole
    table (median 187 ms); with UNION the planner still flipped between the trigram index (2 ms) and a full read
    (178 ms) from run to run, because its row estimate for "%" depends on sampled statistics. So full-table reads
    are switched off for this one statement (SET LOCAL, put back right after), and it is not prepared."""
    conn.execute("SET LOCAL enable_seqscan = off")
    try:
        return conn.execute(CANDIDATES, {"id": ind_id, "reg": p.registrable, "brand_sites": brand_sites,
                                         "label": p.label, "skel": p.skeleton}, prepare=False).fetchall()
    finally:
        conn.execute("SET LOCAL enable_seqscan = on")


INSERT_MATCH = (
    "INSERT INTO app.lookalike_match (indicator_id, matched_indicator_id, brand_id, matched_domain, method, score) "
    "VALUES (%s, %s, %s, %s, %s::app.lookalike_method, %s) ON CONFLICT (indicator_id, matched_domain, method) DO NOTHING")


def _insert_domain(conn: psycopg.Connection, ind_id: int, value: str) -> DomainParts | None:
    p = domain_parts(value)
    if p is not None:
        conn.execute("INSERT INTO app.domain (indicator_id, registrable, label, suffix, unicode_form, skeleton, label_len, "
                     "psl_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                     (ind_id, p.registrable, p.label, p.suffix, p.unicode_form, p.skeleton, p.label_len, psl_version()))
    return p


def _insert_url(conn: psycopg.Connection, ind_id: int, value: str) -> str | None:
    parts = urlsplit(value)
    host = (parts.hostname or "").lower()
    if not parts.scheme or not host:
        return None
    dom = conn.execute("SELECT i.id, d.indicator_id, i.value_norm FROM app.indicator i LEFT JOIN app.domain d ON d.indicator_id = i.id "
                       "WHERE i.type = 'domain' AND i.value_norm = ANY(%s) ORDER BY i.value_norm = %s DESC LIMIT 1",
                       ([host, host.removeprefix("www.")], host)).fetchone()  # F06 stores domains without "www."
    domain_id = None
    if dom is not None:
        domain_id = dom[0]
        if dom[1] is None and _insert_domain(conn, dom[0], dom[2]) is None:
            domain_id = None
    conn.execute("INSERT INTO app.url (indicator_id, domain_id, scheme, host, path, query_kept) "
                 "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                 (ind_id, domain_id, parts.scheme.lower(), host, (parts.path or "/")[:2048], parts.query[:2048] or None))
    return host


# Only official bodies can register under these, so a name there is never a look-alike (same list as content.OFFICIAL_SUFFIXES).
OFFICIAL_SUFFIXES = frozenset({"gov.in", "nic.in", "bank.in", "fin.in"})


def _brands(conn: psycopg.Connection) -> list[tuple[int, list[str], list[DomainParts], list[str]]]:
    """(id, keywords, the sites new names are compared with, all genuine sites; the main one first)."""
    out = []
    for bid, keywords, sites, compared in conn.execute(
            "SELECT id, keywords, legit_domains, coalesce(compare_domains, legit_domains) FROM cfg.brand WHERE active ORDER BY id"):
        parts = [p for p in (domain_parts(s) for s in compared) if p is not None]
        out.append((bid, list(keywords), parts, list(sites)))
    return out


def _lookalikes(conn: psycopg.Connection, settings: Settings, ind_id: int, p: DomainParts,
                brands: list, brand_sites: list[str]) -> None:
    kw = dict(max_edit=settings.lookalike_max_edit, min_jw=settings.lookalike_min_jw,
              short_label=settings.lookalike_short_label)
    for bid, keywords, sites, genuine in brands:
        top: dict[str, tuple[float, str]] = {}  # one match per method: a brand can have many sites with the same name
        for site in sites:
            for m in compare(p, site, **kw):
                if m.method not in top or m.score > top[m.method][0]:
                    top[m.method] = (m.score, site.registrable)
        for method, (score, reg) in top.items():
            conn.execute(INSERT_MATCH, (ind_id, None, bid, reg, method, score))
        lure = brand_lure(p, keywords)
        if lure is not None and genuine:
            conn.execute(INSERT_MATCH, (ind_id, None, bid, genuine[0], "brand_lure", lure))
    rows = candidates(conn, ind_id, p, brand_sites)
    best: dict[str, tuple[int, str]] = {}  # one known indicator per site: the bare site name if it was reported
    for known_id, value, reg in rows:
        if reg not in best or value == reg:
            best[reg] = (known_id, value)
    for reg, (known_id, value) in sorted(best.items()):
        known = domain_parts(value)
        if known is None:
            continue
        for m in compare(p, known, **kw):
            conn.execute(INSERT_MATCH, (ind_id, known_id, None, reg, m.method, m.score))


def _chunks(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def process_batch(settings: Settings, batch_id: int, worker_id: str) -> str:
    """Returns 'done', 'busy' (another worker holds the lease) or 'nothing' (no open correlation for this batch).
    Every write is an insert that skips what exists, so a stopped run simply starts again."""
    with connect(settings, "thadam-worker") as conn:
        item = _lease(conn, settings, batch_id, worker_id)
        conn.commit()
        if item is None:
            state = conn.execute("SELECT state FROM app.work_item WHERE stage = 'correlate' AND subject_type = 'batch' "
                                 "AND subject_id = %s", (batch_id,)).fetchone()
            return "busy" if state and state[0] == "leased" else ("done" if state and state[0] == "done" else "nothing")
        item_id = item[0]

        def renew() -> None:
            conn.execute("UPDATE app.work_item SET lease_until = now() + make_interval(secs => %s), updated_at = now() "
                         "WHERE id = %s", (settings.lease_seconds, item_id))
            conn.commit()

        try:
            inds = conn.execute(BATCH_INDICATORS, (batch_id,)).fetchall()
            allow_map = dict(conn.execute(
                "SELECT value_norm, source FROM cfg.allow_list_entry WHERE active AND kind = 'domain'").fetchall())
            brands = _brands(conn)
            brand_sites = sorted({s for _, _, _, genuine in brands for s in genuine})
            parts: dict[int, DomainParts] = {}
            # 1. Domain parts first, so every URL can point at its host's domain.
            for chunk in _chunks([r for r in inds if r[1] == "domain"], settings.correlate_chunk):
                for ind_id, _, value in chunk:
                    p = _insert_domain(conn, ind_id, value)
                    if p is not None:
                        parts[ind_id] = p
                renew()
            # 2. URL parts, status facts and look-alikes.
            for chunk in _chunks(inds, settings.correlate_chunk):
                ids = [r[0] for r in chunk]
                conn.execute(PREVIOUSLY_REPORTED, (ids, batch_id))
                for ind_id, type_, value in chunk:
                    hosts: list[str] = []
                    if type_ == "url":
                        host = _insert_url(conn, ind_id, value)
                        if host:
                            hosts = [host] + ([hp.registrable] if (hp := domain_parts(host)) else [])
                    elif type_ == "domain" and ind_id in parts:
                        hosts = [value, parts[ind_id].registrable]
                    listed = next((h for h in hosts if h in allow_map), None)
                    if listed is not None:
                        conn.execute(
                            "INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) "
                            "VALUES (%s, 'whitelisted_benign', 'allow_list', %s) "
                            "ON CONFLICT (indicator_id, status, source) WHERE valid_to IS NULL DO NOTHING",
                            (ind_id, f"On the allow-list: {listed} ({allow_map[listed]})"[:300]))
                    if type_ == "domain" and ind_id in parts and listed is None \
                            and parts[ind_id].registrable not in brand_sites and parts[ind_id].suffix not in OFFICIAL_SUFFIXES:
                        _lookalikes(conn, settings, ind_id, parts[ind_id], brands, brand_sites)
                renew()
            ids = [r[0] for r in inds]
            counts = conn.execute(
                "SELECT (SELECT count(*) FROM app.domain WHERE indicator_id = ANY(%(ids)s)), "
                "(SELECT count(*) FROM app.url WHERE indicator_id = ANY(%(ids)s)), "
                "(SELECT count(*) FROM app.indicator_status_fact WHERE indicator_id = ANY(%(ids)s) AND valid_to IS NULL), "
                "(SELECT count(*) FROM app.lookalike_match WHERE indicator_id = ANY(%(ids)s))", {"ids": ids}).fetchone()
            # F09: every website of the batch gets a first visit (or a recorded reason it is not visited).
            from app import capture, enrich, review, score

            new_captures = capture.queue_batch(conn, settings, batch_id)
            # F10: every domain of the batch gets a first lookup (DNS, RDAP/WHOIS, IP), or a recorded reason.
            new_lookups = enrich.queue_batch(conn, settings, batch_id)
            # F11: every website (URL or domain) of the batch gets a first score
            new_scores = score.queue_batch(conn, settings, batch_id)
            # F12: one record per complaint x website named in it, for human verification
            new_records = review.create_records(conn, batch_id)
            conn.execute("UPDATE app.work_item SET state = 'done', lease_owner = NULL, lease_until = NULL, "
                         "last_error = NULL, updated_at = now() WHERE id = %s", (item_id,))
            record_event(conn, action="correlate.batch", entity_type="batch", entity_id=batch_id, payload={
                "indicators": len(ids), "domains": counts[0], "urls": counts[1], "active_facts": counts[2],
                "lookalikes": counts[3], "psl_version": psl_version(), "confusables_version": confusables_version(),
                "thresholds": {"max_edit": settings.lookalike_max_edit, "min_jw": settings.lookalike_min_jw,
                               "short_label": settings.lookalike_short_label},
                "indicators_sha256": hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest(),
                "captures_queued": new_captures, "lookups_queued": new_lookups,
                "scores_queued": new_scores, "records": new_records})
            conn.commit()
            if new_captures:
                capture.dispatch(settings)
            if new_lookups:
                enrich.dispatch(settings)
            if new_scores:
                score.dispatch(settings)
            return "done"
        except BaseException as exc:
            conn.rollback()
            # Keep the lease: the reaper re-queues the work when it expires. No complaint text in the error.
            conn.execute("UPDATE app.work_item SET last_error = %s, updated_at = now() WHERE id = %s",
                         (f"{exc.__class__.__name__}: {str(exc)[:200]}"[:300], item_id))
            conn.commit()
            raise
