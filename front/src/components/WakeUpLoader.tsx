import { useSyncExternalStore } from 'react';
import { Loader2 } from 'lucide-react';
import { isServerWakingUp, subscribeWakeUp } from '../api/wakeupTracker';

export function WakeUpLoader() {
  const isWakingUp = useSyncExternalStore(
    subscribeWakeUp,
    isServerWakingUp,
    () => false,
  );

  return (
    <div className="wakeup-banner-region" aria-live="polite" aria-atomic="true">
      {isWakingUp && (
        <div className="alert-banner alert-warning wakeup-banner" role="status">
          <Loader2
            className="wakeup-spinner"
            size={18}
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <div className="wakeup-banner-content">
            <strong className="wakeup-banner-title">Despertando el servidor...</strong>
            <p className="wakeup-banner-description">
              El servidor estaba en reposo y esta iniciando. Esto puede tardar entre 20 y 50
              segundos.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

export default WakeUpLoader;
