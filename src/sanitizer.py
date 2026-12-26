import re

# Redact healthchecks.io URLs (e.g. https://hc-ping.com/<uuid>)
RE_HCPING = re.compile(r"https?://hc-ping\.com/[A-Za-z0-9\-]+", re.IGNORECASE)

# Redact credentials inside connection strings (e.g. postgresql://user:pass@host)
RE_URI_CRED = re.compile(r"(://[^:/@\s]+):([^@\s]+)@", re.IGNORECASE)

# Redact Authorization headers and Bearer tokens
RE_AUTH_HEADER = re.compile(
    r"(\bAuthorization\b\s*[:=]\s*(?:Bearer|Basic|Token)\s+)([^\s,;\"']+)",
    re.IGNORECASE,
)
RE_BEARER_TOKEN = re.compile(
    r"(\bBearer\s+)([A-Za-z0-9\-._~+/]+=*)",
    re.IGNORECASE,
)

# Redact quoted key-value secrets (e.g. TOKEN="xyz", "api_key": "xyz", password='xyz')
RE_KV_SECRETS_QUOTED = re.compile(
    r"([\"']?\b[A-Za-z0-9_]*(?:PASSWORD|PASSWD|PASS|SECRET|TOKEN|APIKEY|API_KEY|KEY)\b[\"']?\s*[:=]\s*)([\"'])((?:\\.|(?!\2).)*)\2",
    re.IGNORECASE,
)

# Redact unquoted key-value secrets (e.g. PASSWORD=xyz, SECRET=xyz, token=xyz)
RE_KV_SECRETS = re.compile(
    r"([\"']?\b[A-Za-z0-9_]*(?:PASSWORD|PASSWD|PASS|SECRET|TOKEN|APIKEY|API_KEY|KEY)\b[\"']?\s*[:=]\s*)([^\s,;&\"'\}\]]+)",
    re.IGNORECASE,
)

# Redact private / Tailscale / public IPv4 addresses except 127.0.0.1 and 0.0.0.0
RE_IPV4 = re.compile(r"\b(?!(?:127\.0\.0\.1|0\.0\.0\.0)\b)(?:\d{1,3}\.){3}\d{1,3}\b")

# Redact non-loopback IPv6 addresses (full 8-group or :: compressed), preserving ::1 and HH:MM:SS timestamps
RE_IPV6 = re.compile(
    r"(?<![A-Za-z0-9:])(?!::1(?![A-Za-z0-9:]))"
    r"(?:(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}"
    r"|(?:[0-9a-fA-F]{1,4}:){1,6}:(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4})*)?"
    r"|::[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4})*)"
    r"(?![A-Za-z0-9:])"
)


def sanitize_text(text: str) -> str:
    """Scrub sensitive credentials, tokens, and healthcheck URLs from logs or output."""
    if not text:
        return ""
    # 1. Healthchecks ping URLs
    cleaned = RE_HCPING.sub("https://hc-ping.com/<redacted>", text)
    # 2. Connection URIs with credentials
    cleaned = RE_URI_CRED.sub(r"\1:<redacted>@", cleaned)
    # 3. Authorization headers / Bearer tokens
    cleaned = RE_AUTH_HEADER.sub(r"\1<redacted>", cleaned)
    cleaned = RE_BEARER_TOKEN.sub(r"\1<redacted>", cleaned)
    # 4. Quoted & JSON key-value secrets, then unquoted key-value secrets
    cleaned = RE_KV_SECRETS_QUOTED.sub(r"\1\2<redacted>\2", cleaned)
    cleaned = RE_KV_SECRETS.sub(r"\1<redacted>", cleaned)
    return cleaned


def sanitize_diagnostic_report(text: str) -> str:
    """Scrub secrets, tokens, healthcheck URLs, and non-loopback IPv4/IPv6 addresses for safe sharing."""
    cleaned = sanitize_text(text)
    cleaned = RE_IPV4.sub("<redacted-ip>", cleaned)
    return RE_IPV6.sub("<redacted-ip>", cleaned)
