import test from "node:test";
import assert from "node:assert/strict";

import {
  ApiError,
  REQUEST_TIMEOUT_MS,
  RETRY_DELAYS,
  TimeoutError,
  createDashboardRecovery,
  createSingleFlight,
  fetchWithTimeout,
  waitForBackend,
} from "./api.js";

function transientError(status = 503) {
  return new ApiError(`HTTP ${status}`, { status });
}

test("waitForBackend retries transient failures with bounded backoff", async () => {
  let calls = 0;
  const delays = [];
  const retryEvents = [];

  const result = await waitForBackend({
    request: async () => {
      calls += 1;
      if (calls < 5) throw transientError();
      return { status: "healthy" };
    },
    sleepFn: async (delay) => delays.push(delay),
    onRetry: (event) => retryEvents.push(event),
  });

  assert.deepEqual(result, { status: "healthy" });
  assert.equal(calls, 5);
  assert.deepEqual(delays, [2000, 4000, 8000, 16000]);
  assert.deepEqual(retryEvents.map(({ attempt }) => attempt), [1, 2, 3, 4]);
});

test("waitForBackend stops after five failed attempts", async () => {
  let calls = 0;

  await assert.rejects(
    waitForBackend({
      request: async () => {
        calls += 1;
        throw transientError(504);
      },
      sleepFn: async () => {},
    }),
    (error) => error.status === 504
  );

  assert.equal(calls, 5);
});

test("waitForBackend does not retry non-retryable errors", async () => {
  let calls = 0;

  await assert.rejects(
    waitForBackend({
      request: async () => {
        calls += 1;
        throw new ApiError("HTTP 401", { status: 401 });
      },
      sleepFn: async () => {},
    }),
    (error) => error.status === 401
  );

  assert.equal(calls, 1);
});

test("waitForBackend stops backoff when cancelled", async () => {
  const controller = new AbortController();
  let calls = 0;

  await assert.rejects(
    waitForBackend({
      signal: controller.signal,
      request: async () => {
        calls += 1;
        throw new TimeoutError();
      },
      sleepFn: async () => {
        controller.abort();
        throw Object.assign(new Error("cancelled"), { name: "AbortError" });
      },
    }),
    (error) => error.name === "AbortError"
  );

  assert.equal(calls, 1);
});

test("fetchWithTimeout aborts a request and reports a timeout", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (_url, { signal }) =>
    new Promise((resolve, reject) => {
      signal.addEventListener(
        "abort",
        () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })),
        { once: true }
      );
    });

  try {
    await assert.rejects(
      fetchWithTimeout("http://test.local/api/health", { timeout: 5 }),
      (error) => error instanceof TimeoutError
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("fetchWithTimeout rejects an already-cancelled request", async () => {
  const controller = new AbortController();
  controller.abort();

  await assert.rejects(
    fetchWithTimeout("http://test.local/api/health", {
      signal: controller.signal,
    }),
    (error) => error.name === "AbortError"
  );
});

test("createSingleFlight prevents overlapping refreshes", async () => {
  const gate = createSingleFlight();
  let calls = 0;
  let release;
  const pending = new Promise((resolve) => {
    release = resolve;
  });

  const first = gate.run(async () => {
    calls += 1;
    await pending;
    return "complete";
  });
  const second = gate.run(async () => {
    calls += 1;
    return "unexpected";
  });

  assert.strictEqual(first, second);
  assert.equal(calls, 0);
  release();
  assert.equal(await first, "complete");
  assert.equal(calls, 1);
});

const flushRequests = () => new Promise((resolve) => setImmediate(resolve));

test("waitForBackend cancels the backoff timer", async ({ mock }) => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const controller = new AbortController();
  let calls = 0;
  const recovery = waitForBackend({
    signal: controller.signal,
    request: async () => {
      calls += 1;
      throw new TimeoutError();
    },
  });
  const cancelled = assert.rejects(recovery, { name: "AbortError" });

  await flushRequests();
  controller.abort();
  await cancelled;
  mock.timers.tick(30000);
  assert.equal(calls, 1);
});

test("fetchWithTimeout aborts a stalled response body at the deadline", async ({ mock }) => {
  mock.timers.enable({ apis: ["setTimeout"] });
  let requestSignal;
  mock.method(globalThis, "fetch", async (_url, { signal }) => {
    requestSignal = signal;
    return { ok: true, json: () => new Promise(() => {}) };
  });

  const timedOut = assert.rejects(
    fetchWithTimeout("http://test.local/api/health", { timeout: 5000 }),
    TimeoutError
  );
  await flushRequests();
  assert.equal(requestSignal.aborted, false);
  mock.timers.tick(5000);
  await timedOut;
  assert.equal(requestSignal.aborted, true);
});

test("a stalled connection exhausts the five attempt budgets and 30 seconds of backoff", async ({ mock }) => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const signals = [];
  const recovery = waitForBackend({
    request: (_url, { signal }) => {
      signals.push(signal);
      return new Promise(() => {});
    },
  });
  const exhausted = assert.rejects(recovery, TimeoutError);

  for (const [index, delay] of RETRY_DELAYS.entries()) {
    mock.timers.tick(REQUEST_TIMEOUT_MS);
    await flushRequests();
    assert.equal(signals[index].aborted, true);
    mock.timers.tick(delay - 1);
    await flushRequests();
    assert.equal(signals.length, index + 1);
    mock.timers.tick(1);
    await flushRequests();
    assert.equal(signals.length, index + 2);
  }
  mock.timers.tick(REQUEST_TIMEOUT_MS);
  await exhausted;
  assert.equal(signals.length, 5);
  assert.ok(signals.every((signal) => signal.aborted));
});

