import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

const REQUEST_HEADERS = { "X-DeployMate-Request": "1" };

async function authRequest(action, { method = "GET", body, csrf, signal } = {}) {
  const headers = { ...REQUEST_HEADERS };
  if (body) headers["Content-Type"] = "application/json";
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const response = await fetch("/api/owner/auth/" + action, {
    method, headers, signal, body: body ? JSON.stringify(body) : undefined,
    cache: "no-store", credentials: "same-origin", redirect: "error",
  });
  if (!response.ok) throw Object.assign(new Error("Owner request failed."), { status: response.status });
  return response.status === 204 ? null : response.json();
}

export default function Portfolio({ Dashboard }) {
  const [view, setView] = useState("public");
  const [session, setSession] = useState(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const activeRequest = useRef(null);
  const pendingLogout = useRef(null);

  useEffect(() => {
    function clearPrivateView() {
      activeRequest.current?.abort();
      activeRequest.current = null;
      flushSync(() => {
        setSession(null);
        setMessage("");
        setBusy(false);
        setView("public");
      });
    }
    window.addEventListener("pagehide", clearPrivateView);
    return () => {
      window.removeEventListener("pagehide", clearPrivateView);
      activeRequest.current?.abort();
    };
  }, []);

  const onSessionLoss = useCallback(() => {
    setSession(null);
    setView("signin");
    setMessage("Your session ended. Sign in again.");
  }, []);

  useEffect(() => {
    if (!session) return;
    const timer = setTimeout(onSessionLoss, Math.max(0, Date.parse(session.expires_at) - Date.now()));
    return () => clearTimeout(timer);
  }, [session, onSessionLoss]);

  async function run(action, operation) {
    activeRequest.current?.abort();
    const controller = new AbortController();
    activeRequest.current = controller;
    setBusy(true);
    setMessage("");
    try {
      const result = await operation(controller.signal);
      if (!controller.signal.aborted) {
        if (action === "logout") {
          pendingLogout.current = null;
          setView("public");
        } else {
          if (!result?.csrf_token || !Number.isFinite(Date.parse(result.expires_at))) {
            throw new Error("Invalid owner session response.");
          }
          setSession(result);
          setView("owner");
        }
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      if (action === "restore" && error.status === 401) return;
      setMessage(action === "logout"
        ? "Sign-out could not be confirmed. Retry sign-out."
        : error.status === 401 ? "Invalid email or password."
          : error.status === 429 ? "Too many sign-in attempts. Try again later."
            : "The owner workspace is unavailable. Please retry.");
    } finally {
      if (activeRequest.current === controller) {
        activeRequest.current = null;
        setBusy(false);
      }
    }
  }

  function enterOwner() {
    setView("signin");
    return run("restore", (signal) => authRequest("me", { signal }));
  }

  function submit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const credentials = Object.fromEntries(new FormData(form));
    form.elements.password.value = "";
    return run("login", (signal) => authRequest("login", { method: "POST", body: credentials, signal }));
  }

  function signOut() {
    if (session) pendingLogout.current = session.csrf_token;
    setSession(null);
    setView("logout");
    return run("logout", (signal) => authRequest("logout", {
      method: "POST", csrf: pendingLogout.current, signal,
    }));
  }

  if (view === "public") return <Dashboard key="public" onSignIn={enterOwner} />;
  if (view === "owner" && session) {
    return <Dashboard key="owner" owner={session} onSignOut={signOut} onSessionLoss={onSessionLoss} />;
  }

  return (
    <main className="owner-login">
      <section className="panel" aria-labelledby="owner-title">
        <h1 id="owner-title">{view === "logout" ? "Owner sign-out" : "Owner sign in"}</h1>
        {message && <p role="status">{message}</p>}
        {view === "logout" ? (
          <button type="button" className="refresh-button" disabled={busy} onClick={signOut}>
            {busy ? "Signing out…" : "Retry sign-out"}
          </button>
        ) : (
          <>
            <form onSubmit={submit} aria-busy={busy}>
              <label>Email <input name="email" type="email" autoComplete="username" maxLength={320} required disabled={busy} /></label>
              <label>Password <input name="password" type="password" autoComplete="current-password" maxLength={128} required disabled={busy} /></label>
              <button type="submit" className="create-button" disabled={busy}>{busy ? "Connecting…" : "Sign in"}</button>
            </form>
            <button type="button" className="refresh-button" onClick={() => {
              activeRequest.current?.abort();
              setView("public");
            }}>Return to public demo</button>
          </>
        )}
      </section>
    </main>
  );
}
