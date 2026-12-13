"""The request limits: 100 a minute, 5,000 a UTC day, /health never counted."""

from datetime import UTC, datetime
from ipaddress import ip_network

import pytest
from starlette.testclient import TestClient

from hadathna_mcp import limits
from hadathna_mcp.server import create_server, http_app, run_options

SETTINGS = (
    "HADATHNA_CORPUS",
    "MCP_SESSION_PER_MINUTE",
    "MCP_SESSION_PER_DAY",
    "MCP_LIMITS_ENABLED",
    "MCP_LIMITS_EXEMPT_CIDRS",
)

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
HEADERS = {"Accept": "application/json, text/event-stream"}
FROZEN = datetime(2026, 12, 5, 12, 0, 10, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_settings(monkeypatch):
    """Every test starts from the defaults, whatever the developer's shell holds."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)


def app(monkeypatch, *, at=FROZEN, **env):
    """The app `--http` serves, with these limit settings and a frozen clock."""
    for name, value in env.items():
        monkeypatch.setenv(name, str(value))
    _, options = run_options(["--http"])
    return http_app(
        create_server(mode="bukhari"), options, clock=lambda: at.timestamp()
    )


class Clock:
    """A clock the test moves by hand."""

    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self) -> float:
        return self.moment.timestamp()


def scope_for(headers=(), client=("203.0.113.9", 50000)):
    return {
        "type": "http",
        "method": "POST",
        "path": "/mcp",
        "headers": [(name.lower().encode(), value.encode()) for name, value in headers],
        "client": client,
    }


# --- the settings -----------------------------------------------------------


def test_the_limits_default_to_a_hundred_a_minute_and_five_thousand_a_day():
    config = limits.settings()

    assert (config.per_minute, config.per_day, config.enabled) == (100, 5_000, True)


def test_the_limits_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("MCP_SESSION_PER_MINUTE", "40")
    monkeypatch.setenv("MCP_SESSION_PER_DAY", "900")
    monkeypatch.setenv("MCP_LIMITS_ENABLED", "false")

    config = limits.settings()

    assert (config.per_minute, config.per_day, config.enabled) == (40, 900, False)


@pytest.mark.parametrize("raw", ["lots", "0", "-4"])
def test_an_unusable_limit_is_refused(monkeypatch, raw):
    monkeypatch.setenv("MCP_SESSION_PER_MINUTE", raw)

    with pytest.raises(ValueError, match="MCP_SESSION_PER_MINUTE"):
        limits.settings()


def test_the_flag_must_say_true_or_false(monkeypatch):
    monkeypatch.setenv("MCP_LIMITS_ENABLED", "maybe")

    with pytest.raises(ValueError, match="MCP_LIMITS_ENABLED"):
        limits.settings()


def test_the_exempt_list_is_empty_by_default():
    assert limits.settings().exempt_cidrs == ()


def test_the_exempt_list_reads_ipv4_ipv6_and_bare_addresses(monkeypatch):
    monkeypatch.setenv(
        "MCP_LIMITS_EXEMPT_CIDRS", "198.51.100.0/24, 2001:db8::/32, 203.0.113.7"
    )

    assert [str(network) for network in limits.settings().exempt_cidrs] == [
        "198.51.100.0/24",
        "2001:db8::/32",
        "203.0.113.7/32",
    ]


@pytest.mark.parametrize(
    "raw",
    ["not-a-cidr", "300.1.1.1/24", "198.51.100.0/24,,2001:db8::/32"],
)
def test_an_unusable_exempt_entry_is_refused(monkeypatch, raw):
    monkeypatch.setenv("MCP_LIMITS_EXEMPT_CIDRS", raw)

    with pytest.raises(ValueError, match="MCP_LIMITS_EXEMPT_CIDRS"):
        limits.settings()


# --- the key a request counts against ---------------------------------------


def test_a_server_issued_session_is_the_key():
    scope = scope_for([("Mcp-Session-Id", "3f7c2a")])

    assert limits.session_key(scope, use_session_header=True) == "session:3f7c2a"


def test_without_a_session_the_client_address_is_the_key():
    scope = scope_for([("X-Real-Ip", "198.51.100.7")])

    assert limits.session_key(scope, use_session_header=True) == "ip:198.51.100.7"


def test_a_stateless_server_ignores_a_header_it_never_issued():
    scope = scope_for([("Mcp-Session-Id", "invented"), ("X-Real-Ip", "198.51.100.7")])

    assert limits.session_key(scope, use_session_header=False) == "ip:198.51.100.7"


def test_the_real_ip_header_wins_over_the_forwarded_chain():
    scope = scope_for(
        [("X-Real-Ip", "198.51.100.8"), ("X-Forwarded-For", "1.1.1.1, 2.2.2.2")]
    )

    assert limits.client_ip(scope) == "198.51.100.8"


def test_only_the_last_forwarded_entry_is_trusted():
    """The first entries are whatever the client sent; Traefik appends the truth."""
    first = limits.client_ip(scope_for([("X-Forwarded-For", "1.1.1.1, 198.51.100.9")]))
    second = limits.client_ip(scope_for([("X-Forwarded-For", "2.2.2.2, 198.51.100.9")]))

    assert first == second == "198.51.100.9"


def test_with_no_proxy_header_the_socket_peer_is_the_key():
    assert limits.client_ip(scope_for()) == "203.0.113.9"


# --- the exempt list --------------------------------------------------------


def test_an_exempt_ipv4_address_is_skipped():
    counter = limits.Counter(exempt_cidrs=(ip_network("198.51.100.0/24"),))

    assert counter.is_exempt("198.51.100.7")
    assert not counter.is_exempt("203.0.113.9")


def test_an_exempt_ipv6_address_is_skipped():
    counter = limits.Counter(exempt_cidrs=(ip_network("2001:db8::/32"),))

    assert counter.is_exempt("2001:db8::1")
    assert not counter.is_exempt("2001:db9::1")


def test_an_ipv4_address_does_not_match_an_ipv6_network():
    counter = limits.Counter(exempt_cidrs=(ip_network("::/0"),))

    assert not counter.is_exempt("203.0.113.9")


def test_an_unreadable_address_is_not_exempt():
    counter = limits.Counter(exempt_cidrs=(ip_network("198.51.100.0/24"),))

    assert not counter.is_exempt("not-an-ip")


# --- the windows ------------------------------------------------------------


def test_the_minute_limit_refuses_until_the_next_minute():
    clock = Clock(datetime(2026, 12, 5, 12, 0, 10, tzinfo=UTC))
    counter = limits.Counter(per_minute=1, per_day=100, clock=clock)

    assert counter.hit("ip:203.0.113.9") is None
    refused = counter.hit("ip:203.0.113.9")

    assert refused is not None
    assert refused.retry_after == 50
    assert "1 طلب في الدقيقة" in refused.message
    assert "1 request a minute" in refused.message
    assert "12:01 UTC" in refused.message

    clock.moment = clock.moment.replace(minute=1)
    assert counter.hit("ip:203.0.113.9") is None


def test_the_day_limit_resets_at_utc_midnight():
    clock = Clock(datetime(2026, 12, 5, 23, 59, 0, tzinfo=UTC))
    counter = limits.Counter(per_minute=100, per_day=2, clock=clock)

    assert counter.hit("ip:203.0.113.9") is None
    assert counter.hit("ip:203.0.113.9") is None
    refused = counter.hit("ip:203.0.113.9")

    assert refused is not None
    assert refused.retry_after == 60
    assert "2 طلب في اليوم" in refused.message
    assert "2 requests a day" in refused.message
    assert "00:00 UTC" in refused.message

    clock.moment = clock.moment.replace(
        hour=0, minute=0, second=0, day=6
    )  # the next UTC day
    assert counter.hit("ip:203.0.113.9") is None


def test_the_minute_and_the_day_counts_are_independent():
    clock = Clock(datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC))
    counter = limits.Counter(per_minute=1, per_day=2, clock=clock)

    assert counter.hit("one") is None
    assert counter.hit("one") is not None, "the minute is spent"

    clock.moment = clock.moment.replace(minute=1)
    assert counter.hit("one") is None, "a fresh minute, the day still counts"

    clock.moment = clock.moment.replace(minute=2)
    refused = counter.hit("one")
    assert refused is not None, "the day is spent, however fresh the minute"
    assert "2 طلب في اليوم" in refused.message


def test_the_store_drops_the_least_recently_seen_key_when_full():
    counter = limits.Counter(per_minute=10, per_day=10, max_keys=2, clock=lambda: 0.0)

    for key in ("a", "b", "c"):
        counter.hit(key)

    assert len(counter) == 2
    assert list(counter.counts) == ["b", "c"], "the stalest key goes first"


# --- the app ----------------------------------------------------------------


def test_a_request_under_the_limit_passes(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=2), base_url="http://127.0.0.1:8765"
    ) as client:
        answered = client.post("/mcp", json=INITIALIZE, headers=HEADERS)

    assert answered.status_code == 200


def test_the_request_after_the_minute_limit_is_refused(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=2), base_url="http://127.0.0.1:8765"
    ) as client:
        answers = [
            client.post("/mcp", json=INITIALIZE, headers=HEADERS) for _ in range(3)
        ]

    assert [answer.status_code for answer in answers] == [200, 200, 429]


def test_a_refusal_is_a_json_rpc_error_that_says_when(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=1), base_url="http://127.0.0.1:8765"
    ) as client:
        client.post("/mcp", json=INITIALIZE, headers=HEADERS)
        refused = client.post("/mcp", json=INITIALIZE, headers=HEADERS)

    body = refused.json()
    message = body["error"]["message"]
    assert refused.headers["content-type"].startswith("application/json")
    assert body["jsonrpc"] == "2.0"
    assert body["id"] == 1, "the request's own id comes back"
    assert body["error"]["code"] == -32000
    assert "1 طلب في الدقيقة" in message
    assert "1 request a minute" in message
    assert "UTC" in message
    assert int(refused.headers["retry-after"]) == 50, "12:00:10 leaves 50 seconds"


def test_the_day_limit_is_refused_too(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=100, MCP_SESSION_PER_DAY=2),
        base_url="http://127.0.0.1:8765",
    ) as client:
        answers = [
            client.post("/mcp", json=INITIALIZE, headers=HEADERS) for _ in range(3)
        ]

    assert [answer.status_code for answer in answers] == [200, 200, 429]
    assert "2 طلب في اليوم" in answers[-1].json()["error"]["message"]


def test_an_exempt_client_skips_both_counters(monkeypatch):
    """Exempt means every request passes, not only the minute's first one."""
    with TestClient(
        app(
            monkeypatch,
            MCP_SESSION_PER_MINUTE=1,
            MCP_SESSION_PER_DAY=1,
            MCP_LIMITS_EXEMPT_CIDRS="198.51.100.0/24",
        ),
        base_url="http://127.0.0.1:8765",
    ) as client:
        answers = [
            client.post(
                "/mcp", json=INITIALIZE, headers={**HEADERS, "X-Real-Ip": "198.51.100.7"}
            )
            for _ in range(3)
        ]

    assert [answer.status_code for answer in answers] == [200, 200, 200]


def test_an_exempt_ipv6_client_skips_both_counters(monkeypatch):
    with TestClient(
        app(
            monkeypatch,
            MCP_SESSION_PER_MINUTE=1,
            MCP_SESSION_PER_DAY=1,
            MCP_LIMITS_EXEMPT_CIDRS="2001:db8::/32",
        ),
        base_url="http://127.0.0.1:8765",
    ) as client:
        answers = [
            client.post(
                "/mcp", json=INITIALIZE, headers={**HEADERS, "X-Real-Ip": "2001:db8::1"}
            )
            for _ in range(3)
        ]

    assert [answer.status_code for answer in answers] == [200, 200, 200]


def test_a_client_outside_the_exempt_list_is_still_limited(monkeypatch):
    with TestClient(
        app(
            monkeypatch,
            MCP_SESSION_PER_MINUTE=1,
            MCP_LIMITS_EXEMPT_CIDRS="198.51.100.0/24",
        ),
        base_url="http://127.0.0.1:8765",
    ) as client:
        answers = [
            client.post(
                "/mcp", json=INITIALIZE, headers={**HEADERS, "X-Real-Ip": "203.0.113.9"}
            )
            for _ in range(2)
        ]

    assert [answer.status_code for answer in answers] == [200, 429]


def test_a_body_that_is_not_json_still_gets_a_refusal(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=1), base_url="http://127.0.0.1:8765"
    ) as client:
        client.post("/mcp", json=INITIALIZE, headers=HEADERS)
        refused = client.post(
            "/mcp",
            content=b"not json",
            headers={**HEADERS, "Content-Type": "application/json"},
        )

    assert refused.status_code == 429
    assert refused.json()["id"] is None, "no id to echo"


