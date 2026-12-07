// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { WakeUpLoader } from '../components/WakeUpLoader';
import { AppRoutes } from '../App';
import { AuthContext, AuthProvider, type AuthContextValue } from '../context/AuthContext';
import {
  WAKEUP_THRESHOLD_MS,
  beginWakeUpRequest,
  endWakeUpRequest,
  resetWakeUpTracker,
} from '../api/wakeupTracker';
import { DEMO_FIRMS, firmsApi } from '../api/client';
import type { AuthenticatedUser } from '../types/domain';

const SUPERADMIN_USER: AuthenticatedUser = {
  id: 'user-superadmin-1',
  email: 'prueba@superadmin.com',
  role: 'superadmin',
  full_name: 'SuperAdmin Cierre',
  firm_id: null,
  company_id: null,
};

function makeLoadingAuthContext(): AuthContextValue {
  return {
    user: null,
    loading: true,
    error: null,
    theme: 'light',
    toggleTheme: vi.fn(),
    setTheme: vi.fn(),
    isOnline: true,
    signIn: vi.fn(),
    signOut: vi.fn(),
    clearError: vi.fn(),
  };
}

describe('WakeUpLoader accessible cold-start banner', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    resetWakeUpTracker();
    document.head.innerHTML = '<meta name="theme-color" content="#f8f7f4" />';
  });

  afterEach(() => {
    cleanup();
    resetWakeUpTracker();
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('pre-mounts a polite atomic live region and remains hidden initially', () => {
    const { container } = render(<WakeUpLoader />);

    const region = container.querySelector('.wakeup-banner-region');
    expect(region).toBeInTheDocument();
    expect(region).toHaveAttribute('aria-live', 'polite');
    expect(region).toHaveAttribute('aria-atomic', 'true');
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('becomes visible with role="status", decorative spinner, and Spanish copy after 3500ms', () => {
    const { container } = render(<WakeUpLoader />);

    act(() => {
      beginWakeUpRequest();
    });

    act(() => {
      vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS - 1);
    });
    expect(screen.queryByRole('status')).toBeNull();

    act(() => {
      vi.advanceTimersByTime(1);
    });

    const status = screen.getByRole('status');
    expect(status).toBeInTheDocument();
    expect(status).toHaveClass('alert-banner', 'alert-warning', 'wakeup-banner');

    const region = container.querySelector('.wakeup-banner-region');
    expect(region).toContainElement(status);

    expect(screen.getByText('Despertando el servidor...')).toHaveClass('wakeup-banner-title');
    expect(
      screen.getByText(
        'El servidor estaba en reposo y esta iniciando. Esto puede tardar entre 20 y 50 segundos.',
      ),
    ).toHaveClass('wakeup-banner-description');

    const spinner = status.querySelector('svg.wakeup-spinner');
    expect(spinner).toBeInTheDocument();
    expect(spinner).toHaveAttribute('aria-hidden', 'true');

    const emojiRegex = /\p{Extended_Pictographic}/u;
    expect(emojiRegex.test(status.textContent ?? '')).toBe(false);
  });

  it('stays hidden when a request finishes before 3500ms', () => {
    render(<WakeUpLoader />);

    let reqId: symbol | undefined;
    act(() => {
      reqId = beginWakeUpRequest();
    });

    act(() => {
      vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS - 100);
    });
    expect(screen.queryByRole('status')).toBeNull();

    act(() => {
      endWakeUpRequest(reqId);
      vi.advanceTimersByTime(10_000);
    });
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('hides automatically only when the last active slow request completes', () => {
    render(<WakeUpLoader />);

    let req1: symbol | undefined;
    let req2: symbol | undefined;

    act(() => {
      req1 = beginWakeUpRequest();
      vi.advanceTimersByTime(1_000);
      req2 = beginWakeUpRequest();
      vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS);
    });

    expect(screen.getByRole('status')).toBeInTheDocument();

    act(() => {
      endWakeUpRequest(req1);
    });
    expect(screen.getByRole('status')).toBeInTheDocument();

    act(() => {
      endWakeUpRequest(req2);
    });
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('renders inside AppRoutes across routes without breaking SessionLoadingScreen', async () => {
    // 1. While session is hydrating, SessionLoadingScreen is the sole role="status"
    const { container } = render(
      <AuthContext.Provider value={makeLoadingAuthContext()}>
        <MemoryRouter initialEntries={['/admin']}>
          <AppRoutes />
        </MemoryRouter>
      </AuthContext.Provider>,
    );

    const statusNodesWhileLoading = screen.getAllByRole('status');
    expect(statusNodesWhileLoading).toHaveLength(1);
    expect(statusNodesWhileLoading[0]).toHaveTextContent(/Verificando sesion\.\.\./i);
    expect(container.querySelector('.wakeup-banner-region')).toBeInTheDocument();

    cleanup();

    // 2. Unauthenticated route redirects to /login with WakeUpLoader pre-mounted and reactive
    const loginView = render(
      <AuthProvider initialUser={null}>
        <MemoryRouter initialEntries={['/companies']}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>,
    );

    expect(screen.getByRole('button', { name: /Iniciar sesion/i })).toBeInTheDocument();
    expect(screen.queryByRole('status')).toBeNull();
    expect(loginView.container.querySelector('.wakeup-banner-region')).toHaveAttribute(
      'aria-live',
      'polite',
    );

    let loginReqId: symbol | undefined;
    act(() => {
      loginReqId = beginWakeUpRequest();
      vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS);
    });
    expect(screen.getByRole('status')).toHaveTextContent(/Despertando el servidor\.\.\./i);

    act(() => {
      endWakeUpRequest(loginReqId);
    });
    expect(screen.queryByRole('status')).toBeNull();

    cleanup();

    // 3. Authenticated route renders normally with WakeUpLoader mounted alongside Routes
    vi.spyOn(firmsApi, 'listFirms').mockResolvedValueOnce(DEMO_FIRMS);
    vi.spyOn(firmsApi, 'listUsers').mockResolvedValueOnce([]);

    const adminView = render(
      <AuthProvider initialUser={SUPERADMIN_USER}>
        <MemoryRouter initialEntries={['/admin']}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>,
    );

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(
      screen.getByRole('heading', { name: /Administracion de Firmas Contables/i }),
    ).toBeInTheDocument();
    expect(adminView.container.querySelector('.wakeup-banner-region')).toBeInTheDocument();
    expect(screen.queryByRole('status')).toBeNull();

    let adminReqId: symbol | undefined;
    act(() => {
      adminReqId = beginWakeUpRequest();
      vi.advanceTimersByTime(WAKEUP_THRESHOLD_MS);
    });
    expect(screen.getByRole('status')).toHaveTextContent(/Despertando el servidor\.\.\./i);

    act(() => {
      endWakeUpRequest(adminReqId);
    });
    expect(screen.queryByRole('status')).toBeNull();
  });
});
