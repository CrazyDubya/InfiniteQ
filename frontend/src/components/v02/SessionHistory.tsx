/**
 * Session History - lists past sessions so the user can resume or delete one.
 *
 * Sessions persist on the server (file/Redis storage), so this is reachable
 * any time, not just within the 24h local "resume" banner's window.
 */
import { useEffect, useState, type FC } from 'react';
import { apiService } from '../../services/api';
import type { SessionSummary } from '../../types';
import { triggerDownload } from '../../utils/download';

interface SessionHistoryProps {
  onResume: (sessionId: string) => void;
  busy: boolean;
}

function formatRelativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return iso;

  const diffMs = Date.now() - then;
  const minutes = Math.round(diffMs / 60_000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(iso).toLocaleDateString();
}

export const SessionHistory: FC<SessionHistoryProps> = ({ onResume, busy }) => {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [loadState, setLoadState] = useState<'loading' | 'loaded' | 'error'>('loading');
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [exportingId, setExportingId] = useState<string | null>(null);

  const load = async () => {
    try {
      const response = await apiService.listSessions();
      setSessions(response.sessions);
      setLoadState('loaded');
    } catch (err) {
      console.error('Failed to list sessions:', err);
      setLoadState('error');
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleDelete = async (sessionId: string, title: string) => {
    if (!window.confirm(`Delete "${title}"? This can't be undone.`)) return;

    setDeletingId(sessionId);
    try {
      await apiService.deleteSession(sessionId);
      setSessions((prev) => prev.filter((s) => s.session_id !== sessionId));
    } catch (err) {
      console.error('Failed to delete session:', err);
      window.alert('Failed to delete that session. Please try again.');
    } finally {
      setDeletingId(null);
    }
  };

  // A completed session already has its final plan; the interview won't
  // accept more answers for it (the backend rejects answers once
  // completed), so offer the export it produced instead of "resuming".
  const handleExport = async (sessionId: string) => {
    setExportingId(sessionId);
    try {
      const { blob, filename } = await apiService.exportSession(sessionId, { format: 'zip' });
      triggerDownload(blob, filename);
    } catch (err) {
      console.error('Failed to export session:', err);
      window.alert('Failed to export that session. Please try again.');
    } finally {
      setExportingId(null);
    }
  };

  // Nothing to show yet, and no point alarming a first-time user with an
  // error banner for a feature they haven't touched.
  if (loadState === 'loading' || loadState === 'error' || sessions.length === 0) {
    return null;
  }

  return (
    <div className="session-history">
      <h3>Previous Sessions</h3>
      <ul className="session-history-list">
        {sessions.map((session) => (
          <li key={session.session_id} className="session-history-item">
            <div className="session-history-info">
              <span className="session-history-title">{session.title}</span>
              <span className="session-history-meta">
                {session.completed ? '✓ Completed' : `${session.thread_count} thread(s)`} ·{' '}
                {formatRelativeTime(session.updated_at)}
              </span>
            </div>
            <div className="session-history-actions">
              {session.completed ? (
                <button
                  className="session-history-resume"
                  onClick={() => handleExport(session.session_id)}
                  disabled={busy || exportingId === session.session_id}
                >
                  {exportingId === session.session_id ? 'Exporting…' : 'Download'}
                </button>
              ) : (
                <button
                  className="session-history-resume"
                  onClick={() => onResume(session.session_id)}
                  disabled={busy || deletingId === session.session_id}
                >
                  Resume
                </button>
              )}
              <button
                className="session-history-delete"
                onClick={() => handleDelete(session.session_id, session.title)}
                disabled={busy || deletingId === session.session_id}
                aria-label={`Delete session: ${session.title}`}
              >
                {deletingId === session.session_id ? '…' : '✕'}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
};
