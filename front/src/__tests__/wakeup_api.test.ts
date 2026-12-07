import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ScheduleMetadata } from '@vercel/schedules';
import vercelConfig from '../../vercel.json';
import {
  POST,
  WAKEUP_MAX_AGE_MS,
  WAKEUP_MAX_ATTEMPTS,
  WAKEUP_RETRY_DELAY_MS,
  WAKEUP_TIMEOUT_MS,
  executeWakeupSchedule,
  isStaleExecution,
  pingRenderHealth,
  resolveRenderApiUrl,
} from '../../api/wakeup';

interface VercelConfigShape {
  $schema?: string;
  rewrites?: Array<{ source: string; destination: string }>;
  functions?: Record<
    string,
    {
      maxDuration?: number;
      experimentalTriggers?: Array<{ type: string }>;
    }
  >;
  schedules?: Record<
    string,
    {
      schedule: string;
      timezone?: string;
      function?: string;
      jitter?: number;
    }
  >;
}

function makeMetadata(overrides: Partial<ScheduleMetadata> = {}): ScheduleMetadata {
  return {
    scheduleId: 'sched-123',
    executionId: 'exec-456',
    name: 'render-wakeup-morning',
    namespace: 'default',
    scheduledAt: new Date('2026-12-07T11:00:00.000Z'),
    source: 'static',
    expression: '0 7 * * *',
    ...overrides,
  };
}

function makeScheduleRequest(scheduledAtIso: string, name = 'render-wakeup-morning'): Request {
  return new Request('https://internal.vercel.local/api/wakeup', {
    method: 'POST',
    headers: {
      'ce-specversion': '1.0',
      'ce-type': 'com.vercel.schedule.v1beta',
      'ce-source': 'https://vercel-schedules.com',
      'ce-id': 'exec-789',
      'ce-vssscheduledat': scheduledAtIso,
      'ce-vssscheduleid': 'sched-123',
      'ce-vssschedulename': name,
      'ce-vssnamespace': 'default',
      'ce-vssschedulesource': 'static',
      'ce-vssexpression': '0 7 * * *',
    },
  });
}

describe('wakeup scheduled function constants', () => {
  it('defines expected retry, timeout, delay, and staleness constants', () => {
    expect(WAKEUP_MAX_ATTEMPTS).toBe(2);
    expect(WAKEUP_TIMEOUT_MS).toBe(25_000);
    expect(WAKEUP_RETRY_DELAY_MS).toBe(3_000);
    expect(WAKEUP_MAX_AGE_MS).toBe(30 * 60_000);
  });
});

describe('resolveRenderApiUrl', () => {
  it('prefers RENDER_API_URL over VITE_API_BASE_URL and strips trailing slashes', () => {
    const resolved = resolveRenderApiUrl({
      RENDER_API_URL: '  https://cierre-contable-api.onrender.com///  ',
      VITE_API_BASE_URL: 'https://fallback.example.com/',
    });
    expect(resolved).toBe('https://cierre-contable-api.onrender.com');
  });

  it('falls back to VITE_API_BASE_URL when RENDER_API_URL is unset or whitespace', () => {
    expect(
      resolveRenderApiUrl({
        RENDER_API_URL: '   ',
        VITE_API_BASE_URL: 'http://localhost:8000/',
      })
    ).toBe('http://localhost:8000');

    expect(
      resolveRenderApiUrl({
        VITE_API_BASE_URL: 'https://cierre-contable-api.onrender.com',
      })
    ).toBe('https://cierre-contable-api.onrender.com');
  });

  it('throws descriptive [ERROR] for missing, malformed, or non-HTTP(S) URLs', () => {
    expect(() => resolveRenderApiUrl({})).toThrow('[ERROR]');
    expect(() => resolveRenderApiUrl({ RENDER_API_URL: '   ' })).toThrow('[ERROR]');
    expect(() => resolveRenderApiUrl({ RENDER_API_URL: 'not-a-valid-url' })).toThrow('[ERROR]');
    expect(() => resolveRenderApiUrl({ RENDER_API_URL: 'ftp://example.com' })).toThrow('[ERROR]');
    expect(() => resolveRenderApiUrl({ RENDER_API_URL: 'javascript:alert(1)' })).toThrow('[ERROR]');
  });
});

