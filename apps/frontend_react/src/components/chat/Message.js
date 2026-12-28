import { memo, useRef } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import CopyButton from "./CopyButton";

// "~5 to ~10" must not become struck-through text.
const PLUGINS = [[remarkGfm, { singleTilde: false }]];
const COMPONENTS = {
  a: ({ node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer" />,
  table: ({ node, ...props }) => (
    <div className="gg-table">
      <table {...props} />
    </div>
  ),
};

/**
 * Text pasted from a PDF or Word file has line breaks in the middle of its sentences: join those
 * lines. Empty lines and lists stay.
 */
function joinLines(text) {
  return text
    .trim()
    .split(/\n\s*\n/)
    .map((part) => part.replace(/[^\S\n]*\n(?!\s*(?:[-*•]|\d+[.)])\s)\s*/g, " "))
    .join("\n\n");
}

/**
 * searched: how the question was understood, if not as typed (spelling, or a follow-up made complete).
 * writing: the answer is not finished yet; no copy button, and not printed.
 */
function Message({ role, content, searched, writing = false }) {
  const answer = useRef(null);
  if (role === "user") {
    const question = joinLines(content);
    return (
      <div className="gg-message-row" data-role="user">
        <div className="gg-message gg-question">
          <span className="visually-hidden">You asked: </span>
          {question}
        </div>
        <CopyButton label="Copy question" text={question} />
        {searched && (
          <div className="gg-understood">
            <span>Understood as: {searched}</span>
            <CopyButton label="Copy understood question" text={searched} />
          </div>
        )}
      </div>
    );
  }
  return (
    <div className={"gg-message-row" + (writing ? " gg-writing" : "")} data-role="assistant">
      <div className="gg-message gg-answer" ref={answer}>
        <Markdown remarkPlugins={PLUGINS} components={COMPONENTS}>
          {content}
        </Markdown>
      </div>
      <CopyButton label="Copy answer" text={content} getHtml={() => answer.current.innerHTML} />
    </div>
  );
}

export default memo(Message);
