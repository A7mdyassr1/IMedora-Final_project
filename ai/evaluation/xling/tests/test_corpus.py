"""Corpus hash enforcement and the preflight every evaluation command goes through."""
import socket

import pytest

from ai.evaluation.xling import corpus as corpus_module
from ai.evaluation.xling.constants import CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT, CORPUS_PATH, CORPUS_SHA256
from ai.evaluation.xling.corpus import CorpusInfo, CorpusIntegrityError, load_frozen_corpus, verify_corpus_hash
from ai.evaluation.xling.network import NetworkAccessBlocked
from ai.evaluation.xling.preflight import evaluation_command


def test_approved_hash_is_frozen():
    assert CORPUS_SHA256 == "e03f461a9d40b7fef750755f4fec9b9adb2e03d18b570278a47d39d688db6ad9"
    assert CORPUS_PATH.as_posix().endswith("ai/data/processed/chunks.json")


def test_real_corpus_verifies(corpus):
    assert verify_corpus_hash() == CORPUS_SHA256
    assert corpus.sha256 == CORPUS_SHA256
    assert (corpus.chunk_count, corpus.document_count) == (CORPUS_CHUNK_COUNT, CORPUS_DOCUMENT_COUNT)
    assert corpus.has_page("manuals-lifepak-lifepak-20e", 128)
    assert not corpus.has_page("manuals-lifepak-lifepak-20e", 10_000)


@pytest.fixture
def tampered(tmp_path):
    data = bytearray(CORPUS_PATH.read_bytes())
    data[100] = ord("X") if data[100] != ord("X") else ord("Y")
    path = tmp_path / "chunks.json"
    path.write_bytes(bytes(data))
    return path


def test_one_changed_byte_is_refused(tampered):
    with pytest.raises(CorpusIntegrityError, match="hash mismatch"):
        verify_corpus_hash(tampered)
    with pytest.raises(CorpusIntegrityError, match="hash mismatch"):
        load_frozen_corpus(tampered)


def test_newline_conversion_is_refused(tmp_path):
    path = tmp_path / "chunks.json"
    path.write_bytes(CORPUS_PATH.read_bytes() + b"\r\n")
    with pytest.raises(CorpusIntegrityError):
        load_frozen_corpus(path)


def test_identical_copy_elsewhere_is_accepted(tmp_path):
    path = tmp_path / "chunks.json"
    path.write_bytes(CORPUS_PATH.read_bytes())
    assert load_frozen_corpus(path).sha256 == CORPUS_SHA256


def test_missing_corpus_is_refused(tmp_path):
    with pytest.raises(CorpusIntegrityError, match="not found"):
        load_frozen_corpus(tmp_path / "absent.json")


def test_expected_hash_cannot_be_overridden():
    for func in (verify_corpus_hash, load_frozen_corpus):
        assert list(func.__code__.co_varnames[: func.__code__.co_argcount]) == ["path"]


def test_corpus_info_cannot_be_forged():
    with pytest.raises(CorpusIntegrityError):
        CorpusInfo(path=CORPUS_PATH, sha256=CORPUS_SHA256, size_bytes=1, chunk_count=1, document_count=1,
                   pages_by_document={})


def test_corpus_file_opened_read_only(monkeypatch):
    modes = []
    real_open = open

    def spy(file, mode="r", *args, **kwargs):
        modes.append(mode)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(corpus_module, "open", spy, raising=False)
    load_frozen_corpus()
    assert modes == ["rb"]


def test_evaluation_command_stops_before_body_on_mismatch(tampered):
    ran = []

    @evaluation_command
    def command(corpus):
        ran.append(corpus)
        return 0

    with pytest.raises(CorpusIntegrityError):
        command(corpus_path=tampered)
    assert ran == []


def test_evaluation_command_runs_with_verified_corpus_and_network_off():
    @evaluation_command
    def command(corpus):
        assert corpus.sha256 == CORPUS_SHA256
        with pytest.raises(NetworkAccessBlocked):
            socket.getaddrinfo("huggingface.co", 443)
        return "done"

    assert command() == "done"
    assert command.__evaluation_command__ is True
