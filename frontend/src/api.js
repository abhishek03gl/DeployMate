export const REQUEST_TIMEOUT_MS = 15000;
export const RETRY_DELAYS = [2000, 4000, 8000, 16000];
export const MAX_BACKEND_ATTEMPTS = RETRY_DELAYS.length + 1;

export function githubWorkflowUrl(value) {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    if (url.origin === "https://github.com" && !url.username && !url.password &&
        /^\/[\w.-]+\/[\w.-]+\/actions\/runs\/\d+\/?$/u.test(url.pathname)) {
      return `${url.origin}${url.pathname}`;
    }
  } catch {
    // Stored legacy URLs are untrusted.
  }
  return null;
}

export function createSingleFlight() {
  let active = null;

  return {
    get active() {
      return active;
    },
    run(task) {
      if (active) return active;

      const promise = Promise.resolve().then(task);
      active = promise;
      promise.then(
        () => {
          if (active === promise) active = null;
        },
        () => {
          if (active === promise) active = null;
        }
      );
      return promise;
    },
  };
}

export class ApiError extends Error {
  constructor(message, { status, detail } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export class TimeoutError extends Error {
  constructor(message = "The request timed out.") {
    super(message);
    this.name = "TimeoutError";
  }
}

function createAbortError() {
  const error = new Error("The request was cancelled.");
  error.name = "AbortError";
  return error;
}

function isRetryableError(error) {
  return (
    error?.name === "TimeoutError" ||
    error instanceof TypeError ||
    [408, 429, 500, 502, 503, 504].includes(error?.status)
  );
}

function wait(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(createAbortError());
      return;
    }

    const cleanup = () => signal?.removeEventListener("abort", abort);
    const timer = setTimeout(() => {
      cleanup();
      resolve();
    }, ms);
    const abort = () => {
      clearTimeout(timer);
      cleanup();
      reject(createAbortError());
    };

    signal?.addEventListener("abort", abort, { once: true });
  });
}

async function withTimeout(task, { signal, timeout = REQUEST_TIMEOUT_MS } = {}) {
  if (signal?.aborted) {
    throw createAbortError();
  }

  const controller = new AbortController();
  let timer;
  let cancel;
  const interrupted = new Promise((_, reject) => {
    cancel = () => reject(createAbortError());
    signal?.addEventListener("abort", cancel, { once: true });
    timer = setTimeout(() => {
      reject(new TimeoutError(`Request timed out after ${timeout / 1000} seconds.`));
    }, timeout);
  });

  try {
    return await Promise.race([interrupted, task(controller.signal)]);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
    // Cancel any sibling reads still in flight after an attempt fails.
    controller.abort();
  }
}

export async function requestJson(path, { signal, method = "GET", body, csrf } = {}) {
  if (!path.startsWith("/api/") || new URL(path, "https://deploymate.invalid").origin !== "https://deploymate.invalid") {
    throw new ApiError("Invalid API request path.");
  }
  const headers = { Accept: "application/json" };
  if (method !== "GET") headers["X-DeployMate-Request"] = "1";
  if (csrf) headers["X-CSRF-Token"] = csrf;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    credentials: "same-origin", cache: "no-store", redirect: "error",
    signal, method, headers, body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const detail = await response.json().then((data) => data?.detail, () => undefined);
    const message = typeof detail === "string" ? detail : detail?.message;
    throw new ApiError(message || `HTTP ${response.status}`, { status: response.status, detail });
  }
  if (response.status === 204) return null;
  const data = await response.json();
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new ApiError("Unexpected backend response.");
  }
  return data;
}

export function fetchWithTimeout(url, options = {}) {
  return withTimeout((signal) => requestJson(url, { ...options, signal }), options);
}

export async function waitForBackend({
  onAttempt = () => {},
  onRetry = () => {},
  signal,
  request = requestJson,
  sleepFn = wait,
  loadDashboard,
} = {}) {
  for (let attempt = 1; attempt <= MAX_BACKEND_ATTEMPTS; attempt += 1) {
    try {
      return await withTimeout(async (attemptSignal) => {
        onAttempt({ attempt, maxAttempts: MAX_BACKEND_ATTEMPTS });
        const health = await request("/api/health", { signal: attemptSignal });
        if (attemptSignal.aborted) throw createAbortError();
        return loadDashboard ? loadDashboard(health, attemptSignal) : health;
      }, { signal });
    } catch (error) {
      if (signal?.aborted || !isRetryableError(error) || attempt === MAX_BACKEND_ATTEMPTS) {
        throw error;
      }

      const delay = RETRY_DELAYS[attempt - 1];
      onRetry({ attempt, maxAttempts: MAX_BACKEND_ATTEMPTS, delay });
      await sleepFn(delay, signal);
    }
  }

  throw new Error("Backend connection attempts exhausted.");
}

export function createDashboardRecovery({
  onStart,
  onAttempt,
  onRetry,
  onSuccess,
  onFailure,
  request = requestJson,
}) {
  const gate = createSingleFlight();
  const lifetime = new AbortController();
  let pollTimer;

  async function loadDashboard(health, signal) {
    const resources = ["dashboard", "deployments", "monitors", "logs", "alerts"];
    const [dashboard, deployments, monitors, logs, alerts] = await Promise.all(
      resources.map((resource) => request(`/api/${resource}`, { signal }))
    );
    return { health, dashboard, deployments, monitors, logs, alerts };
  }

  function refresh({ afterMutation = false } = {}) {
    if (lifetime.signal.aborted) return;
    if (gate.active) {
      // A read started before a successful mutation may have an outdated snapshot.
      return afterMutation ? gate.active.then(() => refresh()) : gate.active;
    }

    clearTimeout(pollTimer);
    return gate.run(async () => {
      if (lifetime.signal.aborted) return;
      onStart();

      let snapshot;
      try {
        snapshot = await waitForBackend({
          onAttempt,
          onRetry,
          request,
          signal: lifetime.signal,
          loadDashboard,
        });
      } catch (error) {
        if (!lifetime.signal.aborted) onFailure(error);
        return;
      }

      if (lifetime.signal.aborted) return;
      onSuccess(snapshot);
      pollTimer = setTimeout(refresh, 15000);
    });
  }

  return {
    refresh,
    dispose() {
      clearTimeout(pollTimer);
      lifetime.abort();
    },
  };
}
