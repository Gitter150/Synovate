import ipaddress
import json
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpx

from .gateway import ProviderError, retry_seconds
from .router_stream import RouterStream

TIMEOUT = 22
GENERATION_TIMEOUT = 300
MAX_RESPONSE = 3 * 1024 * 1024
PUBLIC_HOSTS = {
    "generativelanguage.googleapis.com",
    "openrouter.ai",
    "api.openalex.org",
    "content.openalex.org",
    "api.semanticscholar.org",
    "export.arxiv.org",
    "arxiv.org",
    "api.github.com",
    "api.crossref.org",
    "api.unpaywall.org",
    "aclanthology.org",
}


class Transport:
    def __init__(self, client=None):
        self.check_network = client is None
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(8, connect=5),
            follow_redirects=False,
            trust_env=False,
            headers={"Accept-Encoding": "identity"},
        )

    def call(
        self, method, url, *, mode="json", limit=MAX_RESPONSE, generation=False, generation_timeout=None,
        public_pdf=False, redirects=3, **kwargs
    ):
        address = urlsplit(url)
        if (
            address.scheme != "https"
            or (address.hostname not in PUBLIC_HOSTS and not public_pdf)
            or address.username
            or address.password
            or address.port not in (None, 443)
        ):
            raise ProviderError("unapproved_destination")
        try:
            numeric = ipaddress.ip_address(address.hostname)
        except ValueError:
            numeric = None
        if numeric is not None and not numeric.is_global:
            raise ProviderError("unapproved_destination")
        timeout = (generation_timeout or GENERATION_TIMEOUT) if generation else TIMEOUT
        deadline = time.monotonic() + timeout
        if generation:
            kwargs["timeout"] = httpx.Timeout(timeout, connect=5)
        stream = None
        received_headers = False
        try:
            if self.check_network:
                addresses = socket.getaddrinfo(address.hostname, 443, type=socket.SOCK_STREAM)
                if not addresses or any(
                    not ipaddress.ip_address(item[4][0]).is_global for item in addresses
                ):
                    raise ProviderError("unapproved_destination")
            with self.client.stream(method, url, **kwargs) as response:
                received_headers = True
                if response.is_redirect:
                    if public_pdf and redirects > 0:
                        forwarded = {key: value for key, value in kwargs.items() if key != "headers"}
                        return self.call(method, urljoin(url, response.headers.get("Location", "")), mode=mode,
                                         limit=limit, public_pdf=True, redirects=redirects - 1, **forwarded)
                    raise ProviderError("unexpected_redirect")
                status = response.status_code
                if (
                    mode == "router_stream"
                    and status < 400
                    and response.headers.get("Content-Type", "").startswith("text/event-stream")
                ):
                    stream = RouterStream()
                data = bytearray()
                received = 0
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        if stream is not None:
                            raise stream.interrupted(
                                "The reasoning model did not finish within Synovate’s generation timeout."
                            )
                        raise ProviderError(
                            "transport_timeout", retry=True, detail="The response body timed out."
                        )
                    received += len(chunk)
                    if received > limit:
                        raise ProviderError("response_size")
                    if stream is not None:
                        stream.feed(chunk)
                        if stream.done or stream.error:
                            return stream.result()
                    else:
                        data.extend(chunk)
                if stream is not None:
                    return stream.result()
                if status >= 400:
                    self.raise_http(status, data, response.headers)
                raw = bytes(data)
                if mode in ("json", "router_stream"):
                    try:
                        payload = json.loads(raw)
                        if mode == "router_stream" and not isinstance(payload, dict):
                            raise ValueError("Invalid generation envelope")
                        return payload
                    except (ValueError, UnicodeError):
                        if mode == "router_stream":
                            raise ProviderError(
                                "transport_timeout",
                                detail="OpenRouter returned an unreadable generation response.",
                            ) from None
                        raise ProviderError("invalid_response", retry=True) from None
                return raw
        except (httpx.TimeoutException, httpx.ReadError, httpx.RemoteProtocolError):
            detail = (
                "The model connection ended before the response finished."
                if received_headers
                else "The model endpoint did not return response headers."
            )
            if stream is not None:
                raise stream.interrupted(detail) from None
            raise ProviderError("transport_timeout", retry=True, detail=detail) from None
        except (httpx.RequestError, socket.gaierror):
            raise ProviderError("transport_failure", retry=True) from None

    @staticmethod
    def raise_http(status, data, headers):
        delay = retry_seconds(headers.get("Retry-After"))
        if status == 429:
            raise ProviderError("quota", delay=delay)
        if status >= 500:
            raise ProviderError("temporary_service", retry=True, switch=True, delay=delay,
                                detail=f"HTTP {status}")
        if status == 401 or (status == 400 and b"API_KEY_INVALID" in data):
            raise ProviderError("invalid_credential", retry=True, switch=True, delay=delay, cost=0)
        if status == 400:
            text = bytes(data).lower()
            if any(term in text for term in (b"schema", b"too many states", b"constraint")):
                raise ProviderError("invalid_response_schema")
            if b"token limit" in text or b"context length" in text:
                raise ProviderError("input_token_limit")
        raise ProviderError(f"http_{status}", delay=delay)
