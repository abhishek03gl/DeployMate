import { fetchWithTimeout, requestJson, waitForBackend } from "./api.js";

export const LOGOUT_PENDING_KEY = "deploymate-logout-pending";

export function isSessionLoss(error) {
  return error?.status === 401 ||
    (error?.status === 403 && error.detail?.code === "access_denied");
}

export function authRequest(action, options) {
  return fetchWithTimeout(`/api/auth/${action}`, options);
}

export async function restoreSession({ signal, onRetry }) {
  // Recover the connection first. Session requests are sent only once.
  await waitForBackend({ signal, onRetry });
  return authRequest("me", { signal });
}

export function sessionRequests({ csrf, signal, onLoss }) {
  function scopedRequest(transport) {
    return async (path, options = {}) => {
      const scope = options.signal ? AbortSignal.any([options.signal, signal]) : signal;
      if (scope.aborted) throw new DOMException("Request cancelled.", "AbortError");
      try {
        const data = await transport(path, {
          ...options, csrf: options.method && !["GET", "HEAD"].includes(options.method) ? csrf : undefined, signal: scope,
        });
        if (scope.aborted) throw new DOMException("Request cancelled.", "AbortError");
        return data;
      } catch (error) {
        if (!scope.aborted && path !== "/api/health" && isSessionLoss(error)) onLoss(error);
        throw error;
      }
    };
  }

  return { read: scopedRequest(requestJson), request: scopedRequest(fetchWithTimeout) };
}
