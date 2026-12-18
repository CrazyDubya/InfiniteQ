"""Session export endpoint and response compression."""
import io
import json
import zipfile

API = "/api/v1"


def _answer_first_thread(client, session_id, thread_id):
    thread = client.get(f"{API}/session/{session_id}/threads").json()["threads"]
    questions = next(t for t in thread if t["id"] == thread_id).get("pending_questions")
    if not questions:
        created = client.post(f"{API}/session/{session_id}/threads",
                              json={"type": "architecture", "title": "Arch"}).json()
        thread_id, questions = created["thread"]["id"], created["first_questions"]
    payload = {"answers": [{"question_id": q["id"], "choice_id": q["options"][0]["id"],
                            "free_text": "Exported note"} for q in questions]}
    resp = client.post(f"{API}/session/{session_id}/threads/{thread_id}/answer", json=payload)
    assert resp.status_code == 200, resp.text
    return questions


def test_markdown_export_contains_idea_coverage_and_transcript(client, session):
    session_id, thread_id = session
    questions = _answer_first_thread(client, session_id, thread_id)

    resp = client.get(f"{API}/session/{session_id}/export")
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/markdown")
    assert 'attachment; filename="infiniteq-' in resp.headers["content-disposition"]
    assert resp.headers["content-disposition"].endswith('.md"')
    text = resp.text
    assert "building receiverships" in text
    assert "## Coverage" in text and "| Problem |" in text
    assert "## Interview" in text
    assert questions[0]["text"] in text
    assert "Exported note" in text


def test_json_export_round_trips_session_state(client, session):
    session_id, _ = session
    resp = client.get(f"{API}/session/{session_id}/export", params={"format": "json", "view": "investor"})
    assert resp.status_code == 200
    data = json.loads(resp.content)
    assert data["session_id"] == session_id
    assert data["export"]["view_profile"] == "investor"
    assert "plan_state" in data and "threads" in data


def test_zip_export_holds_markdown_and_json(client, session):
    session_id, _ = session
    resp = client.get(f"{API}/session/{session_id}/export", params={"format": "zip"})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(resp.content)) as archive:
        names = archive.namelist()
        assert sorted(n.rsplit("/", 1)[1] for n in names) == ["plan.md", "session.json"]
        md = archive.read(next(n for n in names if n.endswith("plan.md"))).decode()
        assert "# Plan export" in md


def test_export_filters_sealed_chunks_by_view(client, session, make_client):
    from app.api import routes
    from app.models.schema import PlanChunk, Visibility

    session_id, _ = session
    manager = routes._session_manager
    stored = manager.get_session(session_id)
    stored.plan_chunks = [
        PlanChunk(id="c1", type="note", content="Internal pricing floor", visibility=Visibility.INTERNAL_ONLY),
        PlanChunk(id="c2", type="feature", content="Deck friendly summary", visibility=Visibility.DECK_FRIENDLY),
    ]
    manager.storage.save(session_id, stored)

    builder = client.get(f"{API}/session/{session_id}/export").text
    investor = client.get(f"{API}/session/{session_id}/export", params={"view": "investor"}).text
    assert "Internal pricing floor" in builder and "Deck friendly summary" not in builder
    assert "Deck friendly summary" in investor and "Internal pricing floor" not in investor


def test_export_rejects_unknown_session_and_format(client, session):
    session_id, _ = session
    assert client.get(f"{API}/session/nope/export").status_code == 404
    assert client.get(f"{API}/session/{session_id}/export", params={"format": "pdf"}).status_code == 422


def test_large_responses_are_gzipped(client, session):
    session_id, _ = session
    resp = client.get(f"{API}/session/{session_id}/export", params={"format": "json"},
                      headers={"Accept-Encoding": "gzip"})
    assert len(resp.content) > 1024
    assert resp.headers.get("content-encoding") == "gzip"
