"""Copy button above the top right corner of a question or answer.

It copies the message as Markdown and, for programs that take formatted text such as Word, as
HTML. The browser's older copy command is used, because navigator.clipboard is missing on
http pages.
"""

import streamlit as st

_HTML = """
<button type="button">
  <svg class="copy" viewBox="0 0 24 24"><path d="M16 1H4c-1.1 0-2 .9-2 2v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/></svg>
  <svg class="done" viewBox="0 0 24 24"><path d="M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>
</button>
<span class="tip" aria-hidden="true"></span>
"""

_CSS = """
:host { display: block; }
button {
  display: block; padding: 3px; border: 0; border-radius: 4px; background: none;
  color: var(--st-text-color); opacity: 0.65; cursor: pointer;
}
button:hover, button:focus-visible, .copied { opacity: 1; }
button:focus-visible { outline: 2px solid var(--st-primary-color); }
svg { display: block; width: 18px; height: 18px; fill: currentColor; }
.done, .copied .copy { display: none; }
.copied .done { display: block; }
.tip {
  position: absolute; right: 30px; top: 1px; padding: 2px 8px; border-radius: 4px;
  border: 1px solid var(--st-border-color); background: var(--st-background-color);
  color: var(--st-text-color); font: 13px var(--st-font); white-space: nowrap;
  visibility: hidden; pointer-events: none;
}
.copied + .tip { visibility: visible; }
@media (hover: hover) { button:hover + .tip { visibility: visible; } }
"""

_JS = """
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

export default function ({ data, parentElement }) {
  const button = parentElement.querySelector("button");
  const tip = parentElement.querySelector(".tip");
  let timer = null;
  const show = (copied) => {
    button.classList.toggle("copied", copied);
    tip.textContent = copied ? "Copied to clipboard" : "Copy to clipboard";
    button.setAttribute("aria-label", copied ? "Copied to clipboard" : data.label);
  };
  show(false);
  button.onclick = () => {
    const message = (parentElement.host ?? parentElement).closest('[data-testid="stChatMessage"]');
    const shown = message?.querySelector('[data-testid="stMarkdownContainer"]');
    if (!copy(data.text, shown?.innerHTML)) return;
    show(true);
    clearTimeout(timer);
    timer = setTimeout(() => show(false), 2000);
  };
  return () => clearTimeout(timer);
}
"""

# Places the button outside the message, which gets room for it above.
COPY_CSS = """
<style>
[data-testid="stChatMessage"], [class*="st-key-understood_"] { position: relative; margin-top: 0.75rem; }
:is([data-testid="stChatMessage"], [class*="st-key-understood_"]) [class*="st-key-copy_"] {
  position: absolute; top: -26px; right: 0; width: 24px; height: 24px;
}
/* An answer has no box of its own: its text starts 16px lower, and so does the button. */
[data-testid="stChatMessage"] [class*="st-key-copy_answer_"] { top: -10px; }
/* How the question was understood: a box like the question's, its text below the question's */
[class*="st-key-understood_"] {
  margin-top: 1.75rem;  /* its copy button is as far below the question as the answer's is below this box */
  padding: 1.2rem 1rem 1.2rem 3.5rem; border-radius: 0.5rem; font-style: italic;
  background: rgba(240, 242, 246, 0.5);
}
@media print { [class*="st-key-copy_"] { display: none; } }
</style>
"""

_component = st.components.v2.component("glyco_copy_button", html=_HTML, css=_CSS, js=_JS)


def copy_button(text: str, label: str, key: str) -> None:
    """Call inside ``st.chat_message``, after the message's text."""
    _component(data={"text": text, "label": label}, key=f"copy_{key}")
