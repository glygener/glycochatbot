/*
 * GlyGen Chatbot widget for sites without React; React pages use
 * src/components/ChatbotWidget.js, which looks the same. Adds a "Chatbot" tab to the right edge
 * of a page, like GlyGen's Feedback tab; it slides out a panel with the chat. The chat runs in a
 * frame, so the page's styles and scripts and the chat's cannot affect each other.
 *
 *   <script src="https://CHATBOT-SERVER/widget.js" defer></script>
 *
 * The tab is the panel's top left corner (on phones its top right corner) and also closes it.
 * Optional attributes: data-label="Chatbot" (text on the tab), data-top="38%" (height of the tab;
 * without it, where GlyGen's Feedback tab is). From a script: GlyGenChatbot.open(), .close(),
 * .remove().
 */
(function () {
  "use strict";
  if (window.GlyGenChatbot) return;
  var script = document.currentScript;
  // The chat is next to this script, also when the chatbot is under a path (/glycochat/widget.js).
  var chat = new URL("widget", script.src);
  var origin = chat.origin;
  var label = script.getAttribute("data-label") || "Chatbot";
  var top = script.getAttribute("data-top") || "";
  if (!/^\d+(\.\d+)?(%|px|vh)$/.test(top)) top = "";
  // The same heights as in src/css/chatbot.css.
  var wideTop = top || "calc(15% + 50px)";
  var phoneTop = top || "calc(30% + 25px)";
  var openTop = "min(" + wideTop + ",15%)";

  var CSS =
    ":host{all:initial}" +
    "*{box-sizing:border-box}" +
    ".tab,.panel{position:fixed;right:0;z-index:2147483000;transition:transform .5s,visibility .5s,top .5s}" +
    ".tab{z-index:2147483001;top:" + wideTop + ";width:50px;height:100px;padding:0;border:0;cursor:pointer;" +
    "display:flex;align-items:center;justify-content:center;background:#337ab7;color:#fff;" +
    "font:700 18px -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',sans-serif}" +
    ".tab:focus-visible{outline:3px solid #afd9fd;outline-offset:-3px}" +
    ".tab span{writing-mode:vertical-rl;line-height:1}" +
    ".tab svg{display:none}" +
    ".panel{top:" + openTop + ";width:400px;height:calc(100% - " + openTop + " - 16px);" +
    "max-height:760px;background:#fff;border-radius:3px;overflow:hidden;" +
    "box-shadow:0 0 3px #555;transform:translateX(110%);visibility:hidden}" +
    ".open .panel{transform:none;visibility:visible}" +
    ".open .tab{top:" + openTop + ";transform:translateX(-400px)}" +
    ".open .tab span{display:none}.open .tab svg{display:block}" +
    "iframe{display:block;width:100%;height:100%;border:0}" +
    // Phones: the panel fills the screen, with the button in its top right corner.
    "@media (max-width:767px){.panel{top:0;width:100%;height:100%;max-height:none;padding-top:48px;border-radius:0}" +
    ".tab{top:" + phoneTop + "}.open .tab{top:0;transform:none;transition:none;" +
    "width:48px;height:48px}iframe{border-top:1px solid #ced2d6}}" +
    "@media (prefers-reduced-motion:reduce){.tab,.panel{transition:none}}";

  var host = document.createElement("div");
  host.id = "glygen-chatbot";
  var root = host.attachShadow({ mode: "open" });
  var style = document.createElement("style");
  style.textContent = CSS;
  var box = document.createElement("div");
  box.innerHTML =
    '<button type="button" class="tab" aria-expanded="false"><span></span>' +
    '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" aria-hidden="true">' +
    '<path d="M5 5l14 14M19 5L5 19"/></svg></button>' +
    '<div class="panel" role="dialog" aria-label="GlyGen Chatbot"></div>';
  root.appendChild(style);
  root.appendChild(box);
  var tab = box.querySelector(".tab");
  var panel = box.querySelector(".panel");
  tab.querySelector("span").textContent = label;
  var frame = null;

  // An answer that arrives while the widget is closed is kept until it was seen.
  function tellFrame() {
    var open = box.classList.contains("open");
    frame.contentWindow.postMessage({ type: "glygen-chatbot:shown", open: open }, origin);
  }

  function setOpen(open) {
    var first = open && !frame;
    if (first) {
      // Loaded on first use, so pages nobody chats on make no request to the chatbot.
      frame = document.createElement("iframe");
      frame.src = chat.href;
      frame.title = "GlyGen Chatbot";
      frame.addEventListener("load", tellFrame);
      panel.appendChild(frame);
    }
    box.classList.toggle("open", open);
    tab.setAttribute("aria-expanded", String(open));
    tab.setAttribute("aria-label", open ? "Close chatbot" : label);
    if (frame && !first) tellFrame();
    if (open) frame.focus();
    else tab.focus();
  }

  function onMessage(event) {
    if (!frame || event.source !== frame.contentWindow || event.origin !== origin) return;
    if (event.data && event.data.type === "glygen-chatbot:close") setOpen(false);
  }

  tab.addEventListener("click", function () {
    setOpen(!box.classList.contains("open"));
  });
  tab.addEventListener("keydown", function (event) {
    if (event.key === "Escape") setOpen(false);
  });
  window.addEventListener("message", onMessage);

  window.GlyGenChatbot = {
    open: function () { setOpen(true); },
    close: function () { setOpen(false); },
    remove: function () {
      window.removeEventListener("message", onMessage);
      host.remove();
      delete window.GlyGenChatbot;
    },
  };

  if (document.body) document.body.appendChild(host);
  else document.addEventListener("DOMContentLoaded", function () { document.body.appendChild(host); });
})();
