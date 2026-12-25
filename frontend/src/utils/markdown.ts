/**
 * Markdown rendering for the final plan brief.
 *
 * The brief is LLM-generated text that may echo user-supplied idea/reflection
 * text verbatim, so it's untrusted: sanitize the rendered HTML before it ever
 * reaches dangerouslySetInnerHTML.
 */
import { marked } from 'marked';
import DOMPurify from 'dompurify';

marked.setOptions({
  gfm: true,
  breaks: false,
});

/** Parse markdown to sanitized HTML, safe to pass to dangerouslySetInnerHTML. */
export function renderMarkdown(markdown: string): string {
  const rawHtml = marked.parse(markdown, { async: false }) as string;
  return DOMPurify.sanitize(rawHtml, {
    // No inline event handlers, no <script>/<style>, no javascript: URLs -
    // DOMPurify's defaults already cover this; ALLOW_DATA_ATTR stays off.
    ALLOW_DATA_ATTR: false,
  });
}
