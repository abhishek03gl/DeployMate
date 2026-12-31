import { useCallback, useEffect, useRef, useState } from "react";
import AuthScreen from "./AuthScreen";
import { authRequest, LOGOUT_PENDING_KEY, restoreSession } from "./auth";
import { ApiError } from "./api";

function logoutPending(value) {
  try {
    if (value === undefined) return localStorage.getItem(LOGOUT_PENDING_KEY) === "1";
    if (value) localStorage.setItem(LOGOUT_PENDING_KEY, "1");
    else localStorage.removeItem(LOGOUT_PENDING_KEY);
  } catch {
    // Browsers can disable storage. The in-memory logout still clears the dashboard.
  }
  return false;
}

export default function AuthBoundary({ Dashboard }) {
  const [screen, setScreen] = useState("loading");
  const [session, setSession] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [progress, setProgress] = useState("");
  const operation = useRef(null);
  const privateScope = useRef(null);
  const pendingCsrf = useRef(null);

  const startOperation = useCallback(() => {
    operation.current?.abort();
    const controller = new AbortController();
    operation.current = controller;
    return controller.signal;
  }, []);

  const clearPrivateData = useCallback(() => {
    privateScope.current?.abort();
    privateScope.current = null;
    setSession(null);
  }, []);

  const showDashboard = useCallback((data) => {
    clearPrivateData();
    const scope = new AbortController();
    privateScope.current = scope;
    setSession({ ...data, signal: scope.signal });
    setScreen("dashboard");
  }, [clearPrivateData]);

  const onSessionLoss = useCallback((error) => {
    clearPrivateData();
    setMessage(error?.status === 403 ? "Your dashboard access has ended." : "Your session has ended. Sign in again.");
    setScreen("signIn");
  }, [clearPrivateData]);

  const restore = useCallback(async () => {
    const signal = startOperation();
    setMessage("");
    setProgress("");
    if (logoutPending()) {
      clearPrivateData();
      setScreen("logoutPending");
      return;
    }
    setScreen("loading");
    try {
      const current = await restoreSession({
        signal,
        onRetry: ({ attempt, maxAttempts, delay }) => {
          setProgress(`Backend may be waking up. Attempt ${attempt + 1} of ${maxAttempts} starts in ${delay / 1000}s.`);
        },
      });
      if (!signal.aborted) showDashboard(current);
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 401 || error.status === 403) {
        setScreen("signIn");
      } else {
        setMessage("Could not check your session. Try connecting again.");
        setScreen("unavailable");
      }
    }
  }, [clearPrivateData, showDashboard, startOperation]);

  useEffect(() => {
    let mounted = true;
    queueMicrotask(() => {
      if (mounted) restore();
    });
    function handleStorage(event) {
      if (event.key !== LOGOUT_PENDING_KEY) return;
      operation.current?.abort();
      clearPrivateData();
      pendingCsrf.current = null;
      setBusy(false);
      setMessage("");
      setScreen(event.newValue ? "logoutPending" : "signIn");
    }
    window.addEventListener("storage", handleStorage);
    return () => {
      mounted = false;
      operation.current?.abort();
      privateScope.current?.abort();
      window.removeEventListener("storage", handleStorage);
    };
  }, [clearPrivateData, restore]);

  useEffect(() => {
    if (!session) return;
    const milliseconds = Date.parse(session.expires_at) - Date.now();
    const timer = setTimeout(() => {
      if (!session.signal.aborted) onSessionLoss();
    }, Math.max(0, milliseconds));
    return () => clearTimeout(timer);
  }, [session, onSessionLoss]);

  async function submit(action, body) {
    const signal = startOperation();
    setBusy(true);
    setMessage("");
    try {
      const data = await authRequest(action, { signal, method: "POST", body });
      if (signal.aborted) return;
      if (action === "register") setMessage("Your account is ready. Return to sign in.");
      else showDashboard(data);
    } catch (error) {
      if (!signal.aborted) setMessage(error instanceof ApiError ? error.message : "Could not reach the backend. Try again.");
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  async function logout(csrf) {
    if (csrf) pendingCsrf.current = csrf;
    const signal = startOperation();
    clearPrivateData();
    logoutPending(true);
    setScreen("logoutPending");
    setBusy(true);
    setMessage("");
    try {
      if (!pendingCsrf.current) pendingCsrf.current = (await authRequest("me", { signal })).csrf_token;
      await authRequest("logout", { signal, method: "POST", csrf: pendingCsrf.current });
      if (signal.aborted) return;
      finishLogout();
    } catch (error) {
      if (signal.aborted) return;
      if (error.status === 401) finishLogout();
      else {
        pendingCsrf.current = null;
        setMessage("Dashboard data was cleared. Server sign-out could not be confirmed. Retry sign-out.");
      }
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }

  function finishLogout() {
    pendingCsrf.current = null;
    logoutPending(false);
    setMessage("You are signed out.");
    setScreen("signIn");
  }

  if (screen === "dashboard" && session) {
    return <Dashboard session={session} onLogout={() => logout(session.csrf_token)} onSessionLoss={onSessionLoss} />;
  }
  if (screen === "signIn") return <AuthScreen busy={busy} error={message} onSubmit={submit} />;
  return (
    <main className="auth-layout">
      <section className="panel auth-panel" aria-labelledby="session-heading">
        <h1 id="session-heading">DeployMate</h1>
        <p role="status">{message || (screen === "logoutPending"
          ? busy ? "Confirming sign-out…" : "Finish sign-out to revoke your server session."
          : progress || "Checking your session…")}</p>
        {screen === "unavailable" && <button className="refresh-button" onClick={restore}>Retry Connection</button>}
        {screen === "logoutPending" && !busy && <button className="refresh-button" onClick={() => logout()}>Finish Sign-out</button>}
      </section>
    </main>
  );
}
