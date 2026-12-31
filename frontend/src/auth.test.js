import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import test from "node:test";
import { restoreSession, sessionRequests } from "./auth.js";

test("session restore makes one auth request after health succeeds", async ({ mock }) => {
  const paths = [];
  mock.method(globalThis, "fetch", async (path) => {
    paths.push(path);
    const status = path.endsWith("/me") ? 503 : 200;
    return new Response("{}", { status });
  });
  await assert.rejects(restoreSession({}), { status: 503 });
  assert.deepEqual(paths, ["/api/health", "/api/auth/me"]);
});

test("private session loss immediately cancels other reads and sends mutations once", async ({ mock }) => {
  const controller = new AbortController();
  const csrf = randomBytes(32).toString("base64url");
  let sends = 0;
  let otherSignal;
  let notified = 0;
  mock.method(globalThis, "fetch", async (url, options) => {
    if (url.endsWith("/dashboard")) {
      otherSignal = options.signal;
      return new Promise((resolve, reject) => {
        options.signal.addEventListener("abort", () => reject(new DOMException("Cancelled", "AbortError")));
      });
    }
    sends += 1;
    assert.ok(options.headers["X-CSRF-Token"] === csrf);
    return new Response("{}", { status: 401 });
  });
  const scoped = sessionRequests({ csrf, signal: controller.signal, onLoss: () => {
    notified += 1;
    controller.abort();
  } });
  const pending = assert.rejects(scoped.read("/api/dashboard"), { name: "AbortError" });
  await assert.rejects(scoped.request("/api/github/sync", { method: "POST" }), { status: 401 });
  await pending;
  assert.equal(sends, 1);
  assert.equal(notified, 1);
  assert.equal(otherSignal.aborted, true);
});

test("a late response cannot repopulate private data after sign-out", async ({ mock }) => {
  const controller = new AbortController();
  let finish;
  mock.method(globalThis, "fetch", () => new Promise((resolve) => { finish = resolve; }));
  const scoped = sessionRequests({
    signal: controller.signal,
    onLoss: () => assert.fail("An explicitly cancelled session must not emit a second transition"),
  });
  const waiting = assert.rejects(scoped.read("/api/logs"), { name: "AbortError" });
  controller.abort();
  finish(new Response("{}", { status: 200 }));
  await waiting;
});
