export const WAKEUP_THRESHOLD_MS = 3_500;

const pendingTimers = new Map<symbol, ReturnType<typeof setTimeout>>();
const slowRequests = new Set<symbol>();
const listeners = new Set<() => void>();

function notifyListeners(): void {
  listeners.forEach((listener) => {
    listener();
  });
}

export function isServerWakingUp(): boolean {
  return slowRequests.size > 0;
}

export function beginWakeUpRequest(thresholdMs: number = WAKEUP_THRESHOLD_MS): symbol {
  const id = Symbol('wakeup-request');
  const timer = setTimeout(() => {
    pendingTimers.delete(id);
    const wasWakingUp = slowRequests.size > 0;
    slowRequests.add(id);
    if (!wasWakingUp && slowRequests.size > 0) {
      notifyListeners();
    }
  }, thresholdMs);

  pendingTimers.set(id, timer);
  return id;
}

export function endWakeUpRequest(id: symbol | undefined): void {
  if (!id) {
    return;
  }

  const timer = pendingTimers.get(id);
  if (timer !== undefined) {
    clearTimeout(timer);
    pendingTimers.delete(id);
  }

  const wasWakingUp = slowRequests.size > 0;
  if (!slowRequests.delete(id)) {
    return;
  }

  if (wasWakingUp && slowRequests.size === 0) {
    notifyListeners();
  }
}

export function subscribeWakeUp(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function resetWakeUpTracker(): void {
  pendingTimers.forEach((timer) => {
    clearTimeout(timer);
  });
  pendingTimers.clear();

  const wasWakingUp = slowRequests.size > 0;
  slowRequests.clear();
  if (wasWakingUp) {
    notifyListeners();
  }
}
