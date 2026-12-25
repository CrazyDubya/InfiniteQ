"""
Tests for session listing (history/resume) and deletion.

GET /sessions and DELETE /session/{id} surface SessionManager methods
(list_sessions, delete_session) that existed with no HTTP route to reach
them - this exercises the routes end to end.
"""
import time

import pytest

from app.services.session_storage import FileStorage

API = "/api/v1"


def _create(client, idea="A tool for tracking something"):
    resp = client.post(f"{API}/session", json={"idea": idea})
    assert resp.status_code == 200, resp.text
    return resp.json()["session_id"]


class TestListSessions:
    def test_empty_when_no_sessions(self, client):
        resp = client.get(f"{API}/sessions")
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"sessions": []}

    def test_lists_created_sessions(self, client):
        id_a = _create(client, "A SaaS tool for dog walkers")
        id_b = _create(client, "A mobile app for plant care reminders")

        resp = client.get(f"{API}/sessions")
        assert resp.status_code == 200, resp.text
        sessions = resp.json()["sessions"]

        ids = {s["session_id"] for s in sessions}
        assert {id_a, id_b} <= ids

        by_id = {s["session_id"]: s for s in sessions}
        assert by_id[id_a]["title"]  # normalized idea, non-empty
        assert by_id[id_a]["mode"] == "kickoff"
        assert by_id[id_a]["completed"] is False
        assert by_id[id_a]["thread_count"] == 1  # the initial kickoff thread

    def test_title_falls_back_to_raw_input_and_truncates(self, client, fake_client):
        """
        If idea normalization produced no summary (or wasn't run), the title
        falls back to the raw idea, truncated for list display.
        """
        long_idea = "A " + "very " * 40 + "long project idea"
        session_id = _create(client, long_idea)

        # The fake client always returns a normalized_summary, so force the
        # fallback path directly against the stored session.
        from app.api.routes import _session_manager
        stored = _session_manager.get_session(session_id)
        stored.idea_brief.normalized_summary = ""
        stored.idea_brief.raw_input = long_idea
        _session_manager.storage.save(session_id, stored)

        resp = client.get(f"{API}/sessions")
        summary = next(s for s in resp.json()["sessions"] if s["session_id"] == session_id)
        assert summary["title"].endswith("…")
        assert len(summary["title"]) == 80

    def test_respects_limit(self, client):
        for i in range(5):
            _create(client, f"Idea number {i}")

        resp = client.get(f"{API}/sessions", params={"limit": 2})
        assert resp.status_code == 200, resp.text
        assert len(resp.json()["sessions"]) == 2

    def test_limit_out_of_range_rejected(self, client):
        assert client.get(f"{API}/sessions", params={"limit": 0}).status_code == 422
        assert client.get(f"{API}/sessions", params={"limit": 201}).status_code == 422

    def test_newest_first_on_file_storage(self, make_client, tmp_path):
        """FileStorage orders list_ids() by mtime descending; verify that
        ordering survives the route end to end."""
        client = make_client(storage=FileStorage(str(tmp_path)))

        first = _create(client, "The first idea created")
        time.sleep(0.01)  # ensure a distinct mtime
        second = _create(client, "The second idea created")

        resp = client.get(f"{API}/sessions")
        ids = [s["session_id"] for s in resp.json()["sessions"]]
        assert ids.index(second) < ids.index(first)


class TestDeleteSession:
    def test_delete_removes_session(self, client):
        session_id = _create(client)

        resp = client.delete(f"{API}/session/{session_id}")
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"deleted": True}

        # Gone from both direct lookup and the listing
        assert client.get(f"{API}/session/{session_id}/status").status_code == 404
        ids = {s["session_id"] for s in client.get(f"{API}/sessions").json()["sessions"]}
        assert session_id not in ids

    def test_delete_unknown_session_404(self, client):
        resp = client.delete(f"{API}/session/does-not-exist")
        assert resp.status_code == 404

    def test_delete_is_idempotent_failure(self, client):
        """Deleting twice 404s the second time rather than raising."""
        session_id = _create(client)
        assert client.delete(f"{API}/session/{session_id}").status_code == 200
        assert client.delete(f"{API}/session/{session_id}").status_code == 404