describe('isStaleExecution', () => {
  it('returns false when scheduledAt is within 30 minutes of nowMs', () => {
    const scheduledAt = new Date('2026-12-07T11:00:00.000Z');
    const nowMs = scheduledAt.getTime();

    expect(isStaleExecution(scheduledAt, nowMs)).toBe(false);
    expect(isStaleExecution(scheduledAt, nowMs + 15 * 60_000)).toBe(false);
    expect(isStaleExecution(scheduledAt, nowMs + WAKEUP_MAX_AGE_MS)).toBe(false);
    expect(isStaleExecution(scheduledAt, nowMs - 60_000)).toBe(false);
  });

  it('returns true when scheduledAt is older than 30 minutes', () => {
    const scheduledAt = new Date('2026-12-07T11:00:00.000Z');
    const nowMs = scheduledAt.getTime() + WAKEUP_MAX_AGE_MS + 1;

    expect(isStaleExecution(scheduledAt, nowMs)).toBe(true);
  });
});

describe('pingRenderHealth', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('succeeds on the first 200 response without sleeping', async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
    );
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();

    const result = await pingRenderHealth({
      baseUrl: 'https://cierre-contable-api.onrender.com',
      fetchImpl,
      sleepImpl,
    });

    expect(result).toEqual({ ok: true, attempts: 1, status: 200 });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    expect(fetchImpl.mock.calls[0]?.[0]).toBe('https://cierre-contable-api.onrender.com/api/health');
    expect(fetchImpl.mock.calls[0]?.[1]?.method).toBe('GET');
    expect(sleepImpl).not.toHaveBeenCalled();
  });

  it('retries once after 503 and succeeds on the second 200 response', async () => {
    const fetchImpl = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response('booting', { status: 503 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: 'ok' }), { status: 200 }));
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();

    const result = await pingRenderHealth({
      baseUrl: 'https://cierre-contable-api.onrender.com',
      fetchImpl,
      sleepImpl,
    });

    expect(result).toEqual({ ok: true, attempts: 2, status: 200 });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(sleepImpl).toHaveBeenCalledTimes(1);
    expect(sleepImpl).toHaveBeenCalledWith(WAKEUP_RETRY_DELAY_MS);
  });

  it('retries once after a network or abort error and succeeds on the second attempt', async () => {
    const abortError = new DOMException('Aborted', 'AbortError');
    const fetchImpl = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(abortError)
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: 'ok' }), { status: 200 }));
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();

    const result = await pingRenderHealth({
      baseUrl: 'https://cierre-contable-api.onrender.com',
      fetchImpl,
      sleepImpl,
    });

    expect(result).toEqual({ ok: true, attempts: 2, status: 200 });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(sleepImpl).toHaveBeenCalledTimes(1);
    expect(sleepImpl).toHaveBeenCalledWith(WAKEUP_RETRY_DELAY_MS);
  });

  it('returns failure after two consecutive 502 responses', async () => {
    const fetchImpl = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response('bad gateway', { status: 502 }))
      .mockResolvedValueOnce(new Response('bad gateway', { status: 502 }));
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();

    const result = await pingRenderHealth({
      baseUrl: 'https://cierre-contable-api.onrender.com',
      fetchImpl,
      sleepImpl,
    });

    expect(result).toMatchObject({ ok: false, attempts: 2, status: 502 });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(sleepImpl).toHaveBeenCalledTimes(1);
  });

  it('fails fast on 404 without retrying', async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      new Response('not found', { status: 404 })
    );
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();

    const result = await pingRenderHealth({
      baseUrl: 'https://cierre-contable-api.onrender.com/',
      fetchImpl,
      sleepImpl,
    });

    expect(result).toMatchObject({ ok: false, attempts: 1, status: 404 });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    expect(fetchImpl.mock.calls[0]?.[0]).toBe('https://cierre-contable-api.onrender.com/api/health');
    expect(sleepImpl).not.toHaveBeenCalled();
  });

  it('retries on 504 gateway timeout and succeeds on second attempt', async () => {
    const fetchImpl = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(new Response('gateway timeout', { status: 504 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: 'ok' }), { status: 200 }));
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();

    const result = await pingRenderHealth({
      baseUrl: 'https://cierre-contable-api.onrender.com',
      fetchImpl,
      sleepImpl,
    });

    expect(result).toEqual({ ok: true, attempts: 2, status: 200 });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(sleepImpl).toHaveBeenCalledTimes(1);
  });

  it('aborts a hung fetch on timeout and clears timeout timers', async () => {
    vi.useFakeTimers();
    const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout');
    let observedAborted = false;

    const fetchImpl = vi.fn<typeof fetch>((_input, init) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener(
          'abort',
          () => {
            observedAborted = Boolean(init.signal?.aborted);
            reject(new DOMException('The operation was aborted.', 'AbortError'));
          },
          { once: true }
        );
      });
    });
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();

    const promise = pingRenderHealth({
      baseUrl: 'https://cierre-contable-api.onrender.com',
      maxAttempts: 1,
      timeoutMs: WAKEUP_TIMEOUT_MS,
      fetchImpl,
      sleepImpl,
    });

    await vi.advanceTimersByTimeAsync(WAKEUP_TIMEOUT_MS);
    const result = await promise;

    expect(observedAborted).toBe(true);
    expect(result.ok).toBe(false);
    expect(result.attempts).toBe(1);
    expect(result.error).toContain('timed out');
    expect(clearTimeoutSpy).toHaveBeenCalled();
  });
});

