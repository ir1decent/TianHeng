from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


_APP_DIR = (
    Path(__file__).resolve().parents[1]
    / "harness_generator"
    / "src"
    / "langchain_agent"
)
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

import main as web_main
from protocol_knowledge.store import ProtocolStore


@pytest.fixture
def client(tmp_path: Path):
    store = ProtocolStore(sqlite_path=tmp_path / "protocol.db", storage_dir=tmp_path / "docs")
    store.init_schema()
    original = getattr(web_main.app.state, "protocol_store", None)
    web_main.app.state.protocol_store = store
    try:
        yield TestClient(web_main.app)
    finally:
        web_main.app.state.protocol_store = original


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def test_protocol_document_parse_search_extract_and_task_package(client: TestClient):
    project_resp = client.post(
        "/api/protocol/projects",
        json={"name": "Payment Protocol", "protocol_type": "payment", "current_version": "v1"},
    )
    assert project_resp.status_code == 200
    project_id = project_resp.json()["project_id"]

    body = (
        "1. Handshake\n"
        "state idle -> auth when login request received.\n"
        "2. Field Definitions\n"
        "field: msg_type type uint8 length 1\n"
        "field: payload_len type uint16 length 2\n"
        "CRC checksum covers header and payload.\n"
        "error 1001 invalid payload length.\n"
    )
    upload_resp = client.post(
        f"/api/protocol/projects/{project_id}/documents",
        json={"filename": "spec.txt", "content_base64": _b64(body), "source": "unit-test"},
    )
    assert upload_resp.status_code == 200
    document_id = upload_resp.json()["document_id"]

    parse_resp = client.post(f"/api/protocol/documents/{document_id}/parse")
    assert parse_resp.status_code == 200
    parsed = parse_resp.json()
    assert parsed["import_status"] == "parsed"
    assert parsed["quality_summary"]["section_count"] >= 1
    assert parsed["quality_summary"]["chunk_count"] >= 1

    search_resp = client.get(f"/api/protocol/projects/{project_id}/chunks/search", params={"q": "payload_len"})
    assert search_resp.status_code == 200
    search_data = search_resp.json()
    assert search_data["total"] >= 1
    assert search_data["results"][0]["source_pointer"]["document_id"] == document_id

    grammar_resp = client.post(f"/api/protocol/projects/{project_id}/extract/grammar")
    assert grammar_resp.status_code == 200
    grammar = grammar_resp.json()
    assert grammar["kind"] == "grammar"
    assert grammar["output"]["fields"]
    assert grammar["output"]["evidence_refs"]

    fsm_resp = client.post(f"/api/protocol/projects/{project_id}/extract/fsm")
    assert fsm_resp.status_code == 200
    fsm = fsm_resp.json()
    assert fsm["kind"] == "fsm"
    assert "idle" in [s.lower() for s in fsm["output"]["states"]]

    package_resp = client.post(
        f"/api/protocol/projects/{project_id}/task-package",
        json={"instruction": "extract grammar for payload_len and check resource usage"},
    )
    assert package_resp.status_code == 200
    package = package_resp.json()
    assert package["intent"] == "extract_protocol_grammar"
    assert package["context_refs"]
    assert "resource_exhaustion" in package["risk_flags"]


def test_protocol_duplicate_upload_is_marked(client: TestClient):
    project = client.post("/api/protocol/projects", json={"name": "Dup"}).json()
    payload = {"filename": "a.txt", "content_base64": _b64("field: id type uint8")}
    first = client.post(f"/api/protocol/projects/{project['project_id']}/documents", json=payload).json()
    second = client.post(f"/api/protocol/projects/{project['project_id']}/documents", json=payload).json()
    assert first["import_status"] == "pending"
    assert second["import_status"] == "duplicate"
    assert second["duplicate_of"] == first["document_id"]