function observeDashboard(t, request) {
  const snapshots = [];
  const failures = [];
  const progress = [];
  const recovery = createDashboardRecovery({
    request,
    onStart: () => {},
    onRetry: (event) => progress.push(event),
    onSuccess: (snapshot) => snapshots.push(snapshot),
    onFailure: (error) => failures.push(error),
  });
  t.after(() => recovery.dispose());
  return { recovery, snapshots, failures, progress };
}

test("an immediate connection reads the dashboard once even with simultaneous refreshes", async (t) => {
  const paths = [];
  const { recovery, snapshots, failures, progress } = observeDashboard(t, async (url) => {
    const path = new URL(url).pathname;
    paths.push(path);
    return { path };
  });

  const first = recovery.refresh();
  assert.equal(recovery.refresh(), first);
  await first;
  assert.deepEqual(paths, [
    "/api/health", "/api/dashboard", "/api/deployments", "/api/monitors", "/api/logs", "/api/alerts",
  ]);
  assert.equal(snapshots.length, 1);
  assert.equal(snapshots[0].dashboard.path, "/api/dashboard");
  assert.equal(failures.length, 0);
  assert.equal(progress.length, 0);
});

test("the dashboard loads after a network failure and a temporary failure after health succeeds", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let probes = 0;
  let pendingReadSignal;
  const { recovery, snapshots, progress, failures } = observeDashboard(t, async (url, { signal }) => {
    if (url.endsWith("/api/health")) {
      probes += 1;
      if (probes === 1) throw new TypeError("Network unavailable");
    }
    if (probes === 2) {
      if (url.endsWith("/api/dashboard")) throw transientError(503);
      if (url.endsWith("/api/logs")) {
        pendingReadSignal = signal;
        return new Promise(() => {});
      }
    }
    return { attempt: probes };
  });

  const running = recovery.refresh();
  await flushRequests();
  assert.equal(snapshots.length, 0);
  t.mock.timers.tick(2000);
  await flushRequests();
  assert.equal(pendingReadSignal.aborted, true);
  assert.equal(snapshots.length, 0);
  assert.deepEqual(progress.map(({ delay }) => delay), [2000, 4000]);
  t.mock.timers.tick(4000);
  await running;
  assert.equal(snapshots.length, 1);
  assert.equal(snapshots[0].dashboard.attempt, 3);
  assert.equal(failures.length, 0);
});

test("health and dashboard reads share one attempt deadline", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let completeHealth;
  let dashboardSignal;
  const { recovery, progress, snapshots } = observeDashboard(t, (url, { signal }) => {
    if (url.endsWith("/api/health")) {
      return new Promise((resolve) => { completeHealth = resolve; });
    }
    if (url.endsWith("/api/dashboard")) dashboardSignal = signal;
    return new Promise(() => {});
  });

  const running = recovery.refresh();
  await flushRequests();
  t.mock.timers.tick(10000);
  completeHealth({ status: "healthy" });
  await flushRequests();
  assert.equal(dashboardSignal.aborted, false);
  t.mock.timers.tick(5000);
  await flushRequests();
  assert.equal(dashboardSignal.aborted, true);
  assert.equal(progress[0].delay, 2000);
  assert.equal(snapshots.length, 0);
  recovery.dispose();
  await running;
});

