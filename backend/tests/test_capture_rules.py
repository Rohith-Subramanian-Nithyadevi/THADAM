"""F09: how a visit's result becomes success or one of the 10 PS (d) failure types (worker side, app/capture.py).

The capture service only collects; the worker decides, from what the browser saw and from the proxy's connection log.
Patterns are PLACEHOLDER configuration (cfg.capture_pattern); these tests use the seeded defaults.
"""

import pytest

from app import capture as C

PATTERNS = C.DEFAULT_PATTERNS


def sig(url="https://shop.test/", **kw):
    base = dict(input_url=url, final_url=url, http_status=200, title="Shop", text="Welcome to the shop",
                nav_error=None, has_password_field=False, hops=[], proxy_log=[])
    base.update(kw)
    return C.Signals(**base)


def entry(host, outcome="ok", reason=None, method="CONNECT"):
    return {"host": host, "outcome": outcome, "reason": reason, "method": method, "port": 443, "ip": None}


def verdict(s):
    return C.classify(s, PATTERNS)


def test_an_ordinary_page_is_success():
    v = verdict(sig(proxy_log=[entry("shop.test")]))
    assert (v.outcome, v.confidence) == ("success", "confirmed")


# ------------------------------------------------------------------ the 10 PS (d) failure types, as the lab serves them

def test_page_unavailable_from_404_410_and_5xx():
    for status in (404, 410, 500, 503):
        assert verdict(sig(http_status=status, title="404 Not Found")).outcome == "page_unavailable"


def test_page_unavailable_when_the_server_refuses_the_connection():
    s = sig(http_status=None, final_url=None, nav_error="net::ERR_TUNNEL_CONNECTION_FAILED",
            proxy_log=[entry("shop.test", "connect_failed", "connection to 10.231.203.80:443 failed")])
    assert verdict(s).outcome == "page_unavailable"


def test_login_required_when_sent_to_a_sign_in_page_on_the_same_site():
    s = sig(url="https://members-only-club.test/", final_url="https://members-only-club.test/login",
            title="Members sign in", has_password_field=True,
            hops=[("https://members-only-club.test/", 302, "/login"), ("https://members-only-club.test/login", 200, None)])
    v = verdict(s)
    assert v.outcome == "login_required" and "/login" in v.detail


def test_login_required_from_401():
    assert verdict(sig(http_status=401)).outcome == "login_required"


def test_a_phishing_page_asking_for_a_password_is_not_a_login_wall():
    s = sig(url="https://kyc-update.test/", title="Sign in to your bank", has_password_field=True,
            text="Please sign in to continue. Enter your password and OTP.")
    assert verdict(s).outcome == "success"


def test_private_profile_and_suspended_account_on_a_listed_platform():
    assert verdict(sig(url="https://social-private.test/", title="social-lab profile",
                       text="@lab_private_user This account is private. Follow this account to see their photos")
                   ).outcome == "private_profile"
    assert verdict(sig(url="https://social-suspended.test/", title="social-lab profile",
                       text="Account suspended This account has been suspended for violating the community rules.")
                   ).outcome == "account_suspended"


def test_platform_patterns_do_not_fire_on_other_sites():
    """A scam page that says "your account has been suspended" is a scam page, not a suspended profile."""
    s = sig(url="https://bank-alert.test/", text="Your account has been suspended. This account is private. Update KYC")
    assert verdict(s).outcome == "success"


def test_access_denied_from_403():
    v = verdict(sig(http_status=403, title="403 Forbidden", text="Access denied"))
    assert v.outcome == "access_denied"


def test_captcha_wins_over_access_denied():
    v = verdict(sig(http_status=403, title="Just a moment...", text="Verify you are human. I am not a robot"))
    assert v.outcome == "captcha_bot_protection"


def test_geo_blocked_is_only_ever_suspected():
    for s in (sig(http_status=451, text="Sorry"), sig(text="This content is not available in your region.")):
        v = verdict(s)
        assert (v.outcome, v.confidence) == ("geo_blocked", "suspected")
        assert "suspected" in v.detail.lower()


