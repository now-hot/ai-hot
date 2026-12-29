from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx

from app.config import settings

BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


class UnsafeUrlError(Exception):
    """Raised when a URL violates SSRF or protocol safety policy."""


def _is_blocked_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if (
        not addr.is_global
        or addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return True
    # Explicitly block IPv4-mapped IPv6 addresses pointing to private/internal targets
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return _is_blocked_ip(str(addr.ipv4_mapped))
    return False


def validate_public_http_url(
    raw_url: str,
    *,
    allow_private: bool | None = None,
    resolve_dns: bool = True,
) -> str:
    """Validate URL scheme, host, and resolved IP addresses against SSRF."""
    url = (raw_url or "").strip()
    if not url or len(url) > 2048:
        raise UnsafeUrlError("URL 为空或超过 2048 字符限制")

    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise UnsafeUrlError(f"不支持的协议: {scheme or 'empty'}（仅允许 http/https）")
    if parts.username or parts.password:
        raise UnsafeUrlError("URL 不允许携带用户名或密码")

    host = (parts.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise UnsafeUrlError("URL 缺少主机名")

    allow_priv = settings.allow_private_source_urls if allow_private is None else allow_private

    if not allow_priv:
        if host in BLOCKED_HOSTNAMES or host.endswith(".localhost") or host.endswith(".local") or host.endswith(".internal"):
            raise UnsafeUrlError(f"禁止访问本地或内网域名: {host}")

        # Direct IP literal check
        parsed_ip = None
        try:
            parsed_ip = ipaddress.ip_address(host)
        except ValueError:
            parsed_ip = None

        if parsed_ip is not None:
            if _is_blocked_ip(host):
                raise UnsafeUrlError(f"禁止访问内网、回环或保留 IP 地址: {host}")
            return url

        if resolve_dns:
            try:
                infos = socket.getaddrinfo(host, parts.port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
            except socket.gaierror as exc:
                raise UnsafeUrlError(f"域名解析失败: {host} ({exc})") from exc
            resolved_ips = {info[4][0] for info in infos if info and info[4]}
            if not resolved_ips:
                raise UnsafeUrlError(f"域名未解析到有效地址: {host}")
            for ip in resolved_ips:
                if _is_blocked_ip(ip):
                    raise UnsafeUrlError(f"域名 {host} 解析到受限内网/保留地址 ({ip})，已拦截")

    return url


RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def _retry_delay_seconds(resp: httpx.Response | None, attempt: int) -> float:
    if resp is not None:
        retry_after = (resp.headers.get("retry-after") or "").strip()
        if retry_after.isdigit():
            return min(float(retry_after), 20.0)
    return min(1.5 * (2**attempt), 10.0)


async def safe_http_get(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict | None = None,
    max_bytes: int | None = None,
    max_redirects: int = 5,
    allow_private: bool | None = None,
    max_retries: int | None = None,
) -> httpx.Response:
    """SSRF-safe GET that retries transient failures (network errors, 429, 5xx) with backoff.

    SSRF / size violations (UnsafeUrlError) are never retried.
    """
    retries = settings.crawler_max_retries if max_retries is None else max(0, max_retries)
    attempt = 0
    while True:
        try:
            resp = await _safe_http_get_once(
                client,
                url,
                params=params,
                max_bytes=max_bytes,
                max_redirects=max_redirects,
                allow_private=allow_private,
            )
        except httpx.TransportError:
            if attempt >= retries:
                raise
            await asyncio.sleep(_retry_delay_seconds(None, attempt))
            attempt += 1
            continue
        if resp.status_code in RETRYABLE_STATUS and attempt < retries:
            await asyncio.sleep(_retry_delay_seconds(resp, attempt))
            attempt += 1
            continue
        return resp


async def _safe_http_get_once(
    client: httpx.AsyncClient,
    url: str,
    *,
    params: dict | None = None,
    max_bytes: int | None = None,
    max_redirects: int = 5,
    allow_private: bool | None = None,
) -> httpx.Response:
    """Perform an SSRF-safe HTTP GET with per-hop redirect validation and response size cap."""
    limit = max_bytes if max_bytes is not None else settings.max_fetch_bytes
    current_url = url
    current_params = params

    for _hop in range(max_redirects + 1):
        await asyncio.to_thread(validate_public_http_url, current_url, allow_private=allow_private, resolve_dns=True)

        async with client.stream("GET", current_url, params=current_params, follow_redirects=False) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    raise UnsafeUrlError("重定向响应缺少 Location 头")
                current_url = urljoin(str(resp.url), location)
                current_params = None
                continue

            declared_len = resp.headers.get("content-length")
            if declared_len and declared_len.isdigit() and int(declared_len) > limit:
                raise UnsafeUrlError(f"响应体大小 ({declared_len} bytes) 超过上限 {limit} bytes")

            chunks: list[bytes] = []
            total = 0
            async for chunk in resp.aiter_bytes():
                total += len(chunk)
                if total > limit:
                    raise UnsafeUrlError(f"流式响应体超过安全上限 ({limit} bytes)")
                chunks.append(chunk)

            content = b"".join(chunks)
            # aiter_bytes() already decodes gzip/deflate/br; strip encoding headers to prevent double-decompression
            clean_headers = [
                (k, v)
                for k, v in resp.headers.multi_items()
                if k.lower() not in ("content-encoding", "transfer-encoding", "content-length")
            ]
            return httpx.Response(
                status_code=resp.status_code,
                headers=clean_headers,
                content=content,
                request=resp.request,
            )

    raise UnsafeUrlError(f"重定向次数超过上限 ({max_redirects})")
