"""SCRAM-SHA-256 verifier for a PostgreSQL password (RFC 5802 / RFC 7677), standard library only.

Used by setup_test_database.ps1 so the server only ever receives the verifier, never the password:
`CREATE ROLE ... PASSWORD 'SCRAM-SHA-256$...'` stores it as is, and a statement that fails and is written
to the server log then shows no password. This is what psql's \\password does.

Usage: the password is read from the FIRST LINE OF STDIN (never from the command line; a leading UTF-8 BOM is
ignored); the verifier is
written to stdout. Passwords must be printable ASCII: PostgreSQL applies SASLprep, which changes nothing
for printable ASCII, so this verifier matches what the server computes.
"""
import base64
import hashlib
import hmac
import os
import sys

ITERATIONS = 4096  # PostgreSQL's default scram_iterations


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def scram_keys(password: str, salt: bytes, iterations: int = ITERATIONS) -> tuple[bytes, bytes, bytes]:
    """(ClientKey, StoredKey, ServerKey) of RFC 5802."""
    if not password or any(not (32 <= ord(ch) < 127) for ch in password):
        raise ValueError("the password must be non-empty printable ASCII")
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("ascii"), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    return client_key, stored_key, server_key


def scram_sha256_verifier(password: str, salt: bytes | None = None, iterations: int = ITERATIONS) -> str:
    salt = os.urandom(16) if salt is None else salt
    _, stored_key, server_key = scram_keys(password, salt, iterations)
    return f"SCRAM-SHA-256${iterations}:{_b64(salt)}${_b64(stored_key)}:{_b64(server_key)}"


def read_password(raw: bytes) -> str:
    """The first line of stdin as ASCII. A leading UTF-8 byte-order mark is dropped: Windows PowerShell can add
    one when it pipes text to a program, depending on the console's input encoding."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    line = raw.split(b"\n", 1)[0].rstrip(b"\r")
    try:
        return line.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("the password must be non-empty printable ASCII") from None


def main() -> int:
    try:
        password = read_password(sys.stdin.buffer.read())
        verifier = scram_sha256_verifier(password)
    except ValueError as exc:
        print(f"scram_verifier: {exc}", file=sys.stderr)
        return 1
    print(verifier)
    return 0


if __name__ == "__main__":
    sys.exit(main())