describe('executeWakeupSchedule and POST handleSchedule handler', () => {
  beforeEach(() => {
    vi.spyOn(console, 'info').mockImplementation(() => {});
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('skips stale execution cleanly without calling fetch', async () => {
    const fetchImpl = vi.fn<typeof fetch>();
    const scheduledAt = new Date('2026-12-07T11:00:00.000Z');
    const nowMs = scheduledAt.getTime() + WAKEUP_MAX_AGE_MS + 5_000;

    await expect(
      executeWakeupSchedule(makeMetadata({ scheduledAt }), {
        env: { RENDER_API_URL: 'https://cierre-contable-api.onrender.com' },
        nowMs,
        fetchImpl,
      })
    ).resolves.toBeUndefined();

    expect(fetchImpl).not.toHaveBeenCalled();
    expect(console.info).toHaveBeenCalledWith(expect.stringContaining('[INFO]'));
  });

  it('throws an error and logs [ERROR] when pingRenderHealth fails', async () => {
    const fetchImpl = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response('bad gateway', { status: 502 }));
    const sleepImpl = vi.fn<(ms: number) => Promise<void>>().mockResolvedValue();
    const scheduledAt = new Date('2026-12-07T11:00:00.000Z');

    await expect(
      executeWakeupSchedule(makeMetadata({ scheduledAt }), {
        env: { RENDER_API_URL: 'https://cierre-contable-api.onrender.com' },
        nowMs: scheduledAt.getTime() + 1_000,
        fetchImpl,
        sleepImpl,
      })
    ).rejects.toThrow('[ERROR]');

    expect(console.error).toHaveBeenCalledWith(expect.stringContaining('[ERROR]'));
  });

  it('throws an error and logs [ERROR] when Render URL env vars are missing', async () => {
    const fetchImpl = vi.fn<typeof fetch>();
    const scheduledAt = new Date('2026-12-07T11:00:00.000Z');

    await expect(
      executeWakeupSchedule(makeMetadata({ scheduledAt }), {
        env: {},
        nowMs: scheduledAt.getTime() + 1_000,
        fetchImpl,
      })
    ).rejects.toThrow('[ERROR]');

    expect(fetchImpl).not.toHaveBeenCalled();
    expect(console.error).toHaveBeenCalledWith(expect.stringContaining('[ERROR]'));
  });

  it('POST returns 200 without calling fetch on stale CloudEvent schedule delivery', async () => {
    vi.stubEnv('RENDER_API_URL', 'https://cierre-contable-api.onrender.com');
    const fetchStub = vi.fn<typeof fetch>();
    vi.stubGlobal('fetch', fetchStub);

    const staleScheduledAt = new Date(Date.now() - WAKEUP_MAX_AGE_MS - 60_000).toISOString();
    const response = await POST(makeScheduleRequest(staleScheduledAt));

    expect(response.status).toBe(200);
    expect(fetchStub).not.toHaveBeenCalled();
  });

  it('POST returns 200 on fresh CloudEvent when Render /api/health succeeds', async () => {
    vi.useFakeTimers();
    const baseTime = new Date('2026-12-07T11:00:10.000Z');
    vi.setSystemTime(baseTime);

    vi.stubEnv('RENDER_API_URL', 'https://cierre-contable-api.onrender.com/');
    const fetchStub = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
    );
    vi.stubGlobal('fetch', fetchStub);

    const response = await POST(makeScheduleRequest('2026-12-07T11:00:00.000Z'));

    expect(response.status).toBe(200);
    expect(fetchStub).toHaveBeenCalledTimes(1);
    expect(fetchStub.mock.calls[0]?.[0]).toBe('https://cierre-contable-api.onrender.com/api/health');
  });

  it('POST rejects (triggering Vercel 500 failure) when Render fails all attempts', async () => {
    vi.useFakeTimers();
    const baseTime = new Date('2026-12-07T11:00:10.000Z');
    vi.setSystemTime(baseTime);

    vi.stubEnv('RENDER_API_URL', 'https://cierre-contable-api.onrender.com');
    const fetchStub = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response('unavailable', { status: 503 }));
    vi.stubGlobal('fetch', fetchStub);

    const request = makeScheduleRequest('2026-12-07T11:00:00.000Z');
    const postPromise = POST(request);
    const rejectionAssertion = expect(postPromise).rejects.toThrow('[ERROR]');

    await vi.advanceTimersByTimeAsync(WAKEUP_RETRY_DELAY_MS);
    await rejectionAssertion;
    expect(fetchStub).toHaveBeenCalledTimes(2);
  });
});

