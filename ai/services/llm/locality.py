"""Where a configured LLM runs: 'mock', 'local' (this machine or a private network) or 'remote' (a hosted API).

Used to keep text away from hosted providers where a decision requires it (the Arabic Proofreading Agent while
ARCH-1c is open) and to keep the connection check from making paid calls. It reads only the provider name and the
base URL - never a key.
"""
import ipaddress
from typing import Any, Optional
from urllib.parse import urlsplit


def is_local_host(host: Optional[str]) -> bool:
    if not host:
        return False
    if host == "localhost" or ("." not in host and ":" not in host):
        return True  # localhost, or a single-label name such as a compose service ("ollama")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def llm_locality(llm: Any) -> str:
    provider = getattr(llm, "provider_name", None)
    if provider == "mock":
        return "mock"
    if provider == "openai":
        base_url = getattr(llm, "base_url", None)
        if base_url and is_local_host(urlsplit(base_url).hostname):
            return "local"
    return "remote"
