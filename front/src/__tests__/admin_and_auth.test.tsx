// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, within, act, cleanup } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthContext, AuthProvider, type AuthContextValue } from '../context/AuthContext';
import { AppHeader } from '../components/AppHeader';
import { LoginPage } from '../pages/LoginPage';
import { SuperAdminPage } from '../pages/SuperAdminPage';
import { DEMO_FIRMS, firmsApi } from '../api/client';
import type {
  AuthenticatedUser,
  FirmResponse,
  ThemeMode,
  UserProfileResponse,
} from '../types/domain';

function makeAuthValue(overrides: Partial<AuthContextValue> = {}): AuthContextValue {
  const defaultUser: AuthenticatedUser = {
    id: 'user-sa-1',
    email: 'superadmin@cierre.ve',
    role: 'superadmin',
    full_name: 'Administrador General',
    firm_id: null,
    company_id: null,
  };

  return {
    user: defaultUser,
    loading: false,
    error: null,
    theme: 'light' as ThemeMode,
    toggleTheme: vi.fn(),
    setTheme: vi.fn(),
    isOnline: true,
    signIn: vi.fn().mockResolvedValue(defaultUser),
    signOut: vi.fn().mockResolvedValue(undefined),
    clearError: vi.fn(),
    ...overrides,
  };
}

const SAMPLE_USERS: UserProfileResponse[] = [
  {
    id: 'user-sa-1',
    email: 'prueba@superadmin.com',
    full_name: 'SuperAdmin Cierre',
    role: 'superadmin',
    firm_id: null,
    company_id: null,
    created_at: '2026-10-01T10:00:00Z',
  },
  {
    id: 'user-firm-1',
    email: 'contador@contadoresccs.ve',
    full_name: 'Lic. Maria Gonzalez',
    role: 'accounting_firm',
    firm_id: 'firm-demo-001',
    company_id: null,
    created_at: '2026-10-02T12:00:00Z',
  },
];

describe('AppHeader', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    document.head.innerHTML = '<meta name="theme-color" content="#f8f7f4" />';
    document.documentElement.removeAttribute('data-theme');
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('renders branding, role badge, theme toggle, sign out, and offline alert banner', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <AuthProvider initialUser={null}>
          <AppHeader />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(screen.getByText('Cierre Contable')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    const themeButton = screen.getByRole('button', { name: /cambiar tema/i });
    await user.click(themeButton);
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');

    act(() => {
      window.dispatchEvent(new Event('offline'));
    });

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent(/sin conexion/i);

    act(() => {
      window.dispatchEvent(new Event('online'));
    });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('displays role navigation links and triggers signOut', async () => {
    const user = userEvent.setup();
    const signOut = vi.fn().mockResolvedValue(undefined);
    const authValue = makeAuthValue({ signOut });

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthContext.Provider value={authValue}>
          <AppHeader />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    expect(screen.getByText('SuperAdmin')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /firmas/i })).toHaveAttribute('href', '/admin');
    expect(screen.getByRole('link', { name: /empresas/i })).toHaveAttribute('href', '/companies');

    await user.click(screen.getByRole('button', { name: /cerrar sesion/i }));
    expect(signOut).toHaveBeenCalledTimes(1);
  });
});