def test_timeout():
    s = sig(http_status=None, final_url=None, title=None, text="", nav_error="Timeout 20000ms exceeded.",
            proxy_log=[entry("slow-response.test")])
    assert verdict(s).outcome == "timeout"


def test_timeout_reported_by_the_proxy():
    s = sig(http_status=None, final_url=None, nav_error="net::ERR_TUNNEL_CONNECTION_FAILED",
            proxy_log=[entry("shop.test", "connect_timeout", "no answer from 10.231.203.80:443")])
    assert verdict(s).outcome == "timeout"


def test_domain_expired_from_a_parking_page_is_suspected_until_rdap_confirms():
    v = verdict(sig(text="This domain has expired and is parked by its registrar."))
    assert (v.outcome, v.confidence) == ("domain_expired", "suspected")


def test_dns_resolution_failure_for_the_site_itself():
    s = sig(url="https://no-such-host.test/", http_status=None, final_url=None, text="",
            nav_error="net::ERR_TUNNEL_CONNECTION_FAILED",
            proxy_log=[entry("no-such-host.test", "dns_nxdomain", "DNS: name does not exist (nxdomain)")])
    v = verdict(s)
    assert v.outcome == "dns_resolution_failure" and "does not exist" in v.detail


def test_dns_failure_of_a_third_party_file_does_not_change_the_outcome():
    s = sig(proxy_log=[entry("shop.test"), entry("cdn.gone.test", "dns_nxdomain", "DNS: nxdomain")])
    assert verdict(s).outcome == "success"


# ------------------------------------------------------------------ safety guard

def test_a_redirect_to_a_private_address_is_blocked_by_the_safety_guard():
    s = sig(url="http://refund-helpdesk.test/trap/loopback", final_url="http://127.0.0.1/", http_status=403,
            title=None, text="loopback address 127.0.0.1",
            hops=[("http://refund-helpdesk.test/trap/loopback", 302, "http://127.0.0.1/"), ("http://127.0.0.1/", 403, None)],
            proxy_log=[entry("refund-helpdesk.test", method="GET"),
                       entry("127.0.0.1", "refused", "loopback address 127.0.0.1", method="GET")])
    v = verdict(s)
    assert v.outcome == "blocked_by_safety_guard" and "loopback" in v.detail


def test_a_refused_third_party_file_does_not_block_the_page():
    s = sig(proxy_log=[entry("shop.test"), entry("10.0.0.9", "refused", "private address 10.0.0.9", method="GET")])
    assert verdict(s).outcome == "success"


def test_an_unknown_browser_error_is_error_other_not_success():
    s = sig(http_status=None, final_url=None, text="", nav_error="net::ERR_SOMETHING_NEW")
    v = verdict(s)
    assert v.outcome == "error_other" and "ERR_SOMETHING_NEW" in v.detail


# ------------------------------------------------------------------ the 10 PS names map one-to-one

def test_every_ps_failure_type_has_a_label():
    assert [C.OUTCOME_LABELS[o] for o in C.PS_FAILURES] == [
        "Page unavailable", "Login required", "Private profile", "Account suspended", "Access denied",
        "CAPTCHA/bot protection", "Geo-blocked (suspected)", "Timeout", "Domain expired", "DNS resolution failure"]


@pytest.mark.parametrize("value, target", [
    ("https://shop.test/a?b=1", "https://shop.test/a?b=1"),
    ("shop.test", "https://shop.test/"),
    ("http://shop.test", "http://shop.test/"),
])
def test_what_url_is_visited(value, target):
    assert C.target_url("url" if "://" in value else "domain", value) == target


@pytest.mark.parametrize("mode, online, url, allowed", [
    ("lab", False, "https://shop.test/", True),
    ("lab", False, "https://example.com/", False),
    ("offline", False, "https://shop.test/", False),
    ("online", False, "https://example.com/", False),
    ("online", True, "https://example.com/", True),
    ("online", True, "ftp://example.com/", False),
])
def test_the_network_gate(mode, online, url, allowed):
    from app.config import Settings

    s = Settings(network_mode=mode, capture_online=online, thadam_app_db_password="x" * 20,
                 redis_password="y" * 20)
    assert (C.gate(s, url) is None) == allowed
