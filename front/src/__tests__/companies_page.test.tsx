// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, cleanup, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AuthContext, type AuthContextValue } from '../context/AuthContext';
import { companiesApi, DEMO_COMPANIES } from '../api/client';
import type { CompanyResponse } from '../types/domain';
import { CompaniesPage } from '../pages/CompaniesPage';
import { CompanyFormModal } from '../components/CompanyFormModal';

function createAuthValue(overrides: Partial<AuthContextValue> = {}): AuthContextValue {
  return {
    user: {
      id: 'demo-firm-user-1',
      email: 'contador@firma.ve',
      role: 'accounting_firm',
      full_name: 'Lic. Maria Gonzalez',
      firm_id: 'firm-demo-001',
      company_id: null,
    },
    loading: false,
    error: null,
    theme: 'light',
    toggleTheme: vi.fn(),
    setTheme: vi.fn(),
    isOnline: true,
    signIn: vi.fn(),
    signOut: vi.fn(),
    clearError: vi.fn(),
    ...overrides,
  };
}

function renderWithProviders(
  ui: React.ReactElement,
  authOverrides: Partial<AuthContextValue> = {},
) {
  const authValue = createAuthValue(authOverrides);
  return render(
    <AuthContext.Provider value={authValue}>
      <MemoryRouter initialEntries={['/companies']}>{ui}</MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe('CompaniesPage & CompanyFormModal', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('renders loading skeletons then displays companies with RIF in tabular-nums and multi-bank badge', async () => {
    let resolveList: ((value: CompanyResponse[]) => void) | undefined;
    const pendingPromise = new Promise<CompanyResponse[]>((resolve) => {
      resolveList = resolve;
    });
    const listSpy = vi.spyOn(companiesApi, 'listCompanies').mockReturnValueOnce(pendingPromise);

    renderWithProviders(<CompaniesPage />);

    expect(screen.getByRole('status', { name: /cargando empresas/i })).toBeInTheDocument();

    resolveList?.(DEMO_COMPANIES);

    expect(await screen.findByText('COMERCIALIZADORA LOS ANDES, C.A.')).toBeInTheDocument();
    expect(screen.getByText('DISTRIBUIDORA EL SOL, C.A.')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledWith('firm-demo-001');

    const rifBdv = screen.getByText('J-40512890-4');
    const rifBdt = screen.getByText('J-41209876-1');

    expect(rifBdv).toHaveClass('tabular-nums');
    expect(rifBdt).toHaveClass('tabular-nums');

    const multibancoBadges = screen.getAllByText('Multibanco · Autodeteccion por PDF');
    expect(multibancoBadges).toHaveLength(2);
    expect(screen.queryByText(/sin cuenta registrada/i)).not.toBeInTheDocument();

    const activeBadges = screen.getAllByText('Activa');
    expect(activeBadges).toHaveLength(2);

    const docsLinks = screen.getAllByRole('link', { name: /ver documentos en bd/i });
    expect(docsLinks).toHaveLength(2);
    expect(docsLinks[0]).toHaveAttribute('href', '/companies/comp-bdv-001?tab=documents');
    expect(docsLinks[1]).toHaveAttribute('href', '/companies/comp-bdt-002?tab=documents');

    const workspaceLinks = screen.getAllByRole('link', { name: /abrir mesa de trabajo/i });
    expect(workspaceLinks).toHaveLength(2);
    expect(workspaceLinks[0]).toHaveAttribute('href', '/companies/comp-bdv-001?tab=workspace');
    expect(workspaceLinks[1]).toHaveAttribute('href', '/companies/comp-bdt-002?tab=workspace');
  });

  it('filters companies by Razon Social and RIF and resets via Limpiar filtro', async () => {
    const user = userEvent.setup();
    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(DEMO_COMPANIES);

    renderWithProviders(<CompaniesPage />);

    expect(await screen.findByText('COMERCIALIZADORA LOS ANDES, C.A.')).toBeInTheDocument();

    const searchInput = screen.getByLabelText(/buscar empresa por razon social o rif/i);

    await user.type(searchInput, 'EL SOL');
    expect(screen.getByText('DISTRIBUIDORA EL SOL, C.A.')).toBeInTheDocument();
    expect(screen.queryByText('COMERCIALIZADORA LOS ANDES, C.A.')).not.toBeInTheDocument();

    await user.clear(searchInput);
    await user.type(searchInput, 'j-40512890-4');
    expect(screen.getByText('COMERCIALIZADORA LOS ANDES, C.A.')).toBeInTheDocument();
    expect(screen.queryByText('DISTRIBUIDORA EL SOL, C.A.')).not.toBeInTheDocument();

    await user.clear(searchInput);
    await user.type(searchInput, 'INEXISTENTE 999');
    expect(screen.queryByText('COMERCIALIZADORA LOS ANDES, C.A.')).not.toBeInTheDocument();
    const clearButton = screen.getByRole('button', { name: /limpiar filtro/i });
    await user.click(clearButton);

    expect(screen.getByText('COMERCIALIZADORA LOS ANDES, C.A.')).toBeInTheDocument();
    expect(screen.getByText('DISTRIBUIDORA EL SOL, C.A.')).toBeInTheDocument();
  });

  it('renders empty firm state CTA and creates a new company via CompanyFormModal', async () => {
    const user = userEvent.setup();
    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce([]);

    const createdCompany: CompanyResponse = {
      id: 'comp-new-003',
      firm_id: 'firm-demo-001',
      business_name: 'DISTRIBUIDORA LOS ANDES, C.A.',
      rif: 'J-50112233-4',
      default_bank: 'BDT',
      account_mask: '0175****9012',
      is_active: true,
      created_at: '2026-10-15T12:00:00Z',
    };
    let resolveCreate: ((value: CompanyResponse) => void) | undefined;
    const createPromise = new Promise<CompanyResponse>((resolve) => {
      resolveCreate = resolve;
    });
    const createSpy = vi
      .spyOn(companiesApi, 'createCompany')
      .mockReturnValueOnce(createPromise);

    renderWithProviders(<CompaniesPage />);

    expect(
      await screen.findByText(/aun no hay empresas cliente registradas/i),
    ).toBeInTheDocument();

    const ctaButtons = screen.getAllByRole('button', { name: /nueva empresa cliente/i });
    await user.click(ctaButtons[ctaButtons.length - 1]);

    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveAttribute('aria-modal', 'true');

    const nameInput = within(dialog).getByLabelText(/razon social/i);
    const placeholder = nameInput.getAttribute('placeholder') ?? '';
    expect(placeholder).toBe('Ej. COMERCIALIZADORA LOS ANDES, C.A.');
    expect(placeholder).not.toMatch(new RegExp(['cyb' + 'er', 'cib' + 'er'].join('|'), 'i'));
    const rifInput = within(dialog).getByLabelText(/^rif/i);

    expect(rifInput).toHaveClass('tabular-nums');
    expect(within(dialog).queryByRole('combobox')).not.toBeInTheDocument();
    expect(within(dialog).queryByLabelText(/banco principal/i)).not.toBeInTheDocument();
    expect(within(dialog).queryByLabelText(/mascara de cuenta/i)).not.toBeInTheDocument();
    expect(
      within(dialog).getByText(
        /El banco SUDEBAN y el numero de cuenta se detectan automaticamente al subir cada PDF bancario\./i,
      ),
    ).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: /guardar empresa/i }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent(/razon social/i);
    expect(createSpy).not.toHaveBeenCalled();

    await user.type(nameInput, 'DISTRIBUIDORA LOS ANDES, C.A.');
    await user.type(rifInput, 'j-50112233-4');
    expect(rifInput).toHaveValue('J-50112233-4');

    await user.click(within(dialog).getByRole('button', { name: /guardar empresa/i }));

    expect(within(dialog).getByRole('button', { name: /guardando/i })).toBeDisabled();

    resolveCreate?.(createdCompany);

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith({
        business_name: 'DISTRIBUIDORA LOS ANDES, C.A.',
        rif: 'J-50112233-4',
      });
    });

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });

    expect(screen.getByText('DISTRIBUIDORA LOS ANDES, C.A.')).toBeInTheDocument();
    expect(screen.getByText('J-50112233-4')).toBeInTheDocument();
  });

  it('displays error banner when loading fails and allows retrying', async () => {
    const user = userEvent.setup();
    const listSpy = vi
      .spyOn(companiesApi, 'listCompanies')
      .mockRejectedValueOnce(new Error('Fallo de conexion con el servidor'))
      .mockResolvedValueOnce(DEMO_COMPANIES);

    renderWithProviders(<CompaniesPage />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/fallo de conexion con el servidor/i);

    await user.click(screen.getByRole('button', { name: /reintentar/i }));

    expect(await screen.findByText('COMERCIALIZADORA LOS ANDES, C.A.')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledTimes(2);
  });

  it('supports editing an existing company, API error banner, and Escape close in CompanyFormModal', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const onSuccess = vi.fn();
    const existing = DEMO_COMPANIES[0];

    const updateSpy = vi
      .spyOn(companiesApi, 'updateCompany')
      .mockRejectedValueOnce({
        isAxiosError: true,
        response: { status: 409, data: { detail: 'Ya existe una empresa con ese RIF en la firma.' } },
      })
      .mockResolvedValueOnce({
        ...existing,
        business_name: 'COMERCIALIZADORA LOS ANDES ACTUALIZADA, C.A.',
      });

    render(
      <CompanyFormModal
        isOpen={true}
        onClose={onClose}
        onSuccess={onSuccess}
        company={existing}
      />,
    );

    const nameInput = screen.getByLabelText(/razon social/i);
    expect(nameInput).toHaveValue('COMERCIALIZADORA LOS ANDES, C.A.');
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    expect(screen.getByLabelText(/empresa activa en cartera/i)).toBeChecked();

    await user.clear(nameInput);
    await user.type(nameInput, 'COMERCIALIZADORA LOS ANDES ACTUALIZADA, C.A.');
    await user.click(screen.getByRole('button', { name: /guardar cambios/i }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/ya existe una empresa con ese rif/i);

    await user.click(screen.getByRole('button', { name: /guardar cambios/i }));
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledTimes(2);
      expect(updateSpy).toHaveBeenLastCalledWith('comp-bdv-001', {
        business_name: 'COMERCIALIZADORA LOS ANDES ACTUALIZADA, C.A.',
        rif: 'J-40512890-4',
        is_active: true,
      });
      expect(onSuccess).toHaveBeenCalledWith(
        expect.objectContaining({
          business_name: 'COMERCIALIZADORA LOS ANDES ACTUALIZADA, C.A.',
        }),
      );
    });

    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('deletes a company with confirmation modal via companiesApi.deleteCompany', async () => {
    const user = userEvent.setup();
    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(
      DEMO_COMPANIES.map((c) => ({ ...c })),
    );
    const deleteSpy = vi
      .spyOn(companiesApi, 'deleteCompany')
      .mockResolvedValueOnce({ deleted: true, id: 'comp-bdt-002' });

    renderWithProviders(<CompaniesPage />);

    expect(await screen.findByText('DISTRIBUIDORA EL SOL, C.A.')).toBeInTheDocument();

    await user.click(
      screen.getByRole('button', { name: /eliminar DISTRIBUIDORA EL SOL, C\.A\./i }),
    );

    const dialog = screen.getByRole('dialog', { name: /confirmar eliminacion de empresa/i });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(dialog).toHaveTextContent(/supabase storage/i);

    await user.click(within(dialog).getByRole('button', { name: /eliminar empresa/i }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith('comp-bdt-002');
    });

    await waitFor(() => {
      expect(screen.queryByText('DISTRIBUIDORA EL SOL, C.A.')).not.toBeInTheDocument();
    });
    expect(screen.getByText('COMERCIALIZADORA LOS ANDES, C.A.')).toBeInTheDocument();
  });
});
