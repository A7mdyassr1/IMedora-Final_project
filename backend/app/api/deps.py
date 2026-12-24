import hmac
import logging
import re
from dataclasses import dataclass

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.ai_data_access import CORRELATION_HEADER, BudgetExceeded, UnknownToken, get_ledger, route_allowed
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError, ForbiddenError, UnauthorizedError
from app.core.roles import Role
from app.models.user import User
from app.services.auth_service import AuthService

logger = logging.getLogger(__name__)

# auto_error=False: we raise our own 401 so the body matches every other error.
bearer_scheme = HTTPBearer(auto_error=False, description="Paste the access_token from POST /api/v1/auth/login")

# Kept for compatibility: the AI data token is now limited to GET (Decision 7, app/core/ai_data_access.py).
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_PARAM_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,39}")


class ReadOnlyTokenError(ForbiddenError):
    code = "read_only_token"
    default_message = "This token can only read data."


class AiRouteNotAllowedError(ForbiddenError):
    code = "ai_route_not_allowed"
    default_message = "This token cannot read this data."


class AiBudgetExceededError(AppError):
    status_code = 429
    code = "ai_budget_exceeded"
    default_message = "This token has made all the calls it may make."


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise UnauthorizedError("Authentication required.")
    # Signature, expiry, password stamp, and user/organization/hospital active status:
    # all checked on every request (AuthService.authenticate). A token that fails them is 401
    # whatever its scope; only a valid read-only token reaches the method check below.
    user, claims = AuthService(db).authenticate(credentials.credentials)
    if claims.read_only:
        check_ai_data_callback(request, user, claims)
    return user


def check_ai_data_callback(request: Request, user: User, claims) -> None:
    """Decision 7: the rules for the AI service's read-only data token (app/core/ai_data_access.py), checked
    here, in the one dependency every signed-in endpoint uses, before any endpoint code runs. One log line per
    callback: user, correlation id, route TEMPLATE, query parameter NAMES and the outcome - never values."""
    route = getattr(request.scope.get("route"), "path", None)
    params = sorted(set(request.query_params.keys()))
    outcome = "error"  # until every check has passed
    try:
        if request.method != "GET":
            outcome = "method_refused"
            raise ReadOnlyTokenError()
        if user.role.name == Role.DEPARTMENT_USER.value:
            outcome = "role_refused"
            raise AiRouteNotAllowedError()
        if not route_allowed(get_settings().api_v1_prefix, route, request.url.path, params):
            outcome = "route_refused"
            raise AiRouteNotAllowedError()
        header = request.headers.getlist(CORRELATION_HEADER)
        if len(header) != 1 or not hmac.compare_digest(header[0].encode(), (claims.cid or "").encode()):
            outcome = "cid_mismatch"
            raise UnauthorizedError("Invalid or expired token.")
        try:
            get_ledger().spend(claims.jti, str(user.id), claims.cid)
        except UnknownToken:
            outcome = "unknown_jti"
            raise UnauthorizedError("Invalid or expired token.")
        except BudgetExceeded:
            outcome = "budget_exceeded"
            raise AiBudgetExceededError()
        outcome = "allowed"
    finally:
        # Parameter NAMES are client text too: only plain identifiers are logged, others are counted.
        named = [k for k in params if _PARAM_NAME.fullmatch(k)]
        other = len(params) - len(named)
        shown = ",".join(named) + (f",+{other} invalid" if other else "")
        log = logger.info if outcome == "allowed" else logger.warning
        log("AI data callback user_id=%s cid=%s method=%s route=%s params=%s outcome=%s", user.id, claims.cid,
            request.method if request.method.isalpha() else "?", route or "unmatched", shown or "-", outcome)


def require_roles(*roles: Role):
    """Dependency factory: `Depends(require_roles(Role.ADMIN, Role.BIOMEDICAL_ENGINEER))`."""
    allowed = {r.value for r in roles}

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role.name not in allowed:
            raise ForbiddenError()
        return user

    return dependency


@dataclass
class Pagination:
    page: int
    page_size: int


def pagination_params(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> Pagination:
    return Pagination(page=page, page_size=page_size)


# ---- reusable authorization levels -------------------------------------------------
# Read access: any authenticated user (always organization-scoped).
# Structure (hospitals/departments/locations): administrators.
# Catalog and devices: administrators + biomedical engineers.
CurrentUser = Depends(get_current_user)
AdminOnly = Depends(require_roles(Role.ADMIN))
CanManageAssets = Depends(require_roles(Role.ADMIN, Role.BIOMEDICAL_ENGINEER))
