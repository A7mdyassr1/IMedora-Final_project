"""
Initialize a NEW installation, once: the first organization, its first hospital and its first administrator.

    python -m app.bootstrap                      asks for every value (the password is not shown)

Values can also be given as options; only the missing ones are asked for:

    python -m app.bootstrap --organization-name "City Health" --organization-code CITY \\
        --hospital-name "City Main Hospital" --hospital-code CITY-MAIN \\
        --admin-name "Admin Name" --admin-email admin@example.org

The password is never an option, because options end up in the shell history and in process lists. Without a terminal
(automation), set IMEDORA_BOOTSTRAP_PASSWORD, and optionally IMEDORA_BOOTSTRAP_EMAIL, in the environment.

It refuses to run when an organization or an administrator already exists. It never changes existing rows.
Run it from the folder that contains `app/`, after the migrations.

Exit codes: 0 = initialized, 1 = refused or failed (nothing changed, unless the message says that the result is not
known), 2 = missing or invalid input. Once the data is saved the result is always 0, also after Ctrl+C.
"""
import argparse
import getpass
import os
import signal
import sys
import uuid
from typing import List, NoReturn, Optional, TextIO

from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError, ProgrammingError, SQLAlchemyError

from app.core.config import get_settings
from app.core.database import get_engine, get_session_factory
from app.core.exceptions import AppError
from app.core.roles import Role
from app.models.organization import Organization
from app.schemas.structure import HospitalCreate
from app.schemas.user import MIN_PASSWORD_LENGTH, UserCreate
from app.services.bootstrap_service import BootstrapService, OrganizationCreate

PASSWORD_ENV = "IMEDORA_BOOTSTRAP_PASSWORD"
EMAIL_ENV = "IMEDORA_BOOTSTRAP_EMAIL"
FIELDS = (("organization_name", "Organization name"), ("organization_code", "Organization code"),
          ("hospital_name", "Hospital name"), ("hospital_code", "Hospital code"),
          ("admin_name", "Administrator full name"), ("admin_email", "Administrator email"))
LOCK_NOT_AVAILABLE = "55P03"
UNDEFINED_TABLE = "42P01"


_unusable: List[TextIO] = []       # streams that failed once; what is written to them afterwards is lost


def _say(message: str, stream: TextIO) -> bool:
    """Prints; False if the stream cannot be written to. Never raises for the text or the stream, so a message cannot
    change the result of the command."""
    if stream in _unusable:
        return False
    try:
        print(message, file=stream, flush=True)
        return True
    except UnicodeEncodeError:
        encoding = stream.encoding or "ascii"
        return _say(message.encode(encoding, "backslashreplace").decode(encoding) +
                    "\n(This console cannot show some characters; they are printed as codes. Saved values are not affected.)",
                    stream)
    except (OSError, ValueError):       # closed pipe or stream
        _unusable.append(stream)
        try:                            # or Python would fail again when it flushes the stream at exit
            os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())
        except (OSError, ValueError):
            pass
        return False


def _stop(code: int, message: str) -> NoReturn:
    _say(message, sys.stderr)
    raise SystemExit(code)