test("polling detects an outage, preserves cached data, and resumes after manual retry", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let available = true;
  let probes = 0;
  const { recovery, snapshots, failures } = observeDashboard(t, async (url) => {
    if (url.endsWith("/api/health")) probes += 1;
    if (!available) throw transientError(503);
    return { probe: probes };
  });

  await recovery.refresh();
  available = false;
  t.mock.timers.tick(15000);
  await flushRequests();
  for (const delay of RETRY_DELAYS) {
    t.mock.timers.tick(delay);
    await flushRequests();
  }
  assert.equal(probes, 6);
  assert.equal(failures.length, 1);
  assert.equal(snapshots.length, 1);
  assert.equal(snapshots[0].dashboard.probe, 1);

  t.mock.timers.tick(120000);
  await flushRequests();
  assert.equal(probes, 6);
  available = true;
  await recovery.refresh();
  assert.equal(snapshots[1].dashboard.probe, 7);

  t.mock.timers.tick(15000);
  await flushRequests();
  assert.equal(snapshots[2].dashboard.probe, 8);
});

test("a refresh after a mutation reads a fresh snapshot when a prior refresh was active", async (t) => {
  let finishFirstProbe;
  let probes = 0;
  const { recovery, snapshots } = observeDashboard(t, async (url) => {
    if (url.endsWith("/api/health")) {
      probes += 1;
      if (probes === 1) await new Promise((resolve) => { finishFirstProbe = resolve; });
    }
    return { probe: probes };
  });
  recovery.refresh();
  const afterMutation = recovery.refresh({ afterMutation: true });
  const secondMutation = recovery.refresh({ afterMutation: true });
  await flushRequests();
  finishFirstProbe();
  await Promise.all([afterMutation, secondMutation]);
  assert.deepEqual(snapshots.map(({ dashboard }) => dashboard.probe), [1, 2]);
});

test("disposing and replacing recovery cancels the old cycle and ignores late responses", async (t) => {
  let finishOldProbe;
  let oldSignal;
  const old = observeDashboard(t, (_url, { signal }) => {
    oldSignal = signal;
    return new Promise((resolve) => { finishOldProbe = resolve; });
  });
  const beforeMountCleanup = old.recovery.refresh();
  await flushRequests();
  old.recovery.dispose();

  const fresh = observeDashboard(t, async () => ({ fresh: true }));
  await fresh.recovery.refresh();
  await beforeMountCleanup;
  assert.equal(oldSignal.aborted, true);
  finishOldProbe({ fresh: false });
  await flushRequests();
  assert.equal(old.snapshots.length, 0);
  assert.equal(old.failures.length, 0);
  assert.equal(fresh.snapshots[0].health.fresh, true);
});

test("portfolio demo refreshes on demand without background database polling", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let healthReads = 0;
  const { recovery, snapshots } = observeDashboard(t, async (url) => {
    if (url.endsWith("/api/health")) {
      healthReads += 1;
      return { demo_mode: true };
    }
    return {};
  });

  await recovery.refresh();
  t.mock.timers.tick(120000);
  await flushRequests();
  assert.equal(healthReads, 1);
  assert.equal(snapshots.length, 1);
  await recovery.refresh();
  assert.equal(healthReads, 2);
  assert.equal(snapshots.length, 2);
});


test("owner recovery scopes all reads and does not poll in the background", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const paths = [];
  const recovery = createDashboardRecovery({
    prefix: "/api/owner",
    onStart: () => {},
    onSuccess: () => {},
    onFailure: (error) => assert.fail(error),
    request: async (path) => {
      paths.push(path);
      return { refresh_on_demand: true, demo_mode: false };
    },
  });
  t.after(() => recovery.dispose());
  await recovery.refresh();
  t.mock.timers.tick(120000);
  await flushRequests();
  assert.deepEqual(paths, ["health", "dashboard", "deployments", "monitors", "logs", "alerts"]
    .map((path) => "/api/owner/" + path));
});
