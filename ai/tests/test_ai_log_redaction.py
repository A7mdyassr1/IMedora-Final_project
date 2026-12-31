"""No AI log line carries a search value, a data token or a backend query string - whatever the entry point and
log level (httpx logs every request URL, query values included, at INFO)."""
import logging

import pytest

from ai.tests.test_backend_data_provider import TOKEN, provider

SEARCH = "SECRET-SEARCH-VALUE-1234"


@pytest.mark.parametrize("level", [logging.DEBUG, logging.INFO])
def test_backend_callbacks_never_log_query_values(caplog, level):
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.NOTSET)  # as when ai.service.__main__ did not configure logging
    p, fake = provider()
    with caplog.at_level(level):
        p.search_devices(SEARCH)
        p.get_devices_by_department(SEARCH)
    assert any(SEARCH in str(r.url) for r in fake.requests)  # the value was really sent ...
    assert SEARCH not in caplog.text and TOKEN not in caplog.text  # ... and never logged
    assert "backend data call" in caplog.text and "params=" in caplog.text  # metadata stays


def test_httpx_request_lines_keep_method_path_and_status(caplog):
    p, _ = provider()
    with caplog.at_level(logging.DEBUG, logger="httpx"):
        p.search_devices(SEARCH)
    lines = [r.getMessage() for r in caplog.records if r.name == "httpx"]
    assert lines and all(SEARCH not in line and "?" not in line.split('"')[0] for line in lines)
    assert any("/api/v1/" in line and "200" in line for line in lines)


@pytest.mark.parametrize("raw, clean", [
    ("GET http://b:8000/api/v1/devices?q=secret&page=1 done", "GET http://b:8000/api/v1/devices?[query removed] done"),
    ("no url? fine", "no url? fine"),
    ("https://x.y/p?token=abc#frag", "https://x.y/p?[query removed]#frag"),
])
def test_query_strings_are_removed_from_text(raw, clean):
    from ai.security.log_redaction import redact_query
    assert redact_query(raw) == clean


def test_redactor_handles_dict_args_and_installs_once():
    import httpx
    from ai.security.log_redaction import QueryStringRedactor, install_log_redaction
    install_log_redaction()
    install_log_redaction()
    assert sum(isinstance(f, QueryStringRedactor) for f in logging.getLogger("httpx").filters) == 1
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, "%(u)s", None, None)
    record.args = {"u": httpx.URL("http://b/api?q=secret")}
    QueryStringRedactor().filter(record)
    assert record.getMessage() == "http://b/api"
