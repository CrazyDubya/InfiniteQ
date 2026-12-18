"""
Export a session as Markdown, JSON or a zip holding both.

Exports are built from stored session state only, so they cost no model calls
and work for sessions that were never finished. Plan chunks are filtered by the
requested view profile, the same way /finish filters them.
"""
import io
import json
import re
import zipfile
from datetime import datetime, timezone
from typing import Any, Callable, List

from app.models.schema import SessionData, ViewProfile


def _label(key: str) -> str:
    return key.replace("_", " ").strip().capitalize()


def _is_empty(value: Any) -> bool:
    return value in (None, "", [], {}) or (isinstance(value, (int, float)) and value == 0
                                            and not isinstance(value, bool))


def _render_value(value: Any, depth: int, lines: List[str]) -> None:
    """Render nested plan data as indented Markdown bullets, skipping empties."""
    indent = "  " * depth
    if isinstance(value, dict):
        for key, item in value.items():
            if _is_empty(item):
                continue
            if isinstance(item, (dict, list)):
                lines.append(f"{indent}- **{_label(key)}:**")
                _render_value(item, depth + 1, lines)
            else:
                lines.append(f"{indent}- **{_label(key)}:** {item}")
    elif isinstance(value, list):
        for item in value:
            if _is_empty(item):
                continue
            if isinstance(item, dict):
                title_key = next((k for k in ("name", "title", "description") if item.get(k)), None)
                rest = {k: v for k, v in item.items() if k != title_key}
                if title_key:
                    lines.append(f"{indent}- {item[title_key]}")
                    _render_value(rest, depth + 1, lines)
                else:
                    _render_value(rest, depth, lines)
            else:
                lines.append(f"{indent}- {item}")
    elif not _is_empty(value):
        lines.append(f"{indent}- {value}")


def _qa_lines(qa_history, lines: List[str]) -> None:
    for number, pair in enumerate(qa_history, start=1):
        question = pair.question
        answer = pair.answer
        chosen = next((o.text for o in question.options if o.id == answer.choice_id), answer.choice_id)
        lines.append(f"{number}. **{question.text}** _({question.coverage_key})_")
        lines.append(f"   - Answer: {chosen}")
        if answer.free_text:
            lines.append(f"   - Note: {answer.free_text}")


def filtered_chunks(session: SessionData, view: ViewProfile,
                    chunk_filter: Callable[[list, ViewProfile], list]) -> list:
    return chunk_filter(session.plan_chunks, view)


def to_json(session: SessionData, view: ViewProfile,
            chunk_filter: Callable[[list, ViewProfile], list]) -> str:
    data = session.model_dump(mode="json")
    data["plan_chunks"] = [c.model_dump(mode="json") for c in filtered_chunks(session, view, chunk_filter)]
    data["export"] = {
        "format_version": 1,
        "view_profile": view.value,
        "exported_at": datetime.now(timezone.utc).isoformat(),
    }
    return json.dumps(data, indent=2, ensure_ascii=False)


def to_markdown(session: SessionData, view: ViewProfile,
                chunk_filter: Callable[[list, ViewProfile], list]) -> str:
    brief = session.idea_brief
    lines: List[str] = [
        f"# Plan export: {brief.normalized_summary or brief.raw_input[:80]}",
        "",
        f"- Session: `{session.session_id}`",
        f"- Mode: {session.mode.value}",
        f"- Status: {'completed' if session.completed else 'in progress'}",
        f"- Updated: {session.updated_at}",
        f"- View: {view.value}",
        "",
        "## Idea",
        "",
        brief.raw_input,
        "",
        "## Coverage",
        "",
        "| Dimension | Score |",
        "|---|---|",
    ]
    for key, score in session.coverage.model_dump().items():
        lines.append(f"| {_label(key)} | {score:.0f} |")

    plan_lines: List[str] = []
    _render_value(session.plan_state.model_dump(mode="json"), 0, plan_lines)
    lines += ["", "## Plan", ""] + (plan_lines or ["_Nothing recorded yet._"])

    chunks = filtered_chunks(session, view, chunk_filter)
    if chunks:
        lines += ["", "## Plan sections", ""]
        for chunk in chunks:
            lines += [f"### {_label(chunk.type)} ({chunk.id})", "", chunk.content, ""]

    threads = sorted(session.threads.values(), key=lambda t: t.created_at)
    if threads:
        lines += ["", "## Interview"]
        for thread in threads:
            lines += ["", f"### {thread.title}", ""]
            if thread.qa_history:
                _qa_lines(thread.qa_history, lines)
            else:
                lines.append("_No answers yet._")
            if thread.notes:
                lines += ["", "Notes:"]
                lines += [f"- {note.distilled or note.raw}" for note in thread.notes]
    elif session.qa_history:
        lines += ["", "## Interview", ""]
        _qa_lines(session.qa_history, lines)

    return "\n".join(lines).rstrip() + "\n"


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:40] or "plan"


def export_basename(session: SessionData) -> str:
    brief = session.idea_brief
    return f"infiniteq-{_slug(brief.normalized_summary or brief.raw_input)}-{session.session_id[:8]}"


def to_zip(session: SessionData, view: ViewProfile,
           chunk_filter: Callable[[list, ViewProfile], list]) -> bytes:
    buffer = io.BytesIO()
    base = export_basename(session)
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{base}/plan.md", to_markdown(session, view, chunk_filter))
        archive.writestr(f"{base}/session.json", to_json(session, view, chunk_filter))
    return buffer.getvalue()