def _arguments(argv: Optional[List[str]]) -> argparse.Namespace:
    # No abbreviations, and unknown options are not echoed: one of them could be a mistyped password.
    p = argparse.ArgumentParser(prog="python -m app.bootstrap", description=__doc__, allow_abbrev=False,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    for name, label in FIELDS:
        p.add_argument("--" + name.replace("_", "-"), help=label)
    p.add_argument("--hospital-address", help="Hospital address (optional)")
    args, unknown = p.parse_known_args(argv)
    if unknown:
        _stop(2, "Unknown option or value (not shown). See --help. The password is never an option.")
    return args


def _complete(args: argparse.Namespace) -> None:
    args.admin_email = args.admin_email or os.environ.get(EMAIL_ENV)
    missing = [(name, label) for name, label in FIELDS if not getattr(args, name)]
    if missing and not sys.stdin.isatty():
        _stop(2, "Missing: " + ", ".join("--" + name.replace("_", "-") for name, _ in missing))
    for name, label in missing:
        setattr(args, name, input(f"{label}: "))


def _password() -> str:
    value = os.environ.pop(PASSWORD_ENV, None)
    if value is not None:
        return value
    if not sys.stdin.isatty():      # getpass would fall back to reading with echo
        _stop(2, f"No password: run this in a terminal, or set {PASSWORD_ENV}.")
    value = getpass.getpass(f"Administrator password (at least {MIN_PASSWORD_LENGTH} characters, not shown): ")
    if value != getpass.getpass("Repeat the password: "):
        _stop(2, "The passwords do not match.")
    return value


def _validated(what: str, model, **values):
    try:
        return model(**values)
    except ValidationError as exc:  # field and rule only: the rejected value may be the password
        _stop(2, "\n".join(f"Invalid {what} {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()))


class _Progress:
    """What main() needs to report the result, whatever interrupted the work."""
    service: Optional[BootstrapService] = None
    success = ""

    def saved(self) -> bool:
        if self.service is None or not self.service.commit_started:
            return False
        if self.service.committed:
            return True
        # Interrupted, or the connection was lost, between sending the commit and its confirmation.
        try:
            with get_session_factory()() as db:
                if db.get(Organization, self.service.organization_id) is not None:
                    return True
        except SQLAlchemyError:
            pass
        _stop(1, "The result is not known: the connection ended while the data was being saved. Run the command again: "
                 "it refuses if the installation was initialized, and otherwise initializes it.")


def _run(args: argparse.Namespace, progress: _Progress) -> None:
    url = get_engine().url
    _say(f"Database: {url.database} on {url.host}", sys.stdout)
    with get_session_factory()() as db:
        service = BootstrapService(db)
        service.ensure_uninitialized()      # before asking anything; checked again under the lock
        db.rollback()

        _complete(args)
        organization = _validated("organization", OrganizationCreate, name=args.organization_name, code=args.organization_code)
        hospital = _validated("hospital", HospitalCreate, name=args.hospital_name, code=args.hospital_code,
                              address=args.hospital_address)
        admin = _validated("administrator", UserCreate, email=args.admin_email, full_name=args.admin_name,
                           password=_password(), role=Role.ADMIN, hospital_id=uuid.uuid4())  # replaced by the new hospital
        progress.success = (
            f"Initialized organization '{organization.code}' with hospital '{hospital.code}'.\n"
            f"Administrator: {admin.email}. Sign in, then add the other hospitals and users in the application.")
        progress.service = service
        service.initialize(organization, hospital, admin)


def _failed(exc: BaseException) -> NoReturn:
    """Only for a run that saved nothing."""
    if isinstance(exc, SystemExit):
        raise exc
    if isinstance(exc, (KeyboardInterrupt, EOFError)):
        _stop(1, "\nCancelled. Nothing was changed.")
    if isinstance(exc, AppError):
        _stop(1, exc.message)
    if isinstance(exc, SQLAlchemyError):  # never the driver's text: it can hold submitted values or the connection
        state = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None) if isinstance(exc, DBAPIError) else None
        if state == LOCK_NOT_AVAILABLE:
            _stop(1, "Another process is writing to the database. Nothing was changed. Try again.")
        if isinstance(exc, ProgrammingError) and state == UNDEFINED_TABLE:
            _stop(1, "The database has no IMedora tables. Run the migrations first (alembic upgrade head).")
        if state is None:
            _stop(1, f"The database could not be used ({type(exc).__name__}): check that it is running and that DATABASE_URL is "
                     "right. Nothing was changed.")
        _stop(1, f"Database error ({type(exc).__name__}, SQLSTATE {state}). Nothing was changed.")
    _stop(1, f"Unexpected error ({type(exc).__name__}). Nothing was changed.")


def main(argv: Optional[List[str]] = None) -> None:
    args = _arguments(argv)
    try:
        get_settings()
    except ValidationError as exc:
        _stop(2, "Invalid configuration: " + ", ".join(str(e["loc"][0]) if e["loc"] else e["msg"] for e in exc.errors()))
    progress = _Progress()
    try:
        _run(args, progress)
        signal.signal(signal.SIGINT, signal.SIG_IGN)    # saved: only the report is left
    except BaseException as exc:
        signal.signal(signal.SIGINT, signal.SIG_IGN)    # a second Ctrl+C must not hide the result of the first
        if not progress.saved():
            _failed(exc)
    if not _say(progress.success, sys.stdout):
        _say(progress.success, sys.stderr)


if __name__ == "__main__":
    main()
