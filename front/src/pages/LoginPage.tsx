import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Eye,
  EyeOff,
  FileSpreadsheet,
  Loader2,
  Moon,
  Sun,
  WifiOff,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import type { UserRole } from '../types/domain';

export function LoginPage() {
  const { signIn, theme, toggleTheme, isOnline, error: authError, clearError } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const visibleError = localError || authError;

  function routeByRole(role: UserRole): string {
    return role === 'superadmin' ? '/admin' : '/companies';
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLocalError(null);
    clearError();

    const cleanEmail = email.trim();
    if (!cleanEmail || !password) {
      setLocalError('Ingrese su correo electronico y contrasena.');
      return;
    }

    setIsSubmitting(true);
    try {
      const authenticated = await signIn(cleanEmail, password);
      navigate(routeByRole(authenticated.role));
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'No se pudo iniciar sesion. Intente nuevamente.';
      setLocalError(message);
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main
      style={{
        minHeight: '100vh',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        alignItems: 'center',
        padding: 'var(--space-6) var(--space-4)',
        backgroundColor: 'var(--bg-app)',
      }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: '440px',
          display: 'flex',
          flexDirection: 'column',
          gap: 'var(--space-4)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <button
            type="button"
            className="icon-btn"
            onClick={toggleTheme}
            aria-label="Cambiar tema"
            title={theme === 'dark' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'}
          >
            {theme === 'dark' ? (
              <Sun size={18} strokeWidth={1.75} aria-hidden="true" />
            ) : (
              <Moon size={18} strokeWidth={1.75} aria-hidden="true" />
            )}
          </button>
        </div>

        {!isOnline && (
          <div className="alert-banner alert-error" role="alert">
            <WifiOff size={18} strokeWidth={1.75} aria-hidden="true" />
            <span>
              Sin conexion a internet. Verifique su red antes de autenticar su cuenta.
            </span>
          </div>
        )}

        <section
          aria-labelledby="login-heading"
          style={{
            backgroundColor: 'var(--bg-surface)',
            border: '1px solid var(--border-default)',
            borderRadius: 'var(--radius-xl)',
            padding: 'var(--space-6)',
            boxShadow: 'var(--shadow-md)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 'var(--space-3)',
              marginBottom: 'var(--space-5)',
            }}
          >
            <div
              style={{
                width: '44px',
                height: '44px',
                borderRadius: 'var(--radius-lg)',
                backgroundColor: 'var(--accent-primary)',
                color: 'var(--text-on-accent)',
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <FileSpreadsheet size={22} strokeWidth={1.75} aria-hidden="true" />
            </div>
            <div>
              <h1 id="login-heading">Cierre Contable</h1>
              <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}>
                Conciliacion Bancaria y Fiscal Venezolana
              </p>
            </div>
          </div>

          {visibleError && (
            <div
              className="alert-banner alert-error"
              role="alert"
              style={{ marginBottom: 'var(--space-4)' }}
            >
              <span>{visibleError}</span>
            </div>
          )}

          <form
            onSubmit={(event) => void handleSubmit(event)}
            noValidate
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: 'var(--space-4)',
            }}
          >
            <div>
              <label htmlFor="login-email" className="label">
                Correo electronico
              </label>
              <input
                id="login-email"
                name="email"
                type="email"
                className="input"
                autoComplete="email"
                placeholder="contador@firma.ve"
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value);
                  if (localError) setLocalError(null);
                  if (authError) clearError();
                }}
                disabled={isSubmitting}
                required
              />
            </div>

            <div>
              <label htmlFor="login-password" className="label">
                Contrasena
              </label>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  className="input"
                  autoComplete="current-password"
                  placeholder="Ingrese su contrasena"
                  value={password}
                  onChange={(event) => {
                    setPassword(event.target.value);
                    if (localError) setLocalError(null);
                    if (authError) clearError();
                  }}
                  disabled={isSubmitting}
                  required
                />
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Ocultar contrasena' : 'Mostrar contrasena'}
                  aria-pressed={showPassword}
                  disabled={isSubmitting}
                >
                  {showPassword ? (
                    <EyeOff size={18} strokeWidth={1.75} aria-hidden="true" />
                  ) : (
                    <Eye size={18} strokeWidth={1.75} aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={isSubmitting}
              style={{ width: '100%', minHeight: '42px' }}
            >
              {isSubmitting ? (
                <>
                  <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                  <span>Iniciando sesion...</span>
                </>
              ) : (
                <span>Iniciar sesion</span>
              )}
            </button>
          </form>
        </section>
      </div>
    </main>
  );
}

export default LoginPage;
