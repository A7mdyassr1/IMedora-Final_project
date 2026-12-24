# B14 — Profile pictures (avatars)

Every signed-in user can add, replace, view and remove **their own** profile picture. There is no way to
read or change another user's picture: the paths name no user, and the user always comes from the token.

No database schema change and no migration: the picture is one file per user, named by the user's id, in
its own storage folder (`AVATAR_DIR`), separate from ticket / device / maintenance-record attachments.

## Endpoints

All paths are under `/api/v1`. All need `Authorization: Bearer <token>`.

| Method and path | Success | Notes |
|---|---|---|
| `GET /auth/me` | `200` user, with **`avatar_url`** | `avatar_url`: `"/api/v1/auth/me/avatar?v=<version>"` or `null`. All other fields unchanged. |
| `POST /auth/login` | `200` token response | `user` is the same object as `GET /auth/me`, so it has `avatar_url` too. Nothing else changes. |
| `GET /auth/me/avatar` | `200` the image bytes | `Content-Type: image/jpeg` or `image/png`. `ETag`; `If-None-Match` → `304`. |
| `POST /auth/me/avatar` | `200` user, with the new `avatar_url` | Multipart form, one field named **`file`**. Adds or replaces. |
| `DELETE /auth/me/avatar` | `204`, empty body | Back to no picture. Also `204` when there was none. |

### Response shapes (captured from the running API)

`GET /auth/me`, the `POST /auth/me/avatar` answer, and `user` in the login answer:

```json
{
  "id": "62a71ba0-335c-478f-9dca-81463d7371cb",
  "organization_id": "cbaab407-5c97-41dc-a471-e159c4043ae0",
  "email": "tech@example.org",
  "full_name": "Tech One",
  "role": "technician",
  "hospital_id": "c3bfb124-b5fa-41c5-97b9-d80429b27794",
  "hospital_name": "Hospital One",
  "department_id": null,
  "department_name": null,
  "is_active": true,
  "created_at": "2026-12-05T22:54:22.081399+02:00",
  "avatar_url": "/api/v1/auth/me/avatar?v=18ee76ed3f3f2423-15e12b-131"
}
```

Login: `{"access_token": "...", "token": "...", "token_type": "bearer", "expires_in": 28800, "user": { ...as above... }}`.

`GET /auth/me/avatar` headers: `Content-Type: image/jpeg|image/png`, `ETag: "<version>"`,
`Cache-Control: private, no-cache`, `X-Content-Type-Options: nosniff`, `Content-Disposition: inline`.
`304` has the same headers and no body.

### Errors

Envelope: `{"error": {"code": "...", "message": "..."}}` (`details` only for validation errors). Show
`message` to the user.

| Status | `code` | When |
|---|---|---|
| `401` | `unauthorized` | No token, an invalid or expired token, an inactive account (every endpoint) |
| `403` | `read_only_token` | `POST` / `DELETE` with a read-only AI token (viewing is allowed) |
| `404` | `not_found` | `GET /auth/me/avatar` when you have no picture |
| `413` | `file_too_large` | Larger than `AVATAR_MAX_MB` (default 2 MB) |
| `415` | `unsupported_file` | Not a JPEG or PNG by content (also empty, truncated, SVG, GIF, WebP, HEIC, PDF, over 40 MP) |
| `422` | `validation_error` | No `file` field in the form (`details: [{"field": "body.file", ...}]`) |
| `500` | `internal_error` | Storage or database failure; your previous picture is kept |

A refused or failed upload never changes your current picture.

## What is accepted