describe('front/vercel.json schedule configuration', () => {
  const config = vercelConfig as unknown as VercelConfigShape;

  it('declares schema, schedule/v1beta trigger with maxDuration 60, and excludes /api/ from SPA rewrite', () => {
    expect(config.$schema).toBe('https://openapi.vercel.sh/vercel.json');
    expect(config.functions?.['api/wakeup.ts']).toEqual({
      maxDuration: 60,
      experimentalTriggers: [{ type: 'schedule/v1beta' }],
    });

    expect(config.rewrites).toEqual([
      {
        source: '/((?!api/).*)',
        destination: '/index.html',
      },
    ]);

    const rewriteRegex = new RegExp(`^${config.rewrites?.[0]?.source ?? ''}$`);
    expect(rewriteRegex.test('/companies')).toBe(true);
    expect(rewriteRegex.test('/api/wakeup')).toBe(false);
    expect(rewriteRegex.test('/api/health')).toBe(false);
  });

  it('defines morning and midday VET schedules without jitter', () => {
    const morning = config.schedules?.['render-wakeup-morning'];
    const midday = config.schedules?.['render-wakeup-midday'];

    expect(morning).toEqual({
      schedule: '0 7 * * *',
      timezone: 'America/Caracas',
      function: 'api/wakeup',
    });
    expect(midday).toEqual({
      schedule: '0 13 * * *',
      timezone: 'America/Caracas',
      function: 'api/wakeup',
    });

    expect(morning).not.toHaveProperty('jitter');
    expect(midday).not.toHaveProperty('jitter');
  });
});
