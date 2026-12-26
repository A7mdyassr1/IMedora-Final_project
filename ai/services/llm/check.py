"""
Check the configured LLM connection with ONE short request - local servers only by default.

    python -m ai.services.llm.check                # refuses mock and remote (hosted, possibly paid) providers
    python -m ai.services.llm.check --allow-remote # the owner's explicit choice to call a hosted API once

Prints provider, model, where it runs, latency and the start of the answer. Never prints the API key, the base
URL's credentials or the settings. Exit codes: 0 answered, 1 the call failed, 2 refused (not configured / remote).
"""
import argparse
import io
import os
import sys
import time
from typing import Optional, Sequence
from urllib.parse import urlsplit

PROMPT = "Reply with exactly one word: ready"


def _where(llm) -> str:
    base_url = getattr(llm, "base_url", None)
    if not base_url:
        return "provider default endpoint"
    parts = urlsplit(base_url)
    return f"{parts.scheme}://{parts.hostname}{':' + str(parts.port) if parts.port else ''}"  # no user:password


def check(llm, allow_remote: bool = False, out=print) -> int:
    from ai.services.llm.errors import LLMError
    from ai.services.llm.locality import llm_locality

    locality = llm_locality(llm)
    out(f"provider={getattr(llm, 'provider_name', type(llm).__name__)} model={getattr(llm, 'model', '-')} "
        f"runs={locality} endpoint={_where(llm)}")
    if locality == "mock":
        out("REFUSED: LLM_PROVIDER is mock - nothing to check. Configure a local server (docs/ai/local-llm-configuration.md).")
        return 2
    if locality == "remote" and not allow_remote:
        out("REFUSED: the provider is not local; a call could be billed. Pass --allow-remote to call it once.")
        return 2
    started = time.perf_counter()
    try:
        answer = llm.generate(PROMPT, system="You are a connection check. Answer briefly.")
    except LLMError as exc:
        out(f"FAILED after {(time.perf_counter() - started) * 1000:.0f} ms: {exc}")
        return 1
    out(f"OK in {(time.perf_counter() - started) * 1000:.0f} ms; answer starts: {' '.join(answer.split())[:60]!r}")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Check the configured LLM connection with one short request.")
    parser.add_argument("--allow-remote", action="store_true", help="also call a hosted (possibly paid) provider once")
    args = parser.parse_args(argv)
    from ai.services.llm.errors import LLMNotConfiguredError
    from ai.services.llm.factory import build_llm_service
    try:
        llm = build_llm_service()
    except (LLMNotConfiguredError, ValueError) as exc:
        print(f"REFUSED: the LLM is not configured: {exc}")
        return 2
    return check(llm, allow_remote=args.allow_remote)


if __name__ == "__main__":
    if os.name == "nt" and isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