| Check | Result |
|---|---|
| Type | JPEG or PNG, recognised **from the content**. The file name and the declared content type are ignored. |
| Size | At most `AVATAR_MAX_MB` (default 2, allowed 1–10), refused before the body is read when `Content-Length` says so. |
| Content | Decoded and saved again: GPS / EXIF / XMP / comments removed, orientation applied, > 40 megapixels refused. |
| Name | The stored file is named by the server (the user's id). The uploaded file name is never used. |

## Requests

```bash
# upload or replace
curl -X POST "$API/api/v1/auth/me/avatar" -H "Authorization: Bearer $TOKEN" -F "file=@me.jpg"
# remove
curl -X DELETE "$API/api/v1/auth/me/avatar" -H "Authorization: Bearer $TOKEN"
# view (save to a file)
curl "$API/api/v1/auth/me/avatar" -H "Authorization: Bearer $TOKEN" -o me.jpg
```

Web (TypeScript, `fetch`). Do **not** set `Content-Type` yourself for `FormData`; the browser adds the
multipart boundary:

```ts
async function uploadAvatar(file: File): Promise<User> {
  const form = new FormData();
  form.append("file", file);                       // the field name must be "file"
  const r = await fetch(`${API}/api/v1/auth/me/avatar`, {
    method: "POST", headers: { Authorization: `Bearer ${token}` }, body: form,
  });
  if (!r.ok) throw new Error((await r.json()).error.message);   // 413 / 415 / 422 ...
  return r.json();                                 // the refreshed user, with the new avatar_url
}

async function deleteAvatar(): Promise<void> {
  const r = await fetch(`${API}/api/v1/auth/me/avatar`, {
    method: "DELETE", headers: { Authorization: `Bearer ${token}` },
  });
  if (r.status !== 204) throw new Error((await r.json()).error.message);
}
```

Flutter (`http` package):

```dart
Future<Map<String, dynamic>> uploadAvatar(String path) async {
  final req = http.MultipartRequest('POST', Uri.parse('$api/api/v1/auth/me/avatar'))
    ..headers['Authorization'] = 'Bearer $token'
    ..files.add(await http.MultipartFile.fromPath('file', path));   // field "file"
  final res = await http.Response.fromStream(await req.send());
  final body = jsonDecode(res.body) as Map<String, dynamic>;
  if (res.statusCode != 200) throw Exception(body['error']['message']);
  return body;                                     // the refreshed user, with avatar_url
}

Future<void> deleteAvatar() async {
  final res = await http.delete(Uri.parse('$api/api/v1/auth/me/avatar'),
      headers: {'Authorization': 'Bearer $token'});
  if (res.statusCode != 204) throw Exception(jsonDecode(res.body)['error']['message']);
}
```

## Displaying the picture

The picture needs the bearer token, so a plain `<img src="/api/v1/auth/me/avatar">` gets `401` (browsers
do not send the `Authorization` header for images). Fetch the bytes with the header and show them:

```ts
async function avatarObjectUrl(avatarUrl: string | null): Promise<string | null> {
  if (!avatarUrl) return null;                     // no picture: show initials / a placeholder
  const r = await fetch(`${API}${avatarUrl}`, { headers: { Authorization: `Bearer ${token}` } });
  if (r.status === 404) return null;               // removed meanwhile (e.g. on another device)
  if (!r.ok) throw new Error("avatar not loaded");
  return URL.createObjectURL(await r.blob());      // <img src={objectUrl}>; revokeObjectURL when replaced
}
```

Flutter: `Image.network('$api$avatarUrl', headers: {'Authorization': 'Bearer $token'})`, or fetch the bytes
and use `Image.memory(bytes)`. With `avatar_url == null`, show a placeholder.

`avatar_url` is a **path**: prefix it with the API's origin (as above). Its `v` value is opaque; never
parse it or build the URL yourself.

## Caching and refreshing

- **`avatar_url` is the cache key.** It changes whenever the picture changes (upload, replace, delete →
  `null`) and stays the same while it does not. Keep the decoded image keyed by `avatar_url`; when the
  value from `/auth/me` (or login, or the upload answer) differs from the one you have, fetch again and
  drop the old image (`URL.revokeObjectURL`). Flutter's `Image.network` caches per URL, so a new
  `avatar_url` loads the new picture by itself.
- **After `POST`**: use the returned user; its `avatar_url` is already the new one.
  **After `DELETE` (`204`)**: set `avatar_url` to `null` locally (or call `GET /auth/me`).
- **Other devices** see a change the next time they load `/auth/me` (app start, session restore, pull to
  refresh): a different `avatar_url` means fetch again.
- The server answers `Cache-Control: private, no-cache`: browsers must check again before reusing, and
  shared caches must not store it. `ETag` + `If-None-Match` turns that check into a body-less `304` when
  nothing changed. The server ignores the `?v=` query and always serves your current picture.

## Storage, consistency, backup, audit

- `AVATAR_DIR`: default `<repo>/storage/avatars` (git-ignored); in Docker `/data/avatars`, compose volume
  **`avatars`**. Created owner-only (`0700`; files `0600`). Back it up together with the database and the
  attachments (see `docs/deployment/README.md`).
- Each change is audited in `audit_logs`: `table_name = "user_avatars"`, `record_id` = the user, action
  `insert` / `update` / `delete`, and the picture's type, size and SHA-256 (never the image).
- **The committed audit log decides; the files follow it, also after a crash.** Changes of one user's
  picture are serialised by a lock on the user's row. A change is first only staged next to the picture
  (`<id>.new` with the new picture, or an empty `<id>.del` marker); the current picture is untouched.
  Then the audit row is committed. Then the staged change is settled against the latest committed audit
  row: completed when the log confirms it (same SHA-256 / a delete), discarded when it does not. If the
  process dies between the steps, the next access (`/auth/me`, login, viewing, or the next change)
  settles what was left. Every file write is flushed and renamed atomically, so nobody ever sees half a
  picture, and replacing or deleting leaves no orphaned files.
- No reverse proxy is wired yet (deployment scope Q1(a), 2026-12-08). When the B11 nginx proxy is added, its
  `client_max_body_size` (6 MB in its configuration) must be raised if `AVATAR_MAX_MB` is set above 5.

## Limitations

- One picture per user; no other sizes or thumbnails are generated (resize or crop on the device first).
- Pictures of **other** users (user lists, ticket assignees) are not available in B14.
- Deactivated or soft-deleted users keep their file on disk (it is not served, because they cannot sign
  in). Remove `AVATAR_DIR/<user id without dashes>` by hand if it must go.
- Only the local file storage is supported (like attachments today).
- Restore the database and the `avatars` volume from the same moment: files are repaired from staged
  changes, not by rescanning every picture against the log.
