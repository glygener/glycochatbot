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

function Message({ role, content }) {
  const answer = useRef(null);
  if (role === "user") {
    return (
      <div className="gg-message-row" data-role="user">
        <div className="gg-message gg-question">
          <span className="visually-hidden">You asked: </span>
          {content}
        </div>
        <CopyButton label="Copy question" text={content} />
      </div>
    );
  }
  return (
    <div className="gg-message-row" data-role="assistant">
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
