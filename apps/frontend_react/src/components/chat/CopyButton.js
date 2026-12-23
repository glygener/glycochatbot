import CheckIcon from "@mui/icons-material/Check";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import Tooltip from "@mui/material/Tooltip";
import { useEffect, useState } from "react";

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
  const [hover, setHover] = useState(false);

  useEffect(() => {
    if (!copied) return undefined;
    const timer = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);

  return (
    <Tooltip
      arrow
      classes={{ tooltip: "gg-copy-tip" }}
      disableTouchListener
      open={hover || copied}
      onOpen={() => setHover(true)}
      onClose={() => setHover(false)}
      title={copied ? "Copied to clipboard" : "Copy to clipboard"}
      slotProps={{ popper: { style: { zIndex: 3002 } } }} // above the widget on phones
    >
      <button
        type="button"
        className="gg-copy"
        aria-label={copied ? "Copied to clipboard" : label}
        onClick={() => setCopied(copy(text, getHtml?.()))}
      >
        {copied ? <CheckIcon /> : <ContentCopyIcon />}
      </button>
    </Tooltip>
  );
}
