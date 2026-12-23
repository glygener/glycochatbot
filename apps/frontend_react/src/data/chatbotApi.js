import axios from "axios";
import { CHATBOT_API } from "../envVariables";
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
 * The chatbot's REST API. The access token is kept in memory only, never in the browser's
 * storage. When the server refuses it (expired, or the server's mode changed), `renew` is
 * called once to sign in again and the request is repeated.
 */
export function createApi({ renew, onBlocked } = {}) {
  const http = axios.create({ baseURL: CHATBOT_API, timeout: QUICK });
  let token = null;
  let renewing = null; // one renewal at a time, shared by requests that failed together

  async function open(config) {
    try {
      return (await http.request(config)).data;
    } catch (error) {
      throw toApiError(error);
    }
  }

  async function secured(config) {
    const attempt = () => open({ ...config, headers: token ? { Authorization: `Bearer ${token}` } : {} });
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
    accessMode: () => open({ url: "/auth/mode" }),
    login: (body) => open({ method: "post", url: "/auth/login", data: body }),
    register: (body) => open({ method: "post", url: "/auth/register", data: body }),
    browserLogin: (body) => open({ method: "post", url: "/auth/browser", data: body }),
    createSession: () => secured({ method: "post", url: "/sessions" }),
    listSessions: () => secured({ url: "/sessions" }),
    deleteSession: (id) => secured({ method: "delete", url: `/sessions/${id}` }),
    getMessages: async (id) => (await secured({ url: `/sessions/${id}/messages` })).messages,
    ask: (sessionId, question) =>
      secured({
        method: "post",
        url: "/chat",
        data: { session_id: sessionId, question },
        timeout: ANSWER,
      }),
  };
}
