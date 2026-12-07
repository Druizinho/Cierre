import type { ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { AppHeader } from './components/AppHeader';
import { WakeUpLoader } from './components/WakeUpLoader';
import { LoginPage } from './pages/LoginPage';
import { SuperAdminPage } from './pages/SuperAdminPage';
import { CompaniesPage } from './pages/CompaniesPage';
import { CompanyWorkspace } from './pages/CompanyWorkspace';
import type { UserRole } from './types/domain';

function getRoleHome(role: UserRole): string {
  return role === 'superadmin' ? '/admin' : '/companies';
}

function SessionLoadingScreen() {
  return (
    <main
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 'var(--space-2)',
        backgroundColor: 'var(--bg-app)',
        color: 'var(--text-secondary)',
      }}
      role="status"
      aria-live="polite"
    >
      <Loader2 size={20} strokeWidth={1.75} aria-hidden="true" />
      <span>Verificando sesion...</span>
    </main>
  );
}

function ProtectedRoute({
  allowedRoles,
  children,
}: {
  allowedRoles?: UserRole[];
  children: ReactNode;
}) {
  const { user, loading } = useAuth();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <Navigate to={getRoleHome(user.role)} replace />;
  }

  return (
    <>
      <AppHeader />
      {children}
    </>
  );
}

function PublicLoginRoute() {
  const { user, loading } = useAuth();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  if (user) {
    return <Navigate to={getRoleHome(user.role)} replace />;
  }

  return <LoginPage />;
}

function RootRedirect() {
  const { user, loading } = useAuth();

  if (loading) {
    return <SessionLoadingScreen />;
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  return <Navigate to={getRoleHome(user.role)} replace />;
}

export function AppRoutes() {
  return (
    <>
      <Routes>
        <Route path="/" element={<RootRedirect />} />
        <Route path="/login" element={<PublicLoginRoute />} />
        <Route
          path="/admin"
          element={
            <ProtectedRoute allowedRoles={['superadmin']}>
              <SuperAdminPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/companies"
          element={
            <ProtectedRoute allowedRoles={['accounting_firm', 'superadmin']}>
              <CompaniesPage />
            </ProtectedRoute>
          }
        />
        <Route
          path="/companies/:id"
          element={
            <ProtectedRoute allowedRoles={['accounting_firm', 'superadmin']}>
              <CompanyWorkspace />
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <WakeUpLoader />
    </>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
