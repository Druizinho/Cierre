import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import { isSupabaseConfigured, setAuthToken, supabase } from '../api/client';
import { syncThemeColorMeta } from '../utils/formatters';
import type { AuthenticatedUser, ThemeMode, UserRole } from '../types/domain';

const THEME_STORAGE_KEY = 'cierre_theme';

export interface AuthContextValue {
  user: AuthenticatedUser | null;
  loading: boolean;
  error: string | null;
  theme: ThemeMode;
  toggleTheme: () => void;
  setTheme: (next: ThemeMode) => void;
  isOnline: boolean;
  signIn: (email: string, password: string) => Promise<AuthenticatedUser>;
  signOut: () => Promise<void>;
  clearError: () => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

function readInitialTheme(): ThemeMode {
  if (typeof window === 'undefined') {
    return 'light';
  }
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return stored === 'dark' ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

async function fetchUserProfile(
  userId: string,
  email: string | null,
): Promise<AuthenticatedUser> {
  const { data, error } = await supabase
    .from('user_profiles')
    .select('id, role, full_name, firm_id, company_id')
    .eq('id', userId)
    .single();

  if (error || !data) {
    throw new Error('No se pudo cargar el perfil del usuario autenticado.');
  }

  return {
    id: String(data.id),
    email,
    role: data.role as UserRole,
    full_name: data.full_name ?? null,
    firm_id: data.firm_id ?? null,
    company_id: data.company_id ?? null,
  };
}

export function AuthProvider({
  children,
  initialUser,
}: {
  children: ReactNode;
  initialUser?: AuthenticatedUser | null;
}) {
  const [user, setUser] = useState<AuthenticatedUser | null>(() =>
    initialUser !== undefined ? initialUser : null,
  );
  const [loading, setLoading] = useState<boolean>(
    initialUser === undefined && isSupabaseConfigured,
  );
  const [error, setError] = useState<string | null>(null);
  const [theme, setThemeState] = useState<ThemeMode>(readInitialTheme);
  const [isOnline, setIsOnline] = useState<boolean>(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true,
  );

  useEffect(() => {
    syncThemeColorMeta(theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage quota errors in restricted environments.
    }
  }, [theme]);

  useEffect(() => {
    if (typeof window === 'undefined') {
      return;
    }
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);

  useEffect(() => {
    if (initialUser !== undefined) {
      setLoading(false);
      return;
    }

    if (!isSupabaseConfigured) {
      setLoading(false);
      return;
    }

    let cancelled = false;

    async function hydrateSession() {
      try {
        const {
          data: { session },
        } = await supabase.auth.getSession();

        if (!cancelled && session?.user) {
          setAuthToken(session.access_token);
          const profile = await fetchUserProfile(
            session.user.id,
            session.user.email ?? null,
          );
          if (!cancelled) {
            setUser(profile);
          }
        }
      } catch {
        if (!cancelled) {
          setAuthToken(null);
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    void hydrateSession();

    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      if (!session?.user) {
        setAuthToken(null);
        setUser(null);
        return;
      }
      setAuthToken(session.access_token);
      void fetchUserProfile(session.user.id, session.user.email ?? null)
        .then((profile) => {
          if (!cancelled) {
            setUser(profile);
          }
        })
        .catch(() => {
          if (!cancelled) {
            setError('Error al sincronizar el perfil del usuario.');
          }
        });
    });

    return () => {
      cancelled = true;
      subscription.unsubscribe();
    };
  }, [initialUser]);

  const setTheme = useCallback((next: ThemeMode) => {
    setThemeState(next);
  }, []);

  const toggleTheme = useCallback(() => {
    setThemeState((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  const signIn = useCallback(
    async (email: string, password: string): Promise<AuthenticatedUser> => {
      setError(null);
      setLoading(true);
      try {
        const cleanEmail = email.trim().toLowerCase();
        if (!cleanEmail || !password) {
          throw new Error('Ingrese su correo electronico y contrasena.');
        }

        if (!isSupabaseConfigured) {
          throw new Error(
            'Supabase Auth no esta configurado. Verifique VITE_SUPABASE_URL y VITE_SUPABASE_ANON_KEY.',
          );
        }

        const { data, error: authError } = await supabase.auth.signInWithPassword({
          email: cleanEmail,
          password,
        });

        if (authError || !data.session || !data.user) {
          throw new Error(
            authError?.message || 'Credenciales incorrectas. Verifique sus datos.',
          );
        }

        setAuthToken(data.session.access_token);
        const profile = await fetchUserProfile(
          data.user.id,
          data.user.email ?? cleanEmail,
        );
        setUser(profile);
        return profile;
      } catch (err) {
        const message =
          err instanceof Error ? err.message : 'Error inesperado al iniciar sesion.';
        setError(message);
        throw err;
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  const signOut = useCallback(async (): Promise<void> => {
    setError(null);
    setAuthToken(null);
    setUser(null);
    if (isSupabaseConfigured) {
      try {
        await supabase.auth.signOut();
      } catch {
        // Local session state is already cleared.
      }
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      loading,
      error,
      theme,
      toggleTheme,
      setTheme,
      isOnline,
      signIn,
      signOut,
      clearError,
    }),
    [
      user,
      loading,
      error,
      theme,
      toggleTheme,
      setTheme,
      isOnline,
      signIn,
      signOut,
      clearError,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth debe utilizarse dentro de un AuthProvider.');
  }
  return ctx;
}