describe('LoginPage', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('toggles password visibility between password and text on Eye/EyeOff button click', async () => {
    const user = userEvent.setup();
    const authValue = makeAuthValue({ user: null });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthContext.Provider value={authValue}>
          <LoginPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    const passwordInput = screen.getByLabelText(/^contrasena$/i);
    expect(passwordInput).toHaveAttribute('type', 'password');

    const toggleBtn = screen.getByRole('button', { name: /mostrar contrasena/i });
    await user.click(toggleBtn);
    expect(passwordInput).toHaveAttribute('type', 'text');

    const hideBtn = screen.getByRole('button', { name: /ocultar contrasena/i });
    await user.click(hideBtn);
    expect(passwordInput).toHaveAttribute('type', 'password');
  });

  it('shows inline loading state and accessible error alert on failed sign-in', async () => {
    const user = userEvent.setup();
    let rejectLogin: (reason?: unknown) => void = () => {};
    const pendingSignIn = new Promise<AuthenticatedUser>((_resolve, reject) => {
      rejectLogin = reject;
    });
    const signIn = vi.fn().mockReturnValue(pendingSignIn);
    const authValue = makeAuthValue({ user: null, signIn });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthContext.Provider value={authValue}>
          <LoginPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText(/correo electronico/i), 'contador@firma.ve');
    await user.type(screen.getByLabelText(/^contrasena$/i), 'secreto123');
    await user.click(screen.getByRole('button', { name: /iniciar sesion/i }));

    expect(signIn).toHaveBeenCalledWith('contador@firma.ve', 'secreto123');
    expect(screen.getByRole('button', { name: /iniciando sesion/i })).toBeDisabled();

    act(() => {
      rejectLogin(new Error('Credenciales invalidas.'));
    });

    const errorBanner = await screen.findByRole('alert');
    expect(errorBanner).toHaveTextContent('Credenciales invalidas.');
  });

  it('does not render any local demo login section or demo buttons', () => {
    const authValue = makeAuthValue({ user: null });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthContext.Provider value={authValue}>
          <LoginPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    expect(screen.queryByText(/acceso demo/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/demostracion local/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /demo/i })).not.toBeInTheDocument();
  });
});

