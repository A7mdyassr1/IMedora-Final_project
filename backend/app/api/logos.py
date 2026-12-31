"""Shared by the logo endpoints of organizations, hospitals and maintenance companies."""
import hashlib

from fastapi import Request, Response, UploadFile

from app.core.config import get_settings
from app.services.attachment_service import StoredFile

LOGO_RESPONSES = {200: {"content": {"image/jpeg": {}, "image/png": {}}}, 404: {"description": "No logo"}}
LOGO_UPLOAD_NOTE = ("Multipart field `file`: a JPEG or PNG image, recognised from its content, at most MAX_UPLOAD_MB. "
                    "Metadata is removed. Replaces the previous logo. Audited.")


def read_logo(file: UploadFile) -> bytes:
    return file.file.read(get_settings().max_upload_bytes + 1)  # never more than the limit + 1 byte in memory


def logo_response(request: Request, logo: StoredFile) -> Response:
    etag = f'"{hashlib.sha256(logo.content).hexdigest()[:16]}"'
    headers = {"ETag": etag, "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-cache",
               "Content-Disposition": "inline"}
    if etag in [t.strip() for t in request.headers.get("if-none-match", "").split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(content=logo.content, media_type=logo.mime_type, headers=headers)