def test_health_is_never_limited(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=1), base_url="http://127.0.0.1:8765"
    ) as client:
        client.post("/mcp", json=INITIALIZE, headers=HEADERS)
        assert client.post("/mcp", json=INITIALIZE, headers=HEADERS).status_code == 429

        for _ in range(3):
            assert client.get("/health").status_code == 200


def test_get_is_not_counted(monkeypatch):
    """Only POST /mcp counts; a GET already answers 405 and costs no allowance."""
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=1), base_url="http://127.0.0.1:8765"
    ) as client:
        for _ in range(3):
            assert client.get("/mcp", headers=HEADERS).status_code == 405

        assert client.post("/mcp", json=INITIALIZE, headers=HEADERS).status_code == 200


def test_the_flag_turns_the_limits_off(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=1, MCP_LIMITS_ENABLED="false"),
        base_url="http://127.0.0.1:8765",
    ) as client:
        answers = [
            client.post("/mcp", json=INITIALIZE, headers=HEADERS) for _ in range(3)
        ]

    assert [answer.status_code for answer in answers] == [200, 200, 200]


def test_a_spoofed_first_forwarded_entry_does_not_open_a_new_bucket(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=1), base_url="http://127.0.0.1:8765"
    ) as client:
        first = client.post(
            "/mcp",
            json=INITIALIZE,
            headers={**HEADERS, "X-Forwarded-For": "1.1.1.1, 198.51.100.9"},
        )
        second = client.post(
            "/mcp",
            json=INITIALIZE,
            headers={**HEADERS, "X-Forwarded-For": "2.2.2.2, 198.51.100.9"},
        )

    assert (first.status_code, second.status_code) == (200, 429)


def test_a_stateless_server_cannot_be_reset_with_an_invented_session(monkeypatch):
    with TestClient(
        app(monkeypatch, MCP_SESSION_PER_MINUTE=1), base_url="http://127.0.0.1:8765"
    ) as client:
        first = client.post(
            "/mcp", json=INITIALIZE, headers={**HEADERS, "Mcp-Session-Id": "one"}
        )
        second = client.post(
            "/mcp", json=INITIALIZE, headers={**HEADERS, "Mcp-Session-Id": "two"}
        )

    assert (first.status_code, second.status_code) == (200, 429)
