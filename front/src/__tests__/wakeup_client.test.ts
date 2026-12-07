// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import axios, {
  AxiosError,
  AxiosHeaders,
  CanceledError,
  type AxiosAdapter,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from 'axios';
import {
  WAKEUP_THRESHOLD_MS,
  beginWakeUpRequest,
  endWakeUpRequest,
  isServerWakingUp,
  subscribeWakeUp,
  resetWakeUpTracker,
} from '../api/wakeupTracker';
import {
  apiClient,
  COLD_START_MAX_RETRIES,
  COLD_START_RETRY_DELAY_MS,
  setAuthToken,
} from '../api/client';

function makeOkResponse(config: InternalAxiosRequestConfig, data: unknown = { ok: true }): AxiosResponse {
  return {
    data,
    status: 200,
    statusText: 'OK',
    headers: new AxiosHeaders(),
    config,
  };
}

function makeHttpError(
  config: InternalAxiosRequestConfig,
  status: number,
  message = `HTTP ${status}`,
): AxiosError {
  return new AxiosError(message, AxiosError.ERR_BAD_RESPONSE, config, undefined, {
    data: { detail: message },
    status,
    statusText: message,
    headers: new AxiosHeaders(),
    config,
  });
}

describe('wakeupTracker state machine', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    resetWakeUpTracker();
  });

  afterEach(() => {
    resetWakeUpTracker();
    vi.useRealTimers();
  });

  it('stays false for requests completing under WAKEUP_THRESHOLD_MS (3500ms)', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeWakeUp(listener);

    const id = beginWakeUpRequest();
    expect(WAKEUP_THRESHOLD_MS).toBe(3_500);
    expect(isServerWakingUp()).toBe(false);

    vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS - 1);
    expect(isServerWakingUp()).toBe(false);
    expect(listener).not.toHaveBeenCalled();

    endWakeUpRequest(id);
    vi.advanceTimersByTime(10_000);
    expect(isServerWakingUp()).toBe(false);
    expect(listener).not.toHaveBeenCalled();

    unsubscribe();
  });

  it('transitions to true at >= 3500ms and clears back to false when request ends', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeWakeUp(listener);

    const id = beginWakeUpRequest();
    vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS);

    expect(isServerWakingUp()).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);

    endWakeUpRequest(id);
    expect(isServerWakingUp()).toBe(false);
    expect(listener).toHaveBeenCalledTimes(2);

    unsubscribe();
  });

  it('handles overlapping concurrent slow requests without premature reset or duplicate notifications', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeWakeUp(listener);

    const req1 = beginWakeUpRequest();
    vi.advanceTimersByTime(1_000);
    const req2 = beginWakeUpRequest();

    // At t=3500ms, req1 crosses threshold -> false -> true (1 notification)
    vi.advanceTimersByTime(2_500);
    expect(isServerWakingUp()).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);

    // At t=4500ms, req2 crosses threshold -> already true (no extra notification)
    vi.advanceTimersByTime(1_000);
    expect(isServerWakingUp()).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);

    // req1 finishes while req2 is still slow -> stays true (no notification)
    endWakeUpRequest(req1);
    expect(isServerWakingUp()).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);

    // req2 finishes -> true -> false (2nd notification)
    endWakeUpRequest(req2);
    expect(isServerWakingUp()).toBe(false);
    expect(listener).toHaveBeenCalledTimes(2);

    unsubscribe();
  });

  it('treats endWakeUpRequest as idempotent for undefined, unknown, and duplicate calls', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeWakeUp(listener);

    endWakeUpRequest(undefined);
    endWakeUpRequest(Symbol('unknown'));
    expect(isServerWakingUp()).toBe(false);
    expect(listener).not.toHaveBeenCalled();

    const id = beginWakeUpRequest();
    vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS);
    expect(isServerWakingUp()).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);

    endWakeUpRequest(id);
    endWakeUpRequest(id);
    endWakeUpRequest(id);
    expect(isServerWakingUp()).toBe(false);
    expect(listener).toHaveBeenCalledTimes(2);

    unsubscribe();
  });

  it('stops notifying after unsubscribe and clears all pending timers on resetWakeUpTracker', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeWakeUp(listener);

    beginWakeUpRequest();
    vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS);
    expect(isServerWakingUp()).toBe(true);
    expect(listener).toHaveBeenCalledTimes(1);

    unsubscribe();
    resetWakeUpTracker();
    expect(isServerWakingUp()).toBe(false);
    expect(listener).toHaveBeenCalledTimes(1);

    // Pending timer cleared by reset must not trigger later
    beginWakeUpRequest();
    resetWakeUpTracker();
    vi.advanceTimersByTime(10_000);
    expect(isServerWakingUp()).toBe(false);
  });
});

