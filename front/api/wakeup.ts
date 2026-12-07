import { handleSchedule, type ScheduleMetadata } from '@vercel/schedules';

export const WAKEUP_MAX_ATTEMPTS = 2;
export const WAKEUP_TIMEOUT_MS = 25_000;
export const WAKEUP_RETRY_DELAY_MS = 3_000;
export const WAKEUP_MAX_AGE_MS = 30 * 60_000;

const RETRYABLE_STATUS_CODES = new Set([502, 503, 504]);

export interface PingRenderOptions {
  baseUrl: string;
  maxAttempts?: number;
  timeoutMs?: number;
  retryDelayMs?: number;
  fetchImpl?: typeof fetch;
  sleepImpl?: (ms: number) => Promise<void>;
}

export interface WakeupResult {
  ok: boolean;
  attempts: number;
  status?: number;
  error?: string;
}

export interface WakeupScheduleDeps {
  env?: Record<string, string | undefined>;
  nowMs?: number;
  maxAgeMs?: number;
  maxAttempts?: number;
  timeoutMs?: number;
  retryDelayMs?: number;
  fetchImpl?: typeof fetch;
  sleepImpl?: (ms: number) => Promise<void>;
}

function readRuntimeEnv(): Record<string, string | undefined> {
  const runtimeGlobal = globalThis as typeof globalThis & {
    process?: { env?: Record<string, string | undefined> };
  };
  return runtimeGlobal.process?.env ?? {};
}

function defaultSleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

/**
 * Resolves and validates the Render backend base URL from runtime environment variables.
 */
export function resolveRenderApiUrl(env: Record<string, string | undefined>): string {
  const candidate = env.RENDER_API_URL?.trim() || env.VITE_API_BASE_URL?.trim() || '';
  if (!candidate) {
    throw new Error('[ERROR] Missing RENDER_API_URL or VITE_API_BASE_URL environment variable.');
  }

  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    throw new Error(`[ERROR] Invalid Render API URL: "${candidate}".`);
  }

  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
    throw new Error(
      `[ERROR] Unsupported Render API URL protocol "${parsed.protocol}"; expected http: or https:.`
    );
  }

  return parsed.toString().replace(/\/+$/, '');
}

/**
 * Returns true when a delayed schedule delivery is older than the allowed staleness window.
 */
export function isStaleExecution(
  scheduledAt: Date,
  nowMs: number = Date.now(),
  maxAgeMs: number = WAKEUP_MAX_AGE_MS
): boolean {
  const scheduledMs = scheduledAt.getTime();
  if (!Number.isFinite(scheduledMs)) {
    return false;
  }
  return nowMs - scheduledMs > maxAgeMs;
}

/**
 * Pings Render's /api/health endpoint with bounded timeout and retry on transient cold-start failures.
 */
export async function pingRenderHealth(options: PingRenderOptions): Promise<WakeupResult> {
  const baseUrl = options.baseUrl.replace(/\/+$/, '');
  const healthUrl = `${baseUrl}/api/health`;
  const maxAttempts = Math.max(1, options.maxAttempts ?? WAKEUP_MAX_ATTEMPTS);
  const timeoutMs = options.timeoutMs ?? WAKEUP_TIMEOUT_MS;
  const retryDelayMs = options.retryDelayMs ?? WAKEUP_RETRY_DELAY_MS;
  const fetchImpl = options.fetchImpl ?? fetch;
  const sleepImpl = options.sleepImpl ?? defaultSleep;

  let lastStatus: number | undefined;
  let lastError: string | undefined;

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);

    try {
      const response = await fetchImpl(healthUrl, {
        method: 'GET',
        headers: { Accept: 'application/json' },
        signal: controller.signal,
      });

      if (response.ok) {
        return {
          ok: true,
          attempts: attempt,
          status: response.status,
        };
      }

      lastStatus = response.status;
      lastError = `HTTP ${response.status}`;

      if (!RETRYABLE_STATUS_CODES.has(response.status)) {
        return {
          ok: false,
          attempts: attempt,
          status: response.status,
          error: lastError,
        };
      }
    } catch (err) {
      lastStatus = undefined;
      if (timedOut) {
        lastError = `Request timed out after ${timeoutMs}ms`;
      } else {
        lastError = err instanceof Error ? err.message : String(err);
      }
    } finally {
      clearTimeout(timer);
    }

    if (attempt < maxAttempts) {
      console.warn(
        `[WARN] Render health ping attempt ${attempt}/${maxAttempts} failed (${lastError}); retrying in ${retryDelayMs}ms.`
      );
      await sleepImpl(retryDelayMs);
    }
  }

  return {
    ok: false,
    attempts: maxAttempts,
    status: lastStatus,
    error: lastError,
  };
}

/**
 * Executes the scheduled Render backend wake-up check, skipping stale deliveries and failing loudly on error.
 */
export async function executeWakeupSchedule(
  metadata: ScheduleMetadata,
  deps: WakeupScheduleDeps = {}
): Promise<void> {
  if (isStaleExecution(metadata.scheduledAt, deps.nowMs, deps.maxAgeMs)) {
    console.info(
      `[INFO] Skipping stale wakeup schedule "${metadata.name}" (executionId=${metadata.executionId}, scheduledAt=${metadata.scheduledAt.toISOString()}).`
    );
    return;
  }

  let baseUrl: string;
  try {
    baseUrl = resolveRenderApiUrl(deps.env ?? readRuntimeEnv());
  } catch (err) {
    const message = err instanceof Error ? err.message : `[ERROR] ${String(err)}`;
    console.error(message);
    throw err instanceof Error ? err : new Error(message);
  }

  console.info(
    `[INFO] Executing wakeup schedule "${metadata.name}" (executionId=${metadata.executionId}, target=${baseUrl}/api/health).`
  );

  const result = await pingRenderHealth({
    baseUrl,
    maxAttempts: deps.maxAttempts,
    timeoutMs: deps.timeoutMs,
    retryDelayMs: deps.retryDelayMs,
    fetchImpl: deps.fetchImpl,
    sleepImpl: deps.sleepImpl,
  });

  if (!result.ok) {
    const message = `[ERROR] Wakeup ping failed for "${metadata.name}" (executionId=${metadata.executionId}) after ${result.attempts} attempt(s): ${result.error ?? 'unknown error'}.`;
    console.error(message);
    throw new Error(message);
  }

  console.info(
    `[INFO] Wakeup ping succeeded for "${metadata.name}" (executionId=${metadata.executionId}) on attempt ${result.attempts} with status ${result.status ?? 200}.`
  );
}

export const POST = handleSchedule(async (metadata) => {
  await executeWakeupSchedule(metadata);
});