describe('SuperAdminPage', () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('renders KPIs, toggles firm status via PATCH /api/firms/{id}, and creates firm with initial admin password', async () => {
    const user = userEvent.setup();
    const initialFirms: FirmResponse[] = DEMO_FIRMS.map((firm) => ({ ...firm }));

    vi.spyOn(firmsApi, 'listFirms').mockResolvedValueOnce(initialFirms);
    vi.spyOn(firmsApi, 'listUsers').mockResolvedValue(SAMPLE_USERS.map((item) => ({ ...item })));

    const toggledFirm: FirmResponse = {
      ...initialFirms[0],
      is_active: false,
    };
    const updateSpy = vi.spyOn(firmsApi, 'updateFirm').mockResolvedValueOnce(toggledFirm);

    const createdFirm: FirmResponse = {
      id: 'firm-new-999',
      name: 'Despacho Contable Merida, C.A.',
      rif: 'J-50112233-9',
      contact_email: 'admin@merida.ve',
      is_active: true,
      created_at: '2026-10-15T12:00:00Z',
    };
    const createSpy = vi.spyOn(firmsApi, 'createFirm').mockResolvedValueOnce(createdFirm);

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthContext.Provider value={makeAuthValue()}>
          <SuperAdminPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    const firmsTable = await screen.findByRole('table', { name: /firmas contables registradas/i });
    expect(within(firmsTable).getByText('Contadores Asociados Caracas, S.C.')).toBeInTheDocument();

    const totalKpi = screen.getByTestId('kpi-total-firms');
    const activeKpi = screen.getByTestId('kpi-active-firms');
    const inactiveKpi = screen.getByTestId('kpi-inactive-firms');
    expect(totalKpi).toHaveTextContent('3');
    expect(activeKpi).toHaveTextContent('2');
    expect(inactiveKpi).toHaveTextContent('1');

    const toggleSwitch = screen.getByRole('switch', {
      name: /cambiar estado de Contadores Asociados Caracas, S\.C\./i,
    });
    expect(toggleSwitch).toHaveAttribute('aria-checked', 'true');

    await user.click(toggleSwitch);
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith('firm-demo-001', { is_active: false });
    });

    expect(activeKpi).toHaveTextContent('1');
    expect(inactiveKpi).toHaveTextContent('2');

    await user.click(screen.getByRole('button', { name: /nueva firma contable/i }));
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');

    await user.type(within(dialog).getByLabelText(/nombre de la firma/i), 'Despacho Contable Merida, C.A.');
    await user.type(within(dialog).getByLabelText(/rif/i), 'j-50112233-9');
    await user.type(within(dialog).getByLabelText(/correo de contacto/i), 'contacto@merida.ve');
    await user.type(within(dialog).getByLabelText(/nombre del admin inicial/i), 'Luis Ramirez');
    await user.type(within(dialog).getByLabelText(/correo del admin inicial/i), 'admin@merida.ve');

    const adminPasswordInput = within(dialog).getByLabelText(/contrasena del admin inicial/i);
    expect(adminPasswordInput).toHaveAttribute('type', 'password');
    await user.click(within(dialog).getByRole('button', { name: /mostrar contrasena/i }));
    expect(adminPasswordInput).toHaveAttribute('type', 'text');
    await user.click(within(dialog).getByRole('button', { name: /ocultar contrasena/i }));
    expect(adminPasswordInput).toHaveAttribute('type', 'password');

    await user.type(adminPasswordInput, 'clave123');
    await user.click(within(dialog).getByRole('button', { name: /registrar firma/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith({
        name: 'Despacho Contable Merida, C.A.',
        rif: 'J-50112233-9',
        contact_email: 'contacto@merida.ve',
        admin_full_name: 'Luis Ramirez',
        admin_email: 'admin@merida.ve',
        admin_password: 'clave123',
        is_active: true,
      });
    });

    const firmsTableAfter = screen.getByRole('table', { name: /firmas contables registradas/i });
    expect(await within(firmsTableAfter).findByText('Despacho Contable Merida, C.A.')).toBeInTheDocument();
    expect(
      within(firmsTableAfter).getByText(/Admin inicial:\s*admin@merida\.ve/i),
    ).toBeInTheDocument();
    expect(within(screen.getByRole('status')).getByText(/admin@merida\.ve/i)).toBeInTheDocument();
    expect(totalKpi).toHaveTextContent('4');
    expect(activeKpi).toHaveTextContent('2');
  });

  it('lists registered user profiles and creates accounting_firm and superadmin users via modal', async () => {
    const user = userEvent.setup();
    vi.spyOn(firmsApi, 'listFirms').mockResolvedValueOnce(DEMO_FIRMS);
    vi.spyOn(firmsApi, 'listUsers').mockResolvedValueOnce(SAMPLE_USERS.map((item) => ({ ...item })));

    const createdFirmUser: UserProfileResponse = {
      id: 'user-firm-99',
      email: 'nuevo@occidente.ve',
      full_name: 'Ana Perez',
      role: 'accounting_firm',
      firm_id: 'firm-demo-002',
      company_id: null,
      created_at: '2026-10-16T09:00:00Z',
    };
    const createdSuperAdmin: UserProfileResponse = {
      id: 'user-sa-99',
      email: 'auditor@cierre.ve',
      full_name: 'Carlos Mendoza',
      role: 'superadmin',
      firm_id: null,
      company_id: null,
      created_at: '2026-10-16T09:05:00Z',
    };

    const createUserSpy = vi
      .spyOn(firmsApi, 'createUser')
      .mockResolvedValueOnce(createdFirmUser)
      .mockResolvedValueOnce(createdSuperAdmin);

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthContext.Provider value={makeAuthValue()}>
          <SuperAdminPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole('heading', { name: /perfiles de usuario registrados/i }),
    ).toBeInTheDocument();

    const usersTable = screen.getByRole('table', { name: /perfiles de usuario registrados/i });
    expect(within(usersTable).getByText('prueba@superadmin.com')).toBeInTheDocument();
    expect(within(usersTable).getByText('contador@contadoresccs.ve')).toBeInTheDocument();
    expect(within(usersTable).getByText('Contadores Asociados Caracas, S.C.')).toBeInTheDocument();

    // 1) Create accounting_firm user
    await user.click(screen.getByRole('button', { name: /nuevo perfil de usuario/i }));
    let dialog = screen.getByRole('dialog', { name: /nuevo perfil de usuario/i });
    expect(dialog).toHaveAttribute('aria-modal', 'true');

    await user.selectOptions(within(dialog).getByLabelText(/rol/i), 'accounting_firm');
    await user.selectOptions(within(dialog).getByLabelText(/firma contable/i), 'firm-demo-002');
    await user.type(within(dialog).getByLabelText(/nombre completo/i), 'Ana Perez');
    await user.type(within(dialog).getByLabelText(/correo electronico/i), 'nuevo@occidente.ve');

    const userPasswordInput = within(dialog).getByLabelText(/contrasena inicial/i);
    expect(userPasswordInput).toHaveAttribute('type', 'password');
    await user.click(within(dialog).getByRole('button', { name: /mostrar contrasena/i }));
    expect(userPasswordInput).toHaveAttribute('type', 'text');
    await user.type(userPasswordInput, 'secreto123');

    await user.click(within(dialog).getByRole('button', { name: /crear perfil/i }));

    await waitFor(() => {
      expect(createUserSpy).toHaveBeenNthCalledWith(1, {
        role: 'accounting_firm',
        firm_id: 'firm-demo-002',
        full_name: 'Ana Perez',
        email: 'nuevo@occidente.ve',
        password: 'secreto123',
      });
    });

    expect(await within(usersTable).findByText('nuevo@occidente.ve')).toBeInTheDocument();
    expect(within(usersTable).getByText('Ana Perez')).toBeInTheDocument();
    expect(within(usersTable).getAllByText('Consultoria Fiscal Occidente, C.A.').length).toBeGreaterThanOrEqual(1);

    // 2) Create superadmin user (firm select hidden)
    await user.click(screen.getByRole('button', { name: /nuevo perfil de usuario/i }));
    dialog = screen.getByRole('dialog', { name: /nuevo perfil de usuario/i });

    await user.selectOptions(within(dialog).getByLabelText(/rol/i), 'superadmin');
    expect(within(dialog).queryByLabelText(/firma contable/i)).not.toBeInTheDocument();

    await user.type(within(dialog).getByLabelText(/nombre completo/i), 'Carlos Mendoza');
    await user.type(within(dialog).getByLabelText(/correo electronico/i), 'auditor@cierre.ve');
    await user.type(within(dialog).getByLabelText(/contrasena inicial/i), 'superclave99');

    await user.click(within(dialog).getByRole('button', { name: /crear perfil/i }));

    await waitFor(() => {
      expect(createUserSpy).toHaveBeenNthCalledWith(2, {
        role: 'superadmin',
        firm_id: null,
        full_name: 'Carlos Mendoza',
        email: 'auditor@cierre.ve',
        password: 'superclave99',
      });
    });

    expect(await within(usersTable).findByText('auditor@cierre.ve')).toBeInTheDocument();
    expect(within(usersTable).getByText('Carlos Mendoza')).toBeInTheDocument();
  });

  it('filters firms by search query and resets with Limpiar filtro', async () => {
    const user = userEvent.setup();
    vi.spyOn(firmsApi, 'listFirms').mockResolvedValueOnce(DEMO_FIRMS);
    vi.spyOn(firmsApi, 'listUsers').mockResolvedValueOnce([]);

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthContext.Provider value={makeAuthValue()}>
          <SuperAdminPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    expect(await screen.findByText('Consultoria Fiscal Occidente, C.A.')).toBeInTheDocument();

    const searchInput = screen.getByLabelText(/buscar firma/i);
    await user.type(searchInput, 'Inexistente XYZ');
    expect(screen.getByText(/no se encontraron firmas/i)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /limpiar filtro/i }));
    expect(screen.getByText('Consultoria Fiscal Occidente, C.A.')).toBeInTheDocument();
  });

  it('edits and cascade-deletes an accounting firm via accessible modals', async () => {
    const user = userEvent.setup();
    const initialFirms: FirmResponse[] = DEMO_FIRMS.map((firm) => ({ ...firm }));
    const initialUsers: UserProfileResponse[] = SAMPLE_USERS.map((item) => ({ ...item }));

    vi.spyOn(firmsApi, 'listFirms').mockResolvedValueOnce(initialFirms);
    vi.spyOn(firmsApi, 'listUsers').mockResolvedValueOnce(initialUsers);

    const updatedFirm: FirmResponse = {
      ...initialFirms[0],
      name: 'Contadores Caracas Renovado, S.C.',
      rif: 'J-40192837-9',
      contact_email: 'renovado@contadoresccs.ve',
      is_active: false,
    };
    const updateFirmSpy = vi.spyOn(firmsApi, 'updateFirm').mockResolvedValueOnce(updatedFirm);
    const deleteFirmSpy = vi
      .spyOn(firmsApi, 'deleteFirm')
      .mockResolvedValueOnce({ deleted: true, id: 'firm-demo-001' });

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthContext.Provider value={makeAuthValue()}>
          <SuperAdminPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    const firmsTable = await screen.findByRole('table', { name: /firmas contables registradas/i });
    const usersTable = screen.getByRole('table', { name: /perfiles de usuario registrados/i });
    expect(within(usersTable).getByText('contador@contadoresccs.ve')).toBeInTheDocument();

    await user.click(
      within(firmsTable).getByRole('button', {
        name: /editar Contadores Asociados Caracas, S\.C\./i,
      }),
    );

    const editDialog = screen.getByRole('dialog', { name: /editar firma contable/i });
    expect(editDialog).toHaveAttribute('aria-modal', 'true');

    const nameInput = within(editDialog).getByLabelText(/nombre de la firma/i);
    const rifInput = within(editDialog).getByLabelText(/^rif/i);
    const emailInput = within(editDialog).getByLabelText(/correo de contacto/i);
    const activeCheckbox = within(editDialog).getByLabelText(/firma activa/i);

    await user.clear(nameInput);
    await user.type(nameInput, 'Contadores Caracas Renovado, S.C.');
    await user.clear(rifInput);
    await user.type(rifInput, 'j-40192837-9');
    await user.clear(emailInput);
    await user.type(emailInput, 'renovado@contadoresccs.ve');
    await user.click(activeCheckbox);
    await user.click(within(editDialog).getByRole('button', { name: /guardar cambios/i }));

    await waitFor(() => {
      expect(updateFirmSpy).toHaveBeenCalledWith('firm-demo-001', {
        name: 'Contadores Caracas Renovado, S.C.',
        rif: 'J-40192837-9',
        contact_email: 'renovado@contadoresccs.ve',
        is_active: false,
      });
    });

    expect(
      await within(firmsTable).findByText('Contadores Caracas Renovado, S.C.'),
    ).toBeInTheDocument();
    expect(within(firmsTable).getByText('J-40192837-9')).toBeInTheDocument();
    expect(within(firmsTable).getByText('renovado@contadoresccs.ve')).toBeInTheDocument();

    await user.click(
      within(firmsTable).getByRole('button', {
        name: /eliminar Contadores Caracas Renovado, S\.C\./i,
      }),
    );

    const deleteDialog = screen.getByRole('dialog', {
      name: /confirmar eliminacion de firma contable/i,
    });
    expect(deleteDialog).toHaveAttribute('aria-modal', 'true');
    expect(deleteDialog).toHaveTextContent(/cascada/i);

    await user.click(within(deleteDialog).getByRole('button', { name: /eliminar firma/i }));

    await waitFor(() => {
      expect(deleteFirmSpy).toHaveBeenCalledWith('firm-demo-001');
    });

    await waitFor(() => {
      expect(
        within(firmsTable).queryByText('Contadores Caracas Renovado, S.C.'),
      ).not.toBeInTheDocument();
    });
    expect(screen.getByTestId('kpi-total-firms')).toHaveTextContent('2');
    expect(within(usersTable).queryByText('contador@contadoresccs.ve')).not.toBeInTheDocument();
  });

  it('edits and deletes user profiles while disabling self-deletion for current superadmin', async () => {
    const user = userEvent.setup();
    vi.spyOn(firmsApi, 'listFirms').mockResolvedValueOnce(DEMO_FIRMS);
    vi.spyOn(firmsApi, 'listUsers').mockResolvedValueOnce(
      SAMPLE_USERS.map((item) => ({ ...item })),
    );

    const updatedUser: UserProfileResponse = {
      ...SAMPLE_USERS[1],
      full_name: 'Lic. Maria Gonzalez Actualizada',
      email: 'maria.actualizada@occidente.ve',
      firm_id: 'firm-demo-002',
    };
    const updateUserSpy = vi.spyOn(firmsApi, 'updateUser').mockResolvedValueOnce(updatedUser);
    const deleteUserSpy = vi
      .spyOn(firmsApi, 'deleteUser')
      .mockResolvedValueOnce({ deleted: true, id: 'user-firm-1' });

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <AuthContext.Provider value={makeAuthValue()}>
          <SuperAdminPage />
        </AuthContext.Provider>
      </MemoryRouter>,
    );

    const usersTable = await screen.findByRole('table', {
      name: /perfiles de usuario registrados/i,
    });

    const selfDeleteButton = within(usersTable).getByRole('button', {
      name: /eliminar prueba@superadmin\.com/i,
    });
    expect(selfDeleteButton).toBeDisabled();

    await user.click(
      within(usersTable).getByRole('button', {
        name: /editar contador@contadoresccs\.ve/i,
      }),
    );

    const editUserDialog = screen.getByRole('dialog', { name: /editar perfil de usuario/i });
    expect(editUserDialog).toHaveAttribute('aria-modal', 'true');

    const fullNameInput = within(editUserDialog).getByLabelText(/nombre completo/i);
    const emailInput = within(editUserDialog).getByLabelText(/correo electronico/i);
    const passwordInput = within(editUserDialog).getByLabelText(/nueva contrasena/i);
    const firmSelect = within(editUserDialog).getByLabelText(/firma contable/i);

    expect(passwordInput).toHaveAttribute('type', 'password');
    await user.click(within(editUserDialog).getByRole('button', { name: /mostrar contrasena/i }));
    expect(passwordInput).toHaveAttribute('type', 'text');

    await user.clear(fullNameInput);
    await user.type(fullNameInput, 'Lic. Maria Gonzalez Actualizada');
    await user.clear(emailInput);
    await user.type(emailInput, 'maria.actualizada@occidente.ve');
    await user.type(passwordInput, 'nuevaClave99');
    await user.selectOptions(firmSelect, 'firm-demo-002');
    await user.click(within(editUserDialog).getByRole('button', { name: /guardar cambios/i }));

    await waitFor(() => {
      expect(updateUserSpy).toHaveBeenCalledWith('user-firm-1', {
        full_name: 'Lic. Maria Gonzalez Actualizada',
        email: 'maria.actualizada@occidente.ve',
        password: 'nuevaClave99',
        role: 'accounting_firm',
        firm_id: 'firm-demo-002',
      });
    });

    expect(
      await within(usersTable).findByText('maria.actualizada@occidente.ve'),
    ).toBeInTheDocument();
    expect(
      within(usersTable).getByText('Lic. Maria Gonzalez Actualizada'),
    ).toBeInTheDocument();

    await user.click(
      within(usersTable).getByRole('button', {
        name: /eliminar maria\.actualizada@occidente\.ve/i,
      }),
    );

    const deleteUserDialog = screen.getByRole('dialog', {
      name: /confirmar eliminacion de perfil/i,
    });
    expect(deleteUserDialog).toHaveAttribute('aria-modal', 'true');
    await user.click(within(deleteUserDialog).getByRole('button', { name: /eliminar perfil/i }));

    await waitFor(() => {
      expect(deleteUserSpy).toHaveBeenCalledWith('user-firm-1');
    });

    await waitFor(() => {
      expect(
        within(usersTable).queryByText('maria.actualizada@occidente.ve'),
      ).not.toBeInTheDocument();
    });
  });
});
