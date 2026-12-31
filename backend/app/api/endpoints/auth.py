from fastapi import APIRouter, BackgroundTasks, Depends, File, Request, Response, UploadFile
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.api.deps import bearer_scheme, get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest, ForgotPasswordRequest, ForgotPasswordResponse, LoginRequest, TokenResponse,
)
from app.schemas.user import CurrentUserResponse
from app.services.auth_service import AuthService, process_password_reset_request
from app.services.avatar_service import AvatarService

router = APIRouter(prefix="/auth", tags=["auth"])


def _current(user: User, db: Session) -> CurrentUserResponse:
    """The signed-in user as login and /auth/me return it (the same object; B14: with `avatar_url`)."""
    return CurrentUserResponse.model_validate(user).model_copy(update={"avatar_url": AvatarService(db).url(user)})


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={401: {"description": "Invalid email or password (also returned for inactive accounts)"}},
    summary="Log in with email + password",
)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user, token, expires_in = AuthService(db).login(body.identifier, body.password)
    return TokenResponse(access_token=token, token=token, expires_in=expires_in, user=_current(user, db))


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    status_code=202,
    summary="Ask an administrator to reset a forgotten password",
    description=(
        "No sign-in needed. IMedora has no e-mail service: when the email belongs to an account that can sign in, "
        "the organization's administrators receive an in-app notification (`password_reset_requested`) and set a "
        "new password with `POST /users/{id}/reset-password`. An administrator who still has an unread request "
        "for the same account is not notified again.\n\n"
        "Every well-formed request gets `202` with the same message, whether or not the account exists. The "
        "request is processed after the answer is sent, so the answer's timing does not depend on it either. "
        "A request for the organization's only administrator notifies nobody (the account itself is never "
        "notified). Not rate limited: limit it at the reverse proxy."
    ),
)
def forgot_password(body: ForgotPasswordRequest, background: BackgroundTasks):
    background.add_task(process_password_reset_request, body.identifier)
    return ForgotPasswordResponse()


@router.post(
    "/logout", status_code=204, summary="Sign out",
    description="The access token of this request stops working at once; other sign-ins of the same user are not "
                "affected. Kept in the server's memory: after a restart of the backend, a token that was signed out "
                "before works again until it expires (ACCESS_TOKEN_EXPIRE_MINUTES) or the password changes. "
                "`401` when the token was already invalid: the client is signed out either way.",
)
def logout(user: User = Depends(get_current_user), credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
           db: Session = Depends(get_db)):
    AuthService(db).logout(user, credentials.credentials)
    return Response(status_code=204)


@router.get("/me", response_model=CurrentUserResponse, summary="Current user",
            description="B14: also `avatar_url`, the path of your profile picture, or null when you have none "
                        "(the login response's `user` is the same object).")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _current(user, db)


# ---- your own profile picture (B14) ----------------------------------------------------------------------
@router.get(
    "/me/avatar", summary="Your profile picture",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 304: {"description": "Not modified (ETag)"},
               404: {"description": "You have no profile picture"}},
    description="Only your own picture: the path has no user id. Send `If-None-Match` with the last `ETag` to "
                "get `304` while the picture is unchanged.",
)
def get_avatar(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    avatar = AvatarService(db).get(user)
    etag = f'"{avatar.version}"'
    headers = {"ETag": etag, "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache",
               "Content-Disposition": "inline"}
    if etag in [t.strip() for t in request.headers.get("if-none-match", "").split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(content=avatar.content, media_type=avatar.mime_type, headers=headers)


@router.post(
    "/me/avatar", response_model=CurrentUserResponse, summary="Upload or replace your profile picture",
    responses={413: {"description": "Larger than AVATAR_MAX_MB (`file_too_large`)"},
               415: {"description": "Not a JPEG or PNG image (`unsupported_file`)"}},
    description="Multipart field `file`: a JPEG or PNG image, recognised from its content (the file name and the "
                "declared type are ignored), at most AVATAR_MAX_MB (default 2). Metadata (GPS, EXIF) is removed and "
                "the orientation applied. Replaces your previous picture. Returns your profile with the new "
                "`avatar_url`. Audited.",
)
def upload_avatar(file: UploadFile = File(...), user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    data = file.file.read(get_settings().avatar_max_bytes + 1)   # never more than the limit + 1 byte in memory
    AvatarService(db).upload(user, data)
    return _current(user, db)


@router.delete("/me/avatar", status_code=204, summary="Remove your profile picture",
               description="Back to no picture (`avatar_url` null). `204` also when you had none. Audited when a "
                           "picture is removed. Never touches ticket, device or record attachments.")
def delete_avatar(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    AvatarService(db).delete(user)
    return Response(status_code=204)


@router.post("/change-password", status_code=204, summary="Change your own password")
def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    AuthService(db).change_password(user, body.current_password, body.new_password)
    return Response(status_code=204)
