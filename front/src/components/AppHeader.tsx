import { Link, NavLink, useNavigate } from 'react-router-dom';
import {
  Building2,
  FileSpreadsheet,
  LogOut,
  Moon,
  ShieldCheck,
  Sun,
  WifiOff,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import type { UserRole } from '../types/domain';

const ROLE_LABELS: Record<UserRole, string> = {
  superadmin: 'SuperAdmin',
  accounting_firm: 'Firma Contable',
  client_company: 'Empresa Cliente',
};

export function AppHeader() {
  const { user, theme, toggleTheme, isOnline, signOut } = useAuth();
  const navigate = useNavigate();

  const homePath = user?.role === 'superadmin' ? '/admin' : '/companies';

  async function handleSignOut() {
    await signOut();
    navigate('/login');
  }

  return (
    <header
      style={{
        backgroundColor: 'var(--bg-surface)',
        borderBottom: '1px solid var(--border-default)',
      }}
    >
      {!isOnline && (
        <div
          style={{
            maxWidth: 'var(--container-max)',
            margin: '0 auto',
            padding: 'var(--space-3) var(--space-4) 0',
          }}
        >
          <div className="alert-banner alert-error" role="alert">
            <WifiOff size={18} strokeWidth={1.75} aria-hidden="true" />
            <span>
              Sin conexion a internet. Las operaciones con el servidor requieren red activa.
            </span>
          </div>
        </div>
      )}

      <div
        style={{
          maxWidth: 'var(--container-max)',
          margin: '0 auto',
          padding: 'var(--space-3) var(--space-4)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-4)',
          flexWrap: 'wrap',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 'var(--space-5)',
            flexWrap: 'wrap',
          }}
        >
          <Link
            to={homePath}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 'var(--space-2)',
              textDecoration: 'none',
              color: 'var(--text-primary)',
              fontWeight: 700,
              fontSize: 'var(--text-base)',
              letterSpacing: '-0.015em',
            }}
          >
            <FileSpreadsheet size={20} strokeWidth={1.75} aria-hidden="true" />
            <span>Cierre Contable</span>
          </Link>

          {user && (
            <nav
              aria-label="Navegacion principal"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 'var(--space-2)',
              }}
            >
              {user.role === 'superadmin' && (
                <NavLink
                  to="/admin"
                  className={({ isActive }) =>
                    isActive ? 'btn btn-secondary btn-sm' : 'btn btn-ghost btn-sm'
                  }
                >
                  <ShieldCheck size={15} strokeWidth={1.75} aria-hidden="true" />
                  <span>Firmas</span>
                </NavLink>
              )}
              {(user.role === 'accounting_firm' || user.role === 'superadmin') && (
                <NavLink
                  to="/companies"
                  className={({ isActive }) =>
                    isActive ? 'btn btn-secondary btn-sm' : 'btn btn-ghost btn-sm'
                  }
                >
                  <Building2 size={15} strokeWidth={1.75} aria-hidden="true" />
                  <span>Empresas</span>
                </NavLink>
              )}
            </nav>
          )}
        </div>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 'var(--space-3)',
            flexWrap: 'wrap',
          }}
        >
          {user && (
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 'var(--space-2)',
              }}
            >
              <span className="badge badge-info">
                {user.role === 'superadmin' ? (
                  <ShieldCheck size={13} strokeWidth={1.75} aria-hidden="true" />
                ) : (
                  <Building2 size={13} strokeWidth={1.75} aria-hidden="true" />
                )}
                <span>{ROLE_LABELS[user.role]}</span>
              </span>
              <span
                style={{
                  fontSize: 'var(--text-xs)',
                  color: 'var(--text-secondary)',
                  fontWeight: 500,
                }}
              >
                {user.full_name || user.email || 'Usuario'}
              </span>
            </div>
          )}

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

          {user && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => void handleSignOut()}
            >
              <LogOut size={16} strokeWidth={1.75} aria-hidden="true" />
              <span>Cerrar sesion</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}

export default AppHeader;
