import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, LOGIN, createApi } from "../data/chatbotApi";
import chatbotData from "../data/json/chatbotData.json";
import { browserId, storeUsername, storedUsername } from "../data/chatbotStorage";

const device = () => ({ browser_id: browserId(), user_agent: navigator.userAgent });

/**
 * Lets the visitor in the way the server asks for (CHAT_ACCESS_MODE).
 *
 * status: loading | login (show the sign-in form) | ready | blocked | unavailable |
 * widget (the server is in widget mode: the page shows the chat widget, which signs in itself)
 *
 * inWidget: for the widget's own chat, which never signs in with a username.
 */
export function useSession({ inWidget = false } = {}) {
  const [state, setState] = useState({ status: "loading", mode: null, user: null, error: null });
  const modeRef = useRef(null);
  const nameRef = useRef(null); // the signed-in username, also when storage is blocked
  const apiRef = useRef(null);
  const startRef = useRef(null);

  const enter = useCallback((mode, result) => {
    apiRef.current.setToken(result.access_token);
    modeRef.current = mode;
    if (mode === LOGIN) {
      nameRef.current = result.user.username;
      storeUsername(result.user.username);
    }
    setState({ status: "ready", mode, user: result.user, error: null });
  }, []);

  const askToSignIn = useCallback(() => {
    apiRef.current.setToken(null);
    nameRef.current = null;
    setState({ status: "login", mode: LOGIN, user: null, error: null });
  }, []);

  if (!apiRef.current) {
    apiRef.current = createApi({
      onBlocked: (error) => setState((s) => ({ ...s, status: "blocked", error })),
      // The token was refused: sign in again the way the server wants now.
      renew: async () => {
        const { mode } = await apiRef.current.accessMode();
        if (mode !== modeRef.current) {
          // The server was switched to another mode; the open chat belongs to the old one.
          startRef.current();
          throw new ApiError(401, chatbotData.errors.modeChanged);
        }
        if (mode !== LOGIN) {
          apiRef.current.setToken((await apiRef.current.browserLogin(device())).access_token);
          return;
        }
        const username = nameRef.current;
        if (!username) throw new ApiError(401, "Please sign in.");
        try {
          apiRef.current.setToken((await apiRef.current.login({ username, ...device() })).access_token);
        } catch (error) {
          if (error.status === 401) {
            storeUsername(null); // the user no longer exists
            askToSignIn();
          }
          throw error;
        }
      },
    });
  }
  const api = apiRef.current;

  const start = useCallback(async () => {
    setState({ status: "loading", mode: null, user: null, error: null });
    let mode = null;
    try {
      const server = await api.accessMode();
      mode = server.mode;
      if (server.widget && !inWidget) {
        setState({ status: "widget", mode, user: null, error: null });
        return;
      }
      if (mode !== LOGIN) {
        enter(mode, await api.browserLogin(device()));
        return;
      }
      const username = inWidget ? null : storedUsername();
      if (!username) {
        askToSignIn();
        return;
      }
      try {
        enter(mode, await api.login({ username, ...device() }));
      } catch (error) {
        if (error.status !== 401) throw error;
        storeUsername(null); // the stored user no longer exists: ask again
        askToSignIn();
      }
    } catch (error) {
      // A blocked username stays stored: once it is enabled, a refresh signs in.
      setState({ status: error.blocked ? "blocked" : "unavailable", mode, user: null, error });
    }
  }, [api, inWidget, askToSignIn, enter]);
  startRef.current = start;

  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    start();
  }, [start]);

  const signInWith = useCallback(
    async (request) => {
      try {
        enter(LOGIN, await request);
      } catch (error) {
        if (error.blocked) setState({ status: "blocked", mode: LOGIN, user: null, error });
        throw error;
      }
    },
    [enter]
  );

  return {
    ...state,
    api,
    retry: start,
    signIn: (username) => signInWith(api.login({ username, ...device() })),
    register: (person) => signInWith(api.register({ ...person, ...device() })),
    signOut: () => {
      storeUsername(null);
      askToSignIn();
    },
  };
}
