"""Early refusal of oversized uploads (B5 CP4; B12 adds the import files).

FastAPI parses (and spools to disk) a multipart body before the endpoint runs, so the endpoint's own
size check alone would still let a client upload a huge file first. This pure ASGI middleware
answers 413 file_too_large BEFORE reading the body when the request's Content-Length already shows
it is too big. Requests without a Content-Length (chunked) still reach the endpoint, which never
keeps more than the limit + 1 byte in memory; production deployments should also cap the request
size at the reverse proxy.

    upload                                   limit
    ---------------------------------------  ----------------------------
    POST /tickets/{id}/attachments (photos)  MAX_UPLOAD_MB
    POST /devices/{id}/attachments,          MAX_UPLOAD_MB
         /maintenance-records/{id}/attachments (documents, B13),
         /maintenance-contracts/{id}/attachments
    POST .../logo (organization, hospital,   MAX_UPLOAD_MB
         maintenance company)
    POST /imports/{kind}/preview (B12)       IMPORT_MAX_MB
    POST /auth/me/avatar (B14)               AVATAR_MAX_MB
"""
import json
import re

from app.core.config import get_settings

MULTIPART_OVERHEAD = 64 * 1024  # boundaries and part headers around the file


class UploadSizeLimitMiddleware:
    def __init__(self, app, api_prefix: str = "/api/v1"):
        self.app = app
        prefix = re.escape(api_prefix)
        # (path pattern, settings -> (limit in bytes, limit in MB))
        self.uploads = (
            (re.compile(rf"^{prefix}/(tickets|devices|maintenance-records|maintenance-contracts)/[^/]+/attachments/?$"),
             lambda s: (s.max_upload_bytes, s.max_upload_mb)),
            (re.compile(rf"^{prefix}/(organizations/current|(hospitals|maintenance-companies)/[^/]+)/logo/?$"),
             lambda s: (s.max_upload_bytes, s.max_upload_mb)),
            (re.compile(rf"^{prefix}/imports/[^/]+/preview/?$"), lambda s: (s.import_max_bytes, s.import_max_mb)),
            (re.compile(rf"^{prefix}/auth/me/avatar/?$"), lambda s: (s.avatar_max_bytes, s.avatar_max_mb)),
        )

    def _limit(self, path: str):
        for pattern, limit in self.uploads:
            if pattern.match(path):
                return limit(get_settings())
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST":
            limit = self._limit(scope["path"])
            length = dict(scope.get("headers") or []).get(b"content-length")
            if (limit is not None and length is not None and length.isdigit()
                    and int(length) > limit[0] + MULTIPART_OVERHEAD):
                body = json.dumps({"error": {"code": "file_too_large",
                                             "message": f"The file is larger than {limit[1]} MB.",
                                             "details": []}}).encode()
                await send({"type": "http.response.start", "status": 413,
                            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                        (b"connection", b"close")]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)
