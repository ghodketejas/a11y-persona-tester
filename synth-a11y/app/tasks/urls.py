"""Strict URL canonicalization for the Scope Guard (pure, no I/O, no DNS).

The task runner never resolves hostnames. URLs are only compared as exact
(scheme, host, effective port, path) tuples against a reviewed synthetic
origin. Anything ambiguous is rejected with a stable ``SCOPE_*`` reason code
instead of being "fixed up".
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048
_DEFAULT_PORTS = {"http": 80, "https": 443}
_HOST_LABEL = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_LEGACY_NUMERIC_HOST = re.compile(r"^(0x[0-9a-f]+|[0-9]+)(\.(0x[0-9a-f]+|[0-9]+)){0,3}$")
_PATH_ENCODING = re.compile(r"%", re.IGNORECASE)
_PATH_SAFE = re.compile(r"^(/[A-Za-z0-9._~-]+)*/?$")

URL_MALFORMED = "SCOPE_URL_MALFORMED"
URL_SCHEME_DENIED = "SCOPE_URL_SCHEME_DENIED"
URL_USERINFO_DENIED = "SCOPE_URL_USERINFO_DENIED"
URL_PORT_INVALID = "SCOPE_URL_PORT_INVALID"
URL_HOST_AMBIGUOUS = "SCOPE_URL_HOST_AMBIGUOUS"
URL_ENCODING_AMBIGUOUS = "SCOPE_URL_ENCODING_AMBIGUOUS"


class UrlRejected(ValueError):
    """Raised with a stable reason code when a URL cannot be canonicalized."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CanonicalUrl:
    scheme: str
    host: str
    port: int
    path: str
    has_query: bool
    is_ip_literal: bool

    @property
    def origin(self) -> tuple[str, str, int]:
        return (self.scheme, self.host, self.port)


def canonicalize_url(raw: object) -> CanonicalUrl:
    """Parse ``raw`` into a canonical form or raise ``UrlRejected``."""
    text = _require_clean_text(raw)
    parts = _split_or_reject(text)
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS:
        raise UrlRejected(URL_SCHEME_DENIED, "Only http and https URLs are recognized")
    if "@" in parts.netloc:
        raise UrlRejected(URL_USERINFO_DENIED, "URLs with user information are denied")
    host, is_ip = _canonical_host(parts.hostname)
    port = _effective_port(parts, scheme)
    path = _canonical_path(parts.path)
    return CanonicalUrl(
        scheme=scheme,
        host=host,
        port=port,
        path=path,
        has_query="?" in text.split("#", 1)[0],
        is_ip_literal=is_ip,
    )


def _require_clean_text(raw: object) -> str:
    if not isinstance(raw, str):
        raise UrlRejected(URL_MALFORMED, "URL must be a string")
    if not raw or len(raw) > MAX_URL_LENGTH:
        raise UrlRejected(URL_MALFORMED, "URL is empty or too long")
    if raw != raw.strip():
        raise UrlRejected(URL_MALFORMED, "URL has surrounding whitespace")
    if not raw.isascii() or any(ord(ch) < 0x21 or ord(ch) == 0x7F for ch in raw):
        raise UrlRejected(URL_MALFORMED, "URL contains non-ASCII, space or control characters")
    if "\\" in raw:
        raise UrlRejected(URL_MALFORMED, "Backslashes are not allowed in URLs")
    return raw


def _split_or_reject(text: str):
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise UrlRejected(URL_MALFORMED, "URL could not be parsed") from exc
    if not parts.netloc or not parts.hostname:
        raise UrlRejected(URL_MALFORMED, "URL has no host")
    return parts


def _canonical_host(hostname: str | None) -> tuple[str, bool]:
    if not hostname:
        raise UrlRejected(URL_MALFORMED, "URL has no host")
    host = hostname.lower()
    if host.endswith("."):
        host = host[:-1]
    if "%" in host:
        raise UrlRejected(URL_ENCODING_AMBIGUOUS, "Encoded or zoned hosts are denied")
    literal = _parse_ip_literal(host)
    if literal is not None:
        return str(literal), True
    if _LEGACY_NUMERIC_HOST.match(host):
        raise UrlRejected(URL_HOST_AMBIGUOUS, "Legacy numeric host forms are denied")
    _require_dns_name(host)
    return host, False


def _parse_ip_literal(host: str):
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        return None


def _require_dns_name(host: str) -> None:
    if not host or len(host) > 253:
        raise UrlRejected(URL_MALFORMED, "Host name length is invalid")
    for label in host.split("."):
        if not _HOST_LABEL.match(label):
            raise UrlRejected(URL_HOST_AMBIGUOUS, "Host contains an invalid label")


def _effective_port(parts, scheme: str) -> int:
    try:
        port = parts.port
    except ValueError as exc:
        raise UrlRejected(URL_PORT_INVALID, "URL port is malformed") from exc
    if port is None:
        return _DEFAULT_PORTS[scheme]
    if port < 1:
        raise UrlRejected(URL_PORT_INVALID, "URL port must be between 1 and 65535")
    return port


def _canonical_path(path: str) -> str:
    if _PATH_ENCODING.search(path):
        raise UrlRejected(URL_ENCODING_AMBIGUOUS, "Percent-encoded paths are denied")
    if ";" in path or not _PATH_SAFE.match(path or "/"):
        raise UrlRejected(URL_ENCODING_AMBIGUOUS, "Path contains unsupported characters")
    normalized = path or "/"
    segments = normalized.split("/")
    if any(segment in {".", ".."} for segment in segments) or "//" in normalized:
        raise UrlRejected(URL_ENCODING_AMBIGUOUS, "Dot or empty path segments are denied")
    return normalized
