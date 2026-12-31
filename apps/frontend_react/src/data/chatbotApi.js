import axios from "axios";
import { CHATBOT_API, CHATBOT_TOKEN } from "../envVariables";
import chatbotData from "./json/chatbotData.json";

const { errors } = chatbotData;

export const LOGIN = "login";
export const BROWSER_HISTORY = "browser_history";
export const SINGLE_CHAT = "single_chat";

const QUICK = 15000; // ms
const ANSWER = 300000; // an answer can take a minute or more

// Answers that mean "you may not use the chatbot": shown as a message, not a login form.
const BLOCKING_CODES = ["user_disabled", "browser_blocked"];

export class ApiError extends Error {
  constructor(status, message, code = null) {
    super(message);
    this.status = status; // 0 when the server could not be reached
    this.code = code;
  }
  get blocked() {
    return BLOCKING_CODES.includes(this.code);
  }
}

/** Turns an axios error into an ApiError with a message for the visitor. */
function toApiError(error) {
  if (error instanceof ApiError) return error;
  const { response } = error;
  if (!response) {
    return new ApiError(0, error.code === "ECONNABORTED" ? errors.timeout : errors.network);
  }
  // 503 says why (busy); the text of other server errors is of no use to a visitor.
  const detail = response.status < 500 || response.status === 503 ? response.data?.detail : null;
  if (Array.isArray(detail)) {
    // validation errors
    return new ApiError(response.status, detail.map((item) => item.msg ?? String(item)).join("; "));
  }
  if (detail && typeof detail === "object") {
    return new ApiError(response.status, detail.message ?? "", detail.code);
  }
  return new ApiError(response.status, typeof detail === "string" && detail ? detail : errors.noAnswer);
}

/**
 * Asks for an answer that is sent while it is written: one JSON object per line, see
 * api/answer_stream.py in the backend. onProgress gets { stage } or { text }, the whole text so far.
 */
async function openStream({ url, data, headers, timeout, onProgress }) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), timeout);
  try {
    const response = await fetch(CHATBOT_API + url, {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify(data),
      signal: stop.signal,
    });
    if (!response.ok) {
      throw { response: { status: response.status, data: await response.json().catch(() => null) } };
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let rest = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) throw new Error("The answer ended too early.");
      const lines = (rest + decoder.decode(value, { stream: true })).split("\n");
      rest = lines.pop();
      const progress = {};
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.type === "done") return event;
        if (event.type === "error") throw { response: { status: event.status, data: event } };
        progress[event.type] = event[event.type];
      }
      onProgress(progress);
    }
  } catch (error) {
    throw toApiError(stop.signal.aborted ? { code: "ECONNABORTED" } : error);
  } finally {
    clearTimeout(timer);
  }
}

/**
 * The chatbot's REST API. The access token is kept in memory only, never in the browser's
 * storage. When the server refuses it (expired, or the server's mode changed), `renew` is
 * called once to sign in again and the request is repeated.
 * The requests before sign-in send the token of the page instead, the same for all visitors.
 */
export function createApi({ renew, onBlocked } = {}) {
  const http = axios.create({ baseURL: CHATBOT_API, timeout: QUICK });
  let token = null;
  let renewing = null; // one renewal at a time, shared by requests that failed together
  let streaming = false; // the server's CHAT_STREAMING

  async function open(config) {
    if (config.onProgress) return openStream(config);
    try {
      return (await http.request(config)).data;
    } catch (error) {
      throw toApiError(error);
    }
  }

  const bearer = (value) => (value ? { Authorization: `Bearer ${value}` } : {});
  const first = (config) => open({ ...config, headers: bearer(CHATBOT_TOKEN) });

  async function secured(config) {
    const attempt = () => open({ ...config, headers: bearer(token) });
    try {
      try {
        return await attempt();
      } catch (error) {
        if (error.status !== 401 || !renew) throw error;
        renewing ??= Promise.resolve(renew()).finally(() => {
          renewing = null;
        });
        await renewing;
        return await attempt();
      }
    } catch (error) {
      if (error.blocked) onBlocked?.(error);
      throw error;
    }
  }

  return {
    setToken(value) {
      token = value;
    },
    async accessMode() {
      const server = await first({ url: "/auth/mode" });
      streaming = Boolean(server.streaming);
      return server;
    },
    login: (body) => first({ method: "post", url: "/auth/login", data: body }),
    register: (body) => first({ method: "post", url: "/auth/register", data: body }),
    browserLogin: (body) => first({ method: "post", url: "/auth/browser", data: body }),
    createSession: () => secured({ method: "post", url: "/sessions/create" }),
    listSessions: () => secured({ url: "/sessions/list" }),
    deleteSession: (id) => secured({ method: "delete", url: `/sessions/${id}/delete` }),
    /** { messages, pending }; pending: { question, stage, text } of an answer that is still being made. */
    getChat: (id) => secured({ url: `/sessions/${id}/messages` }),
    getMessages: async (id) => (await secured({ url: `/sessions/${id}/messages` })).messages,
    /** onProgress: gets the stage and the text so far while the answer is made, if the server streams. */
    ask: (sessionId, question, onProgress) =>
      secured({
        method: "post",
        url: streaming ? "/chat/stream" : "/chat",
        data: { session_id: sessionId, question },
        timeout: ANSWER,
        onProgress: streaming ? onProgress : undefined,
      }),
  };
}
