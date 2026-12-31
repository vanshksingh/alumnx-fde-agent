import React from 'react';

const INLINE_TOKEN_RE =
  /(\[[^\]]+\]\(https?:\/\/[^\s)]+\)|\*\*[^*]+\*\*|`[^`]+`|https?:\/\/[^\s<>()]+|\b(?:alumnx\.com(?:\/[^\s.,;!?)]*)?|linkedin\.com\/in\/[^\s.,;!?)]*)|[a-zA-Z0-9._%+-]+@alumnx\.com\b)/g;

function renderInline(text: string): React.ReactNode[] {
  const parts = text.split(INLINE_TOKEN_RE);
  return parts.map((part, idx) => {
    if (!part) return null;

    // Markdown link [label](https://...)
    const mdLink = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
    if (mdLink) {
      return (
        <a
          key={idx}
          href={mdLink[2]}
          target="_blank"
          rel="noopener noreferrer"
          className="text-emerald-700 dark:text-emerald-400 underline hover:text-emerald-900 dark:hover:text-emerald-300 break-all"
        >
          {mdLink[1]}
        </a>
      );
    }

    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-900 dark:text-slate-100">
          {part.slice(2, -2)}
        </strong>
      );
    }

    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-slate-100 dark:bg-[#111b21] px-1 py-0.5 font-mono text-[12px] text-slate-800 dark:text-emerald-300"
        >
          {part.slice(1, -1)}
        </code>
      );
    }

    // Full URLs (strip trailing sentence punctuation like '.' or ',')
    if (/^https?:\/\//.test(part)) {
      const m = part.match(/^(https?:\/\/.+?)([.,;!?)]*)$/);
      const href = m ? m[1] : part;
      const trail = m ? m[2] : '';
      return (
        <React.Fragment key={idx}>
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-emerald-700 dark:text-emerald-400 underline hover:text-emerald-900 dark:hover:text-emerald-300 break-all"
          >
            {href}
          </a>
          {trail}
        </React.Fragment>
      );
    }

    // Bare Alumnx / LinkedIn URLs from the Knowledge Base
    if (/^(?:alumnx\.com|linkedin\.com\/in\/)/.test(part)) {
      return (
        <a
          key={idx}
          href={`https://${part}`}
          target="_blank"
          rel="noopener noreferrer"
          className="text-emerald-700 dark:text-emerald-400 underline hover:text-emerald-900 dark:hover:text-emerald-300 break-all"
        >
          {part}
        </a>
      );
    }

    // Alumnx email
    if (/^[a-zA-Z0-9._%+-]+@alumnx\.com$/.test(part)) {
      return (
        <a
          key={idx}
          href={`mailto:${part}`}
          className="text-emerald-700 dark:text-emerald-400 underline hover:text-emerald-900 dark:hover:text-emerald-300 break-all"
        >
          {part}
        </a>
      );
    }

    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export const MarkdownText: React.FC<{ content: string }> = ({ content }) => {
  const lines = content.split('\n');
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (keyPrefix: number) => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={`ul-${keyPrefix}`} className="my-1.5 list-disc space-y-1 pl-5">
        {listItems.map((item, i) => (
          <li key={i} className="leading-relaxed">
            {renderInline(item)}
          </li>
        ))}
      </ul>,
    );
    listItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const trimmed = rawLine.trim();
    const bulletMatch = trimmed.match(/^(?:[-•*]|\d+\.)\s+(.+)$/);
    if (bulletMatch) {
      listItems.push(bulletMatch[1]);
      return;
    }
    flushList(idx);
    if (!trimmed) {
      blocks.push(<div key={`sp-${idx}`} className="h-2" />);
    } else if (trimmed.startsWith('### ')) {
      blocks.push(
        <h4 key={`h-${idx}`} className="mt-2 mb-1 font-semibold text-slate-900 dark:text-slate-100">
          {renderInline(trimmed.slice(4))}
        </h4>,
      );
    } else {
      blocks.push(
        <p key={`p-${idx}`} className="leading-relaxed">
          {renderInline(trimmed)}
        </p>,
      );
    }
  });
  flushList(lines.length);

  return <div className="text-[14px] text-slate-800 dark:text-[#e9edef] space-y-1">{blocks}</div>;
};
