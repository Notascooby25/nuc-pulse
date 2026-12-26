from src.sanitizer import sanitize_diagnostic_report, sanitize_text


def test_redacts_healthcheck_urls_and_secrets():
    raw = (
        "Pinging https://hc-ping.com/a1b2c3d4-e5f6-7890-abcd-1234567890ab\n"
        "Connecting to postgresql://postgres:supersecret@db:5432/sleepdb\n"
        "WATCHTOWER_NOTIFICATION_URL=https://hooks.slack.com/services/T00/B00/X00\n"
        "SPOTIFY_CLIENT_SECRET=my_secret_val token=abc123xyz"
    )
    cleaned = sanitize_text(raw)
    assert "a1b2c3d4" not in cleaned
    assert "hc-ping.com/<redacted>" in cleaned
    assert "supersecret" not in cleaned
    assert "my_secret_val" not in cleaned
    assert "abc123xyz" not in cleaned


def test_redacts_quoted_json_and_bearer_secrets():
    raw = (
        'TOKEN="quoted_tok_123" password=\'single_quoted_pw\'\n'
        '{"api_key": "json_key_999", "secret": "json_sec_888"}\n'
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig\n"
    )
    cleaned = sanitize_text(raw)
    for leaked in ("quoted_tok_123", "single_quoted_pw", "json_key_999", "json_sec_888", "eyJhbGciOiJIUzI1NiJ9"):
        assert leaked not in cleaned


def test_redacts_ipv6_but_keeps_loopback_and_timestamps():
    raw = (
        'time="2026-11-02T19:30:45Z" level=info\n'
        "Tailscale IPv6: fd7a:115c:a1e0::1234\n"
        "NUT host [::1]:3493 and remote [2001:db8::1]:3493\n"
    )
    cleaned = sanitize_diagnostic_report(raw)
    assert "19:30:45" in cleaned
    assert "::1" in cleaned
    assert "fd7a:115c:a1e0::1234" not in cleaned
    assert "2001:db8::1" not in cleaned
    assert "<redacted-ip>" in cleaned
