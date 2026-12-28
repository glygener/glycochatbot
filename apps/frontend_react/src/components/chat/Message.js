import { memo, useRef } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import CopyButton from "./CopyButton";
import { markCorrections } from "../../utils/corrections";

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
 * corrected: the question with its spelling and hyphens corrected, if that was needed.
 * writing: the answer is not finished yet; no copy button, and not printed.
 */
function Message({ role, content, corrected, writing = false }) {
  const answer = useRef(null);
  if (role === "user") {
    const question = joinLines(content);
    const understood = corrected && joinLines(corrected);
    return (
      <>
        <div className="gg-message-row" data-role="user">
          <div className="gg-message gg-question">
            <span className="visually-hidden">You asked: </span>
            {question}
          </div>
          <CopyButton label="Copy question" text={question} />
        </div>
        {understood && (
          <div className="gg-message-row" data-role="understood">
            <div className="gg-message gg-question gg-understood">
              <b>Understood as:</b>{" "}
              {markCorrections(question, understood).map(([text, changed], i) => (changed ? <b key={i}>{text}</b> : text))}
            </div>
            <CopyButton label="Copy understood question" text={understood} />
          </div>
        )}
      </>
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
