import CheckIcon from "@mui/icons-material/Check";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import { useEffect, useState } from "react";
import Tip from "./Tip";

/**
 * Copies plain text and, for programs that take formatted text, HTML. Uses the browser's older
 * copy command, because navigator.clipboard is missing on http pages and blocked in frames.
 */
function copy(text, html) {
  const onCopy = (event) => {
    event.preventDefault();
    event.clipboardData.setData("text/plain", text);
    if (html) event.clipboardData.setData("text/html", html);
  };
  // Safari only copies when something is selected.
  const mark = document.createElement("span");
  mark.textContent = "copy";
  mark.style.cssText = "position:fixed;top:0;opacity:0;user-select:text;-webkit-user-select:text";
  document.body.append(mark);
  const selection = window.getSelection();
  selection.selectAllChildren(mark);
  document.addEventListener("copy", onCopy, { once: true });
  try {
    return document.execCommand("copy");
  } finally {
    document.removeEventListener("copy", onCopy);
    selection.removeAllRanges();
    mark.remove();
  }
}

/** GlyGen's copy icon for a message. getHtml: returns the formatted version, if there is one. */
export default function CopyButton({ label, text, getHtml }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return undefined;
    const timer = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);

  return (
    <Tip text={copied ? "Copied to clipboard" : "Copy to clipboard"} placement="left" open={copied}>
      <button
        type="button"
        className="gg-copy"
        aria-label={copied ? "Copied to clipboard" : label}
        onClick={() => setCopied(copy(text, getHtml?.()))}
      >
        {copied ? <CheckIcon /> : <ContentCopyIcon />}
      </button>
    </Tip>
  );
}