describe('apiClient wake-up interceptor & cold-start retries', () => {
  let originalAdapter: typeof apiClient.defaults.adapter;
  let originalOnLineDescriptor: PropertyDescriptor | undefined;

  beforeEach(() => {
    vi.useFakeTimers();
    resetWakeUpTracker();
    setAuthToken(null);
    originalAdapter = apiClient.defaults.adapter;
    originalOnLineDescriptor = Object.getOwnPropertyDescriptor(window.navigator, 'onLine');
    Object.defineProperty(window.navigator, 'onLine', {
      configurable: true,
      get: () => true,
    });
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
    if (originalOnLineDescriptor) {
      Object.defineProperty(window.navigator, 'onLine', originalOnLineDescriptor);
    } else {
      Object.defineProperty(window.navigator, 'onLine', {
        configurable: true,
        get: () => true,
      });
    }
    resetWakeUpTracker();
    setAuthToken(null);
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('exports expected cold-start retry constants', () => {
    expect(COLD_START_MAX_RETRIES).toBe(2);
    expect(COLD_START_RETRY_DELAY_MS).toBe(1_500);
  });

  it('triggers isServerWakingUp() at 3500ms on slow GET and clears on resolve', async () => {
    let resolveAdapter!: (value: AxiosResponse) => void;
    apiClient.defaults.adapter = vi.fn(
      () =>
        new Promise<AxiosResponse>((resolve) => {
          resolveAdapter = resolve;
        }),
    ) as unknown as AxiosAdapter;

    const promise = apiClient.get('/api/health');

    await vi.advanceTimersByTimeAsync(WAKEUP_THRESHOLD_MS - 1);
    expect(isServerWakingUp()).toBe(false);

    await vi.advanceTimersByTimeAsync(1);
    expect(isServerWakingUp()).toBe(true);

    const sentConfig = (apiClient.defaults.adapter as ReturnType<typeof vi.fn>).mock
      .calls[0][0] as InternalAxiosRequestConfig;
    resolveAdapter(makeOkResponse(sentConfig, { status: 'ok' }));

    const response = await promise;
    expect(response.data).toEqual({ status: 'ok' });
    expect(isServerWakingUp()).toBe(false);
  });

  it('triggers isServerWakingUp() at 3500ms on slow GET and clears on non-retryable reject', async () => {
    let rejectAdapter!: (reason?: unknown) => void;
    apiClient.defaults.adapter = vi.fn(
      (config: InternalAxiosRequestConfig) =>
        new Promise<AxiosResponse>((_resolve, reject) => {
          rejectAdapter = () => reject(makeHttpError(config, 500, 'Internal Server Error'));
        }),
    ) as unknown as AxiosAdapter;

    const promise = apiClient.get('/api/firms');
    const rejectionAssertion = expect(promise).rejects.toMatchObject({
      response: { status: 500 },
    });

    await vi.advanceTimersByTimeAsync(WAKEUP_THRESHOLD_MS);
    expect(isServerWakingUp()).toBe(true);

    rejectAdapter();
    await rejectionAssertion;
    expect(isServerWakingUp()).toBe(false);
  });

  it('leaks zero wake-up timers if request setup throws before dispatch', async () => {
    setAuthToken('valid-token');
    const adapterMock = vi.fn(async (config: InternalAxiosRequestConfig) => makeOkResponse(config));
    apiClient.defaults.adapter = adapterMock as unknown as AxiosAdapter;

    // 1. Failure inside our own request interceptor (header mutation throws)
    const headerSetSpy = vi
      .spyOn(AxiosHeaders.prototype, 'set')
      .mockImplementationOnce(() => {
        throw new Error('Header mutation failure');
      });

    await expect(apiClient.get('/api/firms')).rejects.toThrow('Header mutation failure');
    expect(adapterMock).not.toHaveBeenCalled();
    headerSetSpy.mockRestore();

    // 2. Failure in an earlier request interceptor with a pre-existing _wakeUpId
    const preTaggedId = beginWakeUpRequest();
    const failingInterceptorId = apiClient.interceptors.request.use((config) => {
      const tagged = config as InternalAxiosRequestConfig & { _wakeUpId?: symbol };
      tagged._wakeUpId = preTaggedId;
      return Promise.reject({ config: tagged, message: 'Upstream interceptor failure' });
    });

    try {
      await expect(apiClient.get('/api/firms')).rejects.toMatchObject({
        message: 'Upstream interceptor failure',
      });
      expect(adapterMock).not.toHaveBeenCalled();

      await vi.advanceTimersByTimeAsync(WAKEUP_THRESHOLD_MS + 5_000);
      expect(isServerWakingUp()).toBe(false);
    } finally {
      apiClient.interceptors.request.eject(failingInterceptorId);
    }
  });

  it('retries GET on 503 and succeeds while preserving the same wake-up timer across attempts', async () => {
    const seenWakeUpIds: Array<symbol | undefined> = [];
    let attempt = 0;

    apiClient.defaults.adapter = vi.fn(async (config: InternalAxiosRequestConfig) => {
      attempt += 1;
      const taggedConfig = config as InternalAxiosRequestConfig & { _wakeUpId?: symbol };
      seenWakeUpIds.push(taggedConfig._wakeUpId);

      if (attempt === 1) {
        await new Promise((resolve) => setTimeout(resolve, 2_000));
        throw makeHttpError(config, 503, 'Service Unavailable');
      }

      // Attempt 2 takes 500ms after 1500ms backoff -> total 4000ms from initial request
      await new Promise((resolve) => setTimeout(resolve, 500));
      return makeOkResponse(config, { recovered: true });
    }) as unknown as AxiosAdapter;

    const promise = apiClient.get('/api/companies');

    // Attempt 1 fails at t=2000ms (still below 3500ms)
    await vi.advanceTimersByTimeAsync(2_000);
    expect(attempt).toBe(1);
    expect(isServerWakingUp()).toBe(false);

    // At t=3500ms (end of 1500ms linear backoff), original wake-up timer fires!
    await vi.advanceTimersByTimeAsync(1_500);
    expect(attempt).toBe(2);
    expect(isServerWakingUp()).toBe(true);

    // Attempt 2 finishes at t=4000ms -> wake-up clears
    await vi.advanceTimersByTimeAsync(500);
    const response = await promise;
    expect(response.data).toEqual({ recovered: true });
    expect(isServerWakingUp()).toBe(false);
    expect(seenWakeUpIds).toHaveLength(2);
    expect(typeof seenWakeUpIds[0]).toBe('symbol');
    expect(seenWakeUpIds[0]).toBe(seenWakeUpIds[1]);
  });

  it('retries GET on network error and HEAD on 502/504 up to COLD_START_MAX_RETRIES with linear backoff', async () => {
    const timestamps: number[] = [];
    let attempts = 0;

    apiClient.defaults.adapter = vi.fn(async (config: InternalAxiosRequestConfig) => {
      attempts += 1;
      timestamps.push(Date.now());
      if (attempts === 1) {
        throw new AxiosError('Network Error', AxiosError.ERR_NETWORK, config);
      }
      if (attempts === 2) {
        throw makeHttpError(config, 504, 'Gateway Timeout');
      }
      throw makeHttpError(config, 502, 'Bad Gateway');
    }) as unknown as AxiosAdapter;

    const promise = apiClient.head('/api/health');
    const rejectionAssertion = expect(promise).rejects.toMatchObject({
      response: { status: 502 },
    });

    // Attempt 1 immediate -> backoff 1500ms -> Attempt 2 -> backoff 3000ms -> Attempt 3 -> final reject
    await vi.advanceTimersByTimeAsync(COLD_START_RETRY_DELAY_MS - 1);
    expect(attempts).toBe(1);

    await vi.advanceTimersByTimeAsync(1);
    expect(attempts).toBe(2);

    await vi.advanceTimersByTimeAsync(COLD_START_RETRY_DELAY_MS * 2 - 1);
    expect(attempts).toBe(2);

    await vi.advanceTimersByTimeAsync(1);
    await rejectionAssertion;

    expect(attempts).toBe(COLD_START_MAX_RETRIES + 1);
    expect(timestamps[1] - timestamps[0]).toBe(COLD_START_RETRY_DELAY_MS);
    expect(timestamps[2] - timestamps[1]).toBe(COLD_START_RETRY_DELAY_MS * 2);
    expect(isServerWakingUp()).toBe(false);
  });

  it('aborts immediately during retry backoff, clears _wakeUpId, and does NOT invoke a 2nd adapter call', async () => {
    const controller = new AbortController();
    const adapterMock = vi.fn(async (config: InternalAxiosRequestConfig) => {
      throw makeHttpError(config, 503, 'Service Unavailable');
    });
    apiClient.defaults.adapter = adapterMock as unknown as AxiosAdapter;

    const promise = apiClient.get('/api/firms', { signal: controller.signal });
    let settledError: unknown = null;
    const trackedPromise = promise.catch((err) => {
      settledError = err;
    });

    // Let attempt 1 reject and enter the 1500ms backoff sleep
    await vi.advanceTimersByTimeAsync(500);
    expect(adapterMock).toHaveBeenCalledTimes(1);
    expect(settledError).toBeNull();

    // Abort mid-backoff
    controller.abort();
    await trackedPromise;

    expect(settledError).not.toBeNull();
    expect(
      axios.isCancel(settledError) ||
        (settledError as Partial<AxiosError>).code === AxiosError.ERR_CANCELED,
    ).toBe(true);
    expect(isServerWakingUp()).toBe(false);

    // Advance well past backoff and wake-up threshold: no 2nd adapter call, no leaked timer
    await vi.advanceTimersByTimeAsync(10_000);
    expect(adapterMock).toHaveBeenCalledTimes(1);
    expect(isServerWakingUp()).toBe(false);
  });

  it('NEVER retries POST, PATCH, PUT, or DELETE on 502, 503, 504, or network error', async () => {
    const adapterMock = vi.fn(async (config: InternalAxiosRequestConfig) => {
      const status = (config.headers.get('X-Test-Status') as number | string | undefined) ?? 503;
      if (status === 'NETWORK') {
        throw new AxiosError('Network Error', AxiosError.ERR_NETWORK, config);
      }
      throw makeHttpError(config, Number(status));
    });
    apiClient.defaults.adapter = adapterMock as unknown as AxiosAdapter;

    await expect(
      apiClient.post('/api/statements/process', { x: 1 }, { headers: { 'X-Test-Status': '502' } }),
    ).rejects.toMatchObject({ response: { status: 502 } });
    await expect(
      apiClient.post('/api/statements/process', { x: 1 }, { headers: { 'X-Test-Status': '503' } }),
    ).rejects.toMatchObject({ response: { status: 503 } });
    await expect(
      apiClient.post('/api/statements/process', { x: 1 }, { headers: { 'X-Test-Status': '504' } }),
    ).rejects.toMatchObject({ response: { status: 504 } });
    await expect(
      apiClient.patch('/api/firms/1', { name: 'A' }, { headers: { 'X-Test-Status': '503' } }),
    ).rejects.toMatchObject({ response: { status: 503 } });
    await expect(
      apiClient.put('/api/firms/1', { name: 'A' }, { headers: { 'X-Test-Status': '503' } }),
    ).rejects.toMatchObject({ response: { status: 503 } });
    await expect(
      apiClient.delete('/api/firms/1', { headers: { 'X-Test-Status': 'NETWORK' } }),
    ).rejects.toMatchObject({ code: AxiosError.ERR_NETWORK });

    expect(adapterMock).toHaveBeenCalledTimes(6);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(isServerWakingUp()).toBe(false);
  });

  it('NEVER retries GET on ERR_CANCELED, ECONNABORTED, ETIMEDOUT, or offline navigator state', async () => {
    const adapterMock = vi.fn(async (config: InternalAxiosRequestConfig) => {
      const mode = String(config.headers.get('X-Test-Mode') ?? '');
      if (mode === 'ERR_CANCELED') {
        throw new CanceledError('canceled', config);
      }
      if (mode === 'ECONNABORTED') {
        throw new AxiosError('timeout of 60000ms exceeded', AxiosError.ECONNABORTED, config);
      }
      if (mode === 'ETIMEDOUT') {
        throw new AxiosError('ETIMEDOUT', AxiosError.ETIMEDOUT, config);
      }
      throw new AxiosError('Network Error', AxiosError.ERR_NETWORK, config);
    });
    apiClient.defaults.adapter = adapterMock as unknown as AxiosAdapter;

    await expect(
      apiClient.get('/api/firms', { headers: { 'X-Test-Mode': 'ERR_CANCELED' } }),
    ).rejects.toMatchObject({ code: AxiosError.ERR_CANCELED });

    await expect(
      apiClient.get('/api/firms', { headers: { 'X-Test-Mode': 'ECONNABORTED' } }),
    ).rejects.toMatchObject({ code: AxiosError.ECONNABORTED });

    await expect(
      apiClient.get('/api/firms', { headers: { 'X-Test-Mode': 'ETIMEDOUT' } }),
    ).rejects.toMatchObject({ code: AxiosError.ETIMEDOUT });

    Object.defineProperty(window.navigator, 'onLine', {
      configurable: true,
      get: () => false,
    });

    await expect(
      apiClient.get('/api/firms', { headers: { 'X-Test-Mode': 'OFFLINE' } }),
    ).rejects.toMatchObject({ code: AxiosError.ERR_NETWORK });

    expect(adapterMock).toHaveBeenCalledTimes(4);
    await vi.advanceTimersByTimeAsync(10_000);
    expect(isServerWakingUp()).toBe(false);
  });
});
