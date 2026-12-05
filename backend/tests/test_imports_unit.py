"""B12 data import, without a database: reading files safely, values, the preview store, limits."""
import io
import json
import os
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone

import pytest
from openpyxl import Workbook

from app.core.config import Settings
from app.core.enums import DeviceStatus
from app.services.imports import IMPORTERS, ImportKind
from app.services.imports import fields as F
from app.services.imports.base import RowPlan, mark_duplicates, match_name
from app.services.imports.store import PreviewStore
from app.services.imports.templates import template
from app.utils.tabular import FORMULA_MESSAGE, MAX_COLUMNS, TabularError, column_key, read_table


def xlsx(rows, sheets=None):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    for name in sheets or []:
        wb.create_sheet(name).append(["ignored"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---- reading ------------------------------------------------------------------------------------------------
def test_csv_comma_semicolon_tab_and_byte_order_mark():
    for sep in (",", ";", "\t"):
        t = read_table(f"﻿Device Code{sep}Name\nA-1{sep}  Vent  \n{sep}\nB-2{sep}\n".encode(), 10)
        assert t.format == "csv" and t.columns == ["device_code", "name"]
        assert [(r.number, r.values) for r in t.rows] == [(2, {"device_code": "A-1", "name": "Vent"}),
                                                          (4, {"device_code": "B-2", "name": None})]


def test_whitespace_only_cells_are_empty():
    t = read_table(b"Device Code,Name\nA,   \n", 10)
    assert t.rows[0].values == {"device_code": "A", "name": None}


def test_header_names_are_normalised():
    assert column_key("  Device-Code ") == column_key("DEVICE CODE") == column_key("device_code") == "device_code"


@pytest.mark.parametrize("content, fragment", [
    (b"", "empty"),
    (b"Device Code\n", "no data rows"),
    (b"Code,Code\nA,B\n", "more than once"),
    (b"Code,,Name\nA,B,C\n", "needs a name"),
    (b'Code\n"unterminated\n', "malformed"),
    ("Code\nكود\n".encode("cp1256"), "UTF-8"),
    ((",".join(f"c{i}" for i in range(MAX_COLUMNS + 1)) + "\n" + "x\n").encode(), "columns"),
])
def test_malformed_files(content, fragment):
    with pytest.raises(TabularError) as e:
        read_table(content, 10)
    assert fragment in e.value.message and not e.value.unsupported


def test_row_limit():
    with pytest.raises(TabularError, match="more than 3 data rows"):
        read_table(b"Code\n" + b"A\n" * 4, 3)
    assert len(read_table(b"Code\n" + b"A\n" * 3, 3).rows) == 3


def test_values_in_unnamed_columns_are_flagged():
    t = read_table(b"Code\nA,surprise\n", 10)
    assert t.rows[0].issues == {"_row": "The row has values in columns without a name."}


@pytest.mark.parametrize("content", [
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64,            # .xls / encrypted Office
    b"\x89PNG\r\n\x1a\n\0\0",                                       # binary
])
def test_unsupported_formats(content):
    with pytest.raises(TabularError) as e:
        read_table(content, 10)
    assert e.value.unsupported


def test_xlsx_values_dates_numbers_and_formulas():
    content = xlsx([["Device Code", "Serial", "Installed", "Note"],
                    [12, 3.0, datetime(2024, 1, 2), " hi "],
                    [None, None, None, None],
                    ["B", 2.5, date(2025, 5, 6), "=A2&B2"]], sheets=["Second"])
    t = read_table(content, 10)
    assert t.format == "xlsx"
    assert [(r.number, r.values, r.issues) for r in t.rows] == [
        (2, {"device_code": "12", "serial": "3", "installed": "2024-01-02T00:00:00", "note": "hi"}, {}),
        (4, {"device_code": "B", "serial": "2.5", "installed": "2025-05-06T00:00:00", "note": None},
         {"note": FORMULA_MESSAGE}),
    ]


def _zip(entries, *, compress=zipfile.ZIP_DEFLATED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compress) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return out.getvalue()


def test_zip_that_is_not_a_workbook_or_has_macros():
    with pytest.raises(TabularError) as e:
        read_table(_zip({"word/document.xml": "<x/>"}), 10)
    assert e.value.unsupported
    with pytest.raises(TabularError, match="Macro"):
        read_table(_zip({"xl/workbook.xml": "<x/>", "xl/vbaProject.bin": "x"}), 10)


def test_zip_bomb_is_refused_before_decompression():
    with pytest.raises(TabularError, match="compressed suspiciously well"):
        read_table(_zip({"xl/workbook.xml": "<x/>", "xl/worksheets/sheet1.xml": "0" * (20 * 1024 * 1024)}), 10)


def test_encrypted_zip_entry_is_refused():
    content = bytearray(_zip({"xl/workbook.xml": "<x/>"}, compress=zipfile.ZIP_STORED))
    content[6] |= 0x1                                                # local header flag
    central = content.rfind(b"PK\x01\x02")
    content[central + 8] |= 0x1                                      # central directory flag
    with pytest.raises(TabularError, match="Encrypted"):
        read_table(bytes(content), 10)


def test_xml_entity_expansion_is_refused():
    good = xlsx([["Code"], ["A"]])
    with zipfile.ZipFile(io.BytesIO(good)) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    bomb = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
            b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">'
            b'<c r="A1" t="inlineStr"><is><t>&lol2;</t></is></c></row></sheetData></worksheet>')
    parts["xl/worksheets/sheet1.xml"] = bomb
    with pytest.raises(TabularError, match="not a valid Excel workbook"):
        read_table(_zip(parts), 10)


def test_a_sheet_claiming_thousands_of_columns_stays_cheap():
    wb = Workbook()
    ws = wb.active
    ws.append(["Code"])
    ws.append(["A"])
    ws.cell(row=2, column=16000, value="far away")
    out = io.BytesIO()
    wb.save(out)
    t = read_table(out.getvalue(), 10)
    assert t.rows[0].values == {"code": "A"}


# ---- values ------------------------------------------------------------------------------------------------
def test_dates():
    assert F.a_date("2024-03-10") == F.a_date("2024-03-10T00:00:00") == date(2024, 3, 10)
    for bad in ("10/03/2024", "2024-02-30", "1899-12-31", "3000-01-01", "2024-03-10T10:00:00"):
        with pytest.raises(F.CellError):
            F.a_date(bad)
    assert F.a_date(None) is None


def test_datetimes_use_the_local_zone_without_an_offset():
    cairo = timezone(timedelta(hours=2))
    assert F.a_datetime("2025-06-01", cairo) == datetime(2025, 6, 1, tzinfo=cairo)
    assert F.a_datetime("2025-06-01 10:30", cairo) == datetime(2025, 6, 1, 8, 30, tzinfo=timezone.utc)
    assert F.a_datetime("2025-06-01T10:30:00+00:00", cairo) == datetime(2025, 6, 1, 10, 30, tzinfo=timezone.utc)
    for bad in ("June 1", "2025-13-01", "0001-01-01 00:00"):
        with pytest.raises(F.CellError):
            F.a_datetime(bad, cairo)


def test_choices_emails_and_text():
    assert F.choice("Under maintenance", DeviceStatus) is DeviceStatus.UNDER_MAINTENANCE
    assert F.choice("OUT-OF-SERVICE", DeviceStatus) is DeviceStatus.OUT_OF_SERVICE
    with pytest.raises(F.CellError, match="active"):
        F.choice("broken", DeviceStatus)
    assert F.email(" Tech@X.Example ") == "tech@x.example"
    with pytest.raises(F.CellError):
        F.email("not-an-email")
    assert F.text("  ", 5) is None and F.text(" ab ", 5) == "ab"
    with pytest.raises(F.CellError, match="At most 5"):
        F.text("abcdef", 5)


def test_name_matching_prefers_exact_and_refuses_ambiguity():
    class N:
        def __init__(self, name):
            self.name = name

    acme, ACME = N("Acme"), N("ACME")
    assert match_name([acme], "acme") == (acme, False)
    assert match_name([acme, ACME], "ACME") == (ACME, False)
    assert match_name([acme, ACME], "aCmE") == (None, True)
    assert match_name([], "x") == (None, False)


def test_repeated_keys_reject_every_repeat():
    plans = {r: RowPlan(r) for r in (2, 3, 4)}
    mark_duplicates(plans, {2: "a", 3: "b", 4: "a"}, "device_code", "device code")
    assert [p.row for p in plans.values() if p.errors] == [2, 4]
    assert "row 4" in plans[2].errors[0]["message"]


# ---- preview store -------------------------------------------------------------------------------------------
_OWNER_RIGHTS, _LOCAL_SYSTEM, _ADMINISTRATORS = "S-1-3-4", "S-1-5-18", "S-1-5-32-544"


def _windows_security(path):
    """(owner SID, default owner SID of this process, DACL protected?, [(ACE type, ACE flags, SID)]) of
    `path`, read with the Win32 security API through ctypes (standard library only). SIDs are strings
    such as 'S-1-5-21-...', so nothing depends on account names or the Windows display language."""
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    PVOID = ctypes.c_void_p

    get_info = advapi32.GetNamedSecurityInfoW
    get_info.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(PVOID), ctypes.POINTER(PVOID),
                         ctypes.POINTER(PVOID), ctypes.POINTER(PVOID), ctypes.POINTER(PVOID)]
    get_info.restype = wintypes.DWORD
    get_control = advapi32.GetSecurityDescriptorControl
    get_control.argtypes = [PVOID, ctypes.POINTER(wintypes.WORD), ctypes.POINTER(wintypes.DWORD)]
    get_control.restype = wintypes.BOOL
    get_ace = advapi32.GetAce
    get_ace.argtypes = [PVOID, wintypes.DWORD, ctypes.POINTER(PVOID)]
    get_ace.restype = wintypes.BOOL
    sid_to_text = advapi32.ConvertSidToStringSidW
    sid_to_text.argtypes = [PVOID, ctypes.POINTER(wintypes.LPWSTR)]
    sid_to_text.restype = wintypes.BOOL
    open_token = advapi32.OpenProcessToken
    open_token.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    open_token.restype = wintypes.BOOL
    token_info = advapi32.GetTokenInformation
    token_info.argtypes = [wintypes.HANDLE, ctypes.c_int, PVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    token_info.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [PVOID]
    kernel32.LocalFree.restype = PVOID

    class ACL(ctypes.Structure):
        _fields_ = [("AclRevision", ctypes.c_ubyte), ("Sbz1", ctypes.c_ubyte), ("AclSize", wintypes.WORD),
                    ("AceCount", wintypes.WORD), ("Sbz2", wintypes.WORD)]

    class ACE_HEADER(ctypes.Structure):
        _fields_ = [("AceType", ctypes.c_ubyte), ("AceFlags", ctypes.c_ubyte), ("AceSize", wintypes.WORD)]

    def fail(what):
        raise AssertionError(f"{what} failed for {path}: Windows error {ctypes.get_last_error()}")

    def sid_text(psid):
        text = wintypes.LPWSTR()
        if not sid_to_text(psid, ctypes.byref(text)):
            fail("ConvertSidToStringSidW")
        try:
            return text.value
        finally:
            kernel32.LocalFree(ctypes.cast(text, PVOID))   # allocated by ConvertSidToStringSidW

    SE_FILE_OBJECT = 1
    OWNER_SECURITY_INFORMATION, DACL_SECURITY_INFORMATION = 0x1, 0x4
    SE_DACL_PRESENT, SE_DACL_PROTECTED = 0x0004, 0x1000
    TOKEN_QUERY, TOKEN_OWNER_CLASS, ERROR_INSUFFICIENT_BUFFER = 0x0008, 4, 122
    ACE_SID_OFFSET = 8   # ACCESS_ALLOWED_ACE / ACCESS_DENIED_ACE: header (4) + mask (4), then the SID

    owner, dacl, sd = PVOID(), PVOID(), PVOID()
    err = get_info(str(path), SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
                   ctypes.byref(owner), None, ctypes.byref(dacl), None, ctypes.byref(sd))
    if err != 0:
        raise AssertionError(f"GetNamedSecurityInfoW failed for {path}: Windows error {err}")
    try:   # owner and dacl point INTO sd: only sd is freed, once, below
        control, revision = wintypes.WORD(), wintypes.DWORD()
        if not get_control(sd, ctypes.byref(control), ctypes.byref(revision)):
            fail("GetSecurityDescriptorControl")
        assert control.value & SE_DACL_PRESENT and dacl.value, f"{path}: no DACL (everyone has full access)"
        aces = []
        for i in range(ctypes.cast(dacl, ctypes.POINTER(ACL)).contents.AceCount):
            ace = PVOID()
            if not get_ace(dacl, i, ctypes.byref(ace)):
                fail("GetAce")
            header = ctypes.cast(ace, ctypes.POINTER(ACE_HEADER)).contents
            sid = sid_text(ace.value + ACE_SID_OFFSET) if header.AceType in (0, 1) else None
            aces.append((header.AceType, header.AceFlags, sid))
        object_owner = sid_text(owner)
    finally:
        kernel32.LocalFree(sd)   # allocated by GetNamedSecurityInfoW

    token = wintypes.HANDLE()
    if not open_token(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
        fail("OpenProcessToken")
    try:
        size = wintypes.DWORD()
        if not token_info(token, TOKEN_OWNER_CLASS, None, 0, ctypes.byref(size)) \
                and ctypes.get_last_error() != ERROR_INSUFFICIENT_BUFFER:
            fail("GetTokenInformation (size)")
        buffer = ctypes.create_string_buffer(size.value)
        if not token_info(token, TOKEN_OWNER_CLASS, buffer, size, ctypes.byref(size)):
            fail("GetTokenInformation")
        default_owner = sid_text(ctypes.cast(buffer, ctypes.POINTER(PVOID))[0])  # TOKEN_OWNER.Owner, inside buffer
    finally:
        kernel32.CloseHandle(token)
    return object_owner, default_owner, bool(control.value & SE_DACL_PROTECTED), aces


def _assert_owner_only(folder, file) -> None:
    """The preview folder and its files are private to the account that runs the API.

    POSIX: the folder is 0700 and the file 0600.
    Windows: st_mode only reflects the read-only flag, so the real security descriptor is checked.
    os.mkdir(mode=0o700) (Python 3.12.4+, 3.13+; CVE-2024-4030) gives the folder a protected DACL whose
    only entries allow SYSTEM, Administrators and OWNER RIGHTS (S-1-3-4: whoever owns the object), and
    the file created inside inherits them. Required:
    - folder and file are owned by this process's default owner SID (the token's TokenOwner);
    - the folder's DACL exists and is protected (nothing inherited from the parent folder);
    - every entry, on folder and file, is an ALLOW entry (type 0): deny, object or callback entries are
      not what Python writes, so any of them fails the test rather than being reasoned about;
    - every trustee is the owner SID, OWNER RIGHTS, SYSTEM or Administrators - nobody else;
    - every entry of the file is inherited (INHERITED_ACE), so it can only repeat the folder's entries;
    - folder and file each grant the owner something (owner SID or OWNER RIGHTS)."""
    if os.name != "nt":
        assert oct(folder.stat().st_mode & 0o777) == "0o700"
        assert oct(file.stat().st_mode & 0o777) == "0o600"
        return
    INHERITED_ACE = 0x10
    for target, is_folder in ((folder, True), (file, False)):
        owner, default_owner, protected, aces = _windows_security(target)
        assert owner == default_owner, f"{target}: owned by {owner}, expected {default_owner}"
        allowed = {owner, _OWNER_RIGHTS, _LOCAL_SYSTEM, _ADMINISTRATORS}
        assert aces, f"{target}: empty DACL"
        for ace_type, flags, sid in aces:
            assert ace_type == 0, f"{target}: unexpected ACE type {ace_type} ({sid}) in {aces}"
            assert sid in allowed, f"{target}: access granted to {sid}; allowed only {sorted(allowed)}"
            if not is_folder:
                assert flags & INHERITED_ACE, f"{target}: explicit (non-inherited) entry for {sid}"
        assert {owner, _OWNER_RIGHTS} & {sid for _, _, sid in aces}, f"{target}: no entry for the owner"
        if is_folder:
            assert protected, f"{target}: DACL inherits entries from the parent folder"


def test_store_privacy_expiry_replacement_and_cleanup(tmp_path):
    store = PreviewStore(tmp_path / "imports", ttl_minutes=30)
    alice, bob = uuid.uuid4(), uuid.uuid4()
    a = store.save({"owner_id": str(alice), "kind": "devices", "rows": []})
    b = store.save({"owner_id": str(bob), "kind": "devices", "rows": []})
    assert store.get(uuid.UUID(a["id"]), alice)["id"] == a["id"]
    assert store.get(uuid.UUID(a["id"]), bob) is None                      # not the owner
    path = tmp_path / "imports" / f"{uuid.UUID(a['id']).hex}.json"
    _assert_owner_only(tmp_path / "imports", path)    # POSIX 0700 / 0600; Windows: the real DACL
    a2 = store.save({"owner_id": str(alice), "kind": "devices", "rows": []})   # replaces alice's devices preview
    assert store.get(uuid.UUID(a["id"]), alice) is None and store.get(uuid.UUID(b["id"]), bob) is not None
    c = store.save({"owner_id": str(alice), "kind": "catalog", "rows": []})    # another kind: kept side by side
    assert store.get(uuid.UUID(a2["id"]), alice) is not None
    doc = json.loads(path.with_name(f"{uuid.UUID(c['id']).hex}.json").read_text())
    doc["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    path.with_name(f"{uuid.UUID(c['id']).hex}.json").write_text(json.dumps(doc))
    assert store.get(uuid.UUID(c["id"]), alice) is None
    assert not path.with_name(f"{uuid.UUID(c['id']).hex}.json").exists()
    store.delete(uuid.UUID(b["id"]))
    assert store.get(uuid.UUID(b["id"]), bob) is None
    stale_tmp = tmp_path / "imports" / ".preview-crashed"
    stale_tmp.write_text("{")
    os.utime(stale_tmp, (0, 0))
    store.save({"owner_id": str(bob), "kind": "catalog", "rows": []})
    assert not stale_tmp.exists()


def test_store_ids_are_uuids_never_paths(tmp_path):
    store = PreviewStore(tmp_path, ttl_minutes=1)
    with pytest.raises(ValueError):
        store.get("../../etc/passwd", uuid.uuid4())


# ---- templates, settings, size limit ------------------------------------------------------------------------
@pytest.mark.parametrize("kind", list(ImportKind))
def test_templates_read_back_as_the_import_columns(kind):
    content, media, name = template(kind, "xlsx")
    with pytest.raises(TabularError, match="no data rows"):
        read_table(content, 10)                                    # header only: the importer's own columns
    header = template(kind, "csv")[0]
    assert header.startswith(b"\xef\xbb\xbf")
    t = read_table(header + b"\n" + b"x," * (len(IMPORTERS[kind].columns) - 1) + b"x\n", 10)
    assert t.columns == [c.key for c in IMPORTERS[kind].columns]
    assert name.endswith(".xlsx") and media.startswith("application/vnd.openxmlformats")


def test_import_settings_defaults_and_bounds():
    s = Settings(_env_file=None, database_url="postgresql+psycopg2://u:p@h/d", jwt_secret_key="x" * 40)
    assert (s.import_max_mb, s.import_max_rows, s.import_preview_ttl_minutes) == (5, 5000, 30)
    assert s.import_max_bytes == 5 * 1024 * 1024
    for field, bad in (("import_max_mb", 0), ("import_max_rows", 50001), ("import_preview_ttl_minutes", 0)):
        with pytest.raises(Exception):
            Settings(_env_file=None, database_url="postgresql+psycopg2://u:p@h/d", jwt_secret_key="x" * 40,
                     **{field: bad})


def test_oversized_import_upload_is_refused_before_the_body_is_read(client):
    big = str(10 * 1024 * 1024).encode()
    r = client.post("/api/v1/imports/devices/preview", headers={"content-length": big.decode()},
                    content=b"x")
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
