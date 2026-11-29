"""
IMedora deployment smoke test (B11). Standard library only: runs with any Python 3.11+.

Checks a running deployment end to end, through the reverse proxy, the way clients use it: health,
sign-in, reads across the modules, a ticket with a photo (upload, private download, delete) and the
proxy's own limits and JSON errors. Run it on a NEW or TEST deployment after `docker compose up`:

    python deploy/smoke_test.py --base-url http://localhost:8000 --email admin@example.org \\
        --device-code DEV-001 --yes-write-test-data

The password is read from SMOKE_PASSWORD or asked in a hidden prompt. The account must be an admin
(or engineer) who can see the device.

WRITES TEST DATA (hence the flag): one ticket, which it cancels; one photo, which it deletes; one
forgot-password notice to the organization's admins. `--check-rate-limit` also sends 40 failed sign-ins
from this machine (afterwards sign-in from this address is refused for about a minute).

Exit code 0 = every check passed; 1 = a check failed (each failure is printed); 2 = bad arguments.
"""
import argparse
import getpass
import json
import os
import struct
import sys
import uuid
import zlib
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

FAILURES = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'' if ok else '  ' + detail}")
    if not ok:
        FAILURES.append(name)
    return ok


def call(base, method, path, token=None, body=None, raw=None, content_type=None, timeout=30):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    if raw is not None:
        data, headers["Content-Type"] = raw, content_type
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(base + path, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def as_json(body):
    try:
        return json.loads(body or b"null")
    except ValueError:
        return None


def tiny_png() -> bytes:
    """A valid 2x2 PNG, built here so the script needs no image library."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * 2 for _ in range(2))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def multipart(field, filename, content, mime):
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def is_error(body, code):
    data = as_json(body)
    return isinstance(data, dict) and isinstance(data.get("error"), dict) and data["error"].get("code") == code


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-url", default="http://localhost:8000", help="the proxy, without /api/v1")
    p.add_argument("--email", required=True)
    p.add_argument("--device-code", required=True, help="a device the account can see (e.g. DEV-001)")
    p.add_argument("--yes-write-test-data", action="store_true", help="required: see the description")
    p.add_argument("--check-rate-limit", action="store_true", help="also check the sign-in rate limit")
    args = p.parse_args(argv)
    if not args.yes_write_test_data:
        print("Refusing to run without --yes-write-test-data (it writes test data; read the description).",
              file=sys.stderr)
        return 2
    base, api = args.base_url.rstrip("/"), "/api/v1"
    password = os.environ.get("SMOKE_PASSWORD") or getpass.getpass(f"Password for {args.email}: ")

    try:
        status, body, _ = call(base, "GET", "/health")
    except URLError as exc:
        print(f"FAIL  the deployment cannot be reached at {base} ({exc.reason})")
        return 1
    check("GET /health", status == 200, f"status {status}")
    status, body, _ = call(base, "GET", "/health/db")
    check("GET /health/db (database reachable)", status == 200, f"status {status}")

    status, body, _ = call(base, "POST", f"{api}/auth/login", body={"identifier": args.email, "password": password})
    token = (as_json(body) or {}).get("token") if status == 200 else None
    if not check("sign in", bool(token), f"status {status}"):
        return 1
    status, body, _ = call(base, "GET", f"{api}/auth/me", token)
    check("GET /auth/me", status == 200 and (as_json(body) or {}).get("email", "").lower() == args.email.lower())

    for path in ("/devices?page_size=5", "/tickets?page_size=5", "/notifications", "/maintenance-types",
                 "/inventory?page_size=5", "/risk-assessments/summary", "/qa-records/summary",
                 "/analytics/overview", "/analytics/trends?interval=week"):
        status, body, _ = call(base, "GET", api + path, token)
        check(f"GET {path}", status == 200, f"status {status}: {body[:200]!r}")

    status, body, _ = call(base, "GET", f"{api}/devices?q={args.device_code}", token)
    items = [d for d in (as_json(body) or {}).get("items", []) if d.get("device_code") == args.device_code]
    if not check(f"device {args.device_code} is visible", status == 200 and len(items) == 1):
        return 1
    device_id = items[0]["id"]

    status, body, _ = call(base, "POST", f"{api}/tickets", token, body={
        "device_id": device_id, "category": "Other", "description": "B11 deployment smoke test - cancelled"})
    ticket = as_json(body) or {}
    if check("create a ticket", status == 201 and ticket.get("status") == "open", f"status {status}: {body[:200]!r}"):
        raw, ctype = multipart("file", "smoke.png", tiny_png(), "image/png")
        status, body, _ = call(base, "POST", f"{api}/tickets/{ticket['id']}/attachments", token, raw=raw,
                               content_type=ctype)
        photo = as_json(body) or {}
        if check("upload a photo (written to the attachments volume)", status == 201, f"status {status}: {body[:200]!r}"):
            status, content, headers = call(base, "GET", f"{api}/attachments/{photo['id']}", token)
            check("download the photo through the API", status == 200 and content.startswith(b"\x89PNG"),
                  f"status {status}")
            status, content, _ = call(base, "GET", f"{api}/attachments/{photo['id']}")
            check("the photo is private (no token: 401)", status == 401, f"status {status}")
            status, body, _ = call(base, "DELETE", f"{api}/attachments/{photo['id']}", token)
            check("delete the photo", status == 204, f"status {status}: {body[:200]!r}")
        status, body, _ = call(base, "PATCH", f"{api}/tickets/{ticket['id']}/status", token, body={"status": "cancelled"})
        check("cancel the test ticket", status == 200, f"status {status}: {body[:200]!r}")

    status, body, _ = call(base, "POST", f"{api}/auth/forgot-password", body={"email": args.email})
    check("POST /auth/forgot-password answers 202", status == 202, f"status {status}")
    status, body, _ = call(base, "POST", f"{api}/ai/chat", token, body={"question": "smoke test",
                                                                         "history": [{"role": "user", "text": "smoke test"}]})
    check("POST /ai/chat answers (200 with an AI service, else 503 ai_unavailable)",
          status == 200 or (status == 503 and is_error(body, "ai_unavailable")), f"status {status}: {body[:200]!r}")

    # The proxy's own limits, in the API's error format
    big = b"\0" * (7 * 1024 * 1024)
    status, body, _ = call(base, "POST", f"{api}/tickets/{uuid.uuid4()}/attachments", token, raw=big,
                           content_type="application/octet-stream")
    check("a 7 MB request is refused by the proxy (413 file_too_large)", status == 413 and is_error(body, "file_too_large"),
          f"status {status}: {body[:200]!r}")
    status, body, _ = call(base, "GET", f"{api}/no-such-endpoint", token)
    check("unknown path: the API's 404 passes through", status == 404 and is_error(body, "not_found"),
          f"status {status}: {body[:200]!r}")

    if args.check_rate_limit:
        codes = [call(base, "POST", f"{api}/auth/login", body={"identifier": "nobody@smoke.invalid",
                                                               "password": "wrong-password"})[0:2] for _ in range(40)]
        limited = [b for s, b in codes if s == 429]
        check("sign-in is rate limited (429 rate_limited)", bool(limited) and is_error(limited[0], "rate_limited"),
              f"statuses {sorted({s for s, _ in codes})}")

    print(f"\n{'All checks passed.' if not FAILURES else f'{len(FAILURES)} check(s) failed.'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
