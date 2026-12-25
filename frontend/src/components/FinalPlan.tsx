/**
 * Final plan display component
 */
import { useState, type FC } from 'react';
import { apiService } from '../services/api';
import type { ViewProfile } from '../types';
import { renderMarkdown } from '../utils/markdown';
import { triggerDownload } from '../utils/download';

interface FinalPlanProps {
  sessionId: string;
  jsonPlan: any;
  markdownBrief: string;
  viewProfile: ViewProfile;
  onStartNew: () => void;
}

export const FinalPlan: FC<FinalPlanProps> = ({
  sessionId,
  jsonPlan,
  markdownBrief,
  viewProfile,
  onStartNew,
}) => {
  const [view, setView] = useState<'markdown' | 'json'>('markdown');
  const [copied, setCopied] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const handleCopy = async () => {
    const content = view === 'markdown' ? markdownBrief : JSON.stringify(jsonPlan, null, 2);
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      console.error('Failed to copy:', err);
    }
  };

  const handleDownload = () => {
    const content = view === 'markdown' ? markdownBrief : JSON.stringify(jsonPlan, null, 2);
    const filename = view === 'markdown' ? 'project-plan.md' : 'project-plan.json';
    triggerDownload(new Blob([content], { type: 'text/plain' }), filename);
  };

  const handleExportBundle = async () => {
    setExporting(true);
    setExportError(null);
    try {
      const { blob, filename } = await apiService.exportSession(sessionId, {
        format: 'zip',
        viewProfile,
      });
      triggerDownload(blob, filename);
    } catch (err: any) {
      console.error('Failed to export session bundle:', err);
      setExportError(
        err?.message || err?.response?.data?.detail || 'Failed to export. Please try again.'
      );
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="final-plan">
      <div className="final-plan-header">
        <h2>Your Project Plan is Ready!</h2>
        <p className="subtitle">
          Copy this plan and paste it into Cursor, ClaudeCode, or any AI coding assistant.
        </p>
      </div>

      <div className="view-controls">
        <button
          className={`view-button ${view === 'markdown' ? 'active' : ''}`}
          onClick={() => setView('markdown')}
        >
          Markdown Brief
        </button>
        <button
          className={`view-button ${view === 'json' ? 'active' : ''}`}
          onClick={() => setView('json')}
        >
          JSON Plan
        </button>
      </div>

      <div className="plan-content">
        {view === 'markdown' ? (
          <div
            className="markdown-body"
            // Sanitized in renderMarkdown() before this ever reaches the DOM.
            dangerouslySetInnerHTML={{ __html: renderMarkdown(markdownBrief) }}
          />
        ) : (
          <pre className="plan-text">{JSON.stringify(jsonPlan, null, 2)}</pre>
        )}
      </div>

      {exportError && (
        <div className="error-banner" role="alert">
          <span>{exportError}</span>
          <button onClick={() => setExportError(null)} aria-label="Dismiss error">
            X
          </button>
        </div>
      )}

      <div className="plan-actions">
        <button className="copy-button" onClick={handleCopy}>
          {copied ? '✓ Copied!' : 'Copy to Clipboard'}
        </button>
        <button className="download-button" onClick={handleDownload}>
          Download {view === 'markdown' ? 'Markdown' : 'JSON'}
        </button>
        <button className="export-button" onClick={handleExportBundle} disabled={exporting}>
          {exporting ? 'Exporting…' : 'Export Full Bundle (.zip)'}
        </button>
        <button className="new-session-button" onClick={onStartNew}>
          Start New Planning Session
        </button>
      </div>
    </div>
  );
};

