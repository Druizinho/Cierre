// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AppRoutes } from '../App';
import { AuthProvider } from '../context/AuthContext';
import {
  firmsApi,
  companiesApi,
  statementsApi,
  DEMO_FIRMS,
  DEMO_COMPANIES,
  BDV_SAMPLE_STATEMENT_604,
  BDT_SAMPLE_STATEMENT_230,
} from '../api/client';
import type { AuthenticatedUser } from '../types/domain';

function renderAppAt(
  initialEntries: string[],
  initialUser: AuthenticatedUser | null = null,
) {
  return render(
    <AuthProvider initialUser={initialUser}>
      <MemoryRouter initialEntries={initialEntries}>
        <AppRoutes />
      </MemoryRouter>
    </AuthProvider>,
  );
}

const SUPERADMIN_USER: AuthenticatedUser = {
  id: 'user-superadmin-1',
  email: 'prueba@superadmin.com',
  role: 'superadmin',
  full_name: 'SuperAdmin Cierre',
  firm_id: null,
  company_id: null,
};

const FIRM_USER: AuthenticatedUser = {
  id: 'user-firm-1',
  email: 'contador@firma.ve',
  role: 'accounting_firm',
  full_name: 'Lic. Maria Gonzalez',
  firm_id: 'firm-demo-001',
  company_id: null,
};

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  document.head.innerHTML = '<meta name="theme-color" content="#f8f7f4" />';
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Role-based Routing & ProtectedRoute Enforcement', () => {
  it('redirects unauthenticated users visiting protected routes to /login', async () => {
    renderAppAt(['/companies'], null);

    expect(await screen.findByRole('heading', { name: /Cierre Contable/i })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Iniciar sesion/i })).toBeTruthy();
  });

  it('routes authenticated superadmin from / to /admin', async () => {
    vi.spyOn(firmsApi, 'listFirms').mockResolvedValueOnce(DEMO_FIRMS);
    vi.spyOn(firmsApi, 'listUsers').mockResolvedValueOnce([]);

    renderAppAt(['/'], SUPERADMIN_USER);

    expect(
      await screen.findByRole('heading', { name: /Administracion de Firmas Contables/i }),
    ).toBeTruthy();
  });

  it('routes authenticated accounting_firm to /companies and blocks access to /admin', async () => {
    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(DEMO_COMPANIES);

    renderAppAt(['/admin'], FIRM_USER);

    expect(
      await screen.findByRole('heading', { name: /Empresas Cliente/i }),
    ).toBeTruthy();
    expect(screen.getByText('COMERCIALIZADORA LOS ANDES, C.A.')).toBeTruthy();
  });
});

describe('CompanyWorkspace 2-Tab View & E2E Flow (BDV 604 tx & BDT 0175 230 tx)', () => {
  it('defaults to Documentos en Base de Datos tab, lists stored PDF/Excel documents, and deletes via confirmation modal', async () => {
    const user = userEvent.setup();

    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(DEMO_COMPANIES);
    vi.spyOn(statementsApi, 'listStatements').mockResolvedValueOnce([
      BDV_SAMPLE_STATEMENT_604,
    ]);
    const deleteSpy = vi
      .spyOn(statementsApi, 'deleteStatement')
      .mockResolvedValueOnce({ deleted: true, id: BDV_SAMPLE_STATEMENT_604.id });

    renderAppAt(['/companies/comp-bdv-001'], FIRM_USER);

    expect(
      await screen.findByRole('heading', { name: /COMERCIALIZADORA LOS ANDES, C\.A\./i }),
    ).toBeTruthy();

    const docsTab = screen.getByRole('tab', { name: /Documentos en Base de Datos/i });
    const workspaceTab = screen.getByRole('tab', { name: /Mesa de Trabajo/i });
    expect(docsTab).toHaveAttribute('aria-selected', 'true');
    expect(workspaceTab).toHaveAttribute('aria-selected', 'false');

    const dbSection = screen.getByLabelText(/Registro Historico de Documentos en Base de Datos/i);
    expect(within(dbSection).getByText(/BDV_0102_7885_OCTUBRE_2026\.pdf/i)).toBeTruthy();
    expect(
      within(dbSection).getByText(/ESTADO_DE_CUENTA_J405128904_BDV_OCTUBRE_2026\.xlsx/i),
    ).toBeTruthy();
    expect(within(dbSection).getByText(/Almacenado en BD/i)).toBeTruthy();
    expect(within(dbSection).getByText(/2 por revisar/i)).toBeTruthy();

    await user.click(
      within(dbSection).getByRole('button', { name: /eliminar documento OCTUBRE 2026/i }),
    );

    const deleteDialog = screen.getByRole('dialog', {
      name: /confirmar eliminacion de documento/i,
    });
    expect(deleteDialog).toHaveAttribute('aria-modal', 'true');

    await user.click(within(deleteDialog).getByRole('button', { name: /eliminar documento/i }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(BDV_SAMPLE_STATEMENT_604.id);
    });

    await waitFor(() => {
      expect(
        within(dbSection).queryByText(/BDV_0102_7885_OCTUBRE_2026\.pdf/i),
      ).not.toBeInTheDocument();
    });
  });

  it('switches to Mesa de Trabajo, processes BDV (0102, 604 tx) PDF, renders Cuadro de Conciliacion Fiscal BEFORE alerts, and downloads Excel', async () => {
    const user = userEvent.setup();

    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(DEMO_COMPANIES);
    vi.spyOn(statementsApi, 'listStatements').mockResolvedValue([]);
    const processSpy = vi
      .spyOn(statementsApi, 'processStatement')
      .mockResolvedValueOnce(BDV_SAMPLE_STATEMENT_604);
    const downloadSpy = vi.spyOn(statementsApi, 'getDownloadUrl').mockResolvedValueOnce({
      statement_id: BDV_SAMPLE_STATEMENT_604.id,
      file_type: 'xlsx',
      filename: 'ESTADO_DE_CUENTA_J405128904_BDV_OCTUBRE_2026.xlsx',
      storage_path: BDV_SAMPLE_STATEMENT_604.excel_storage_path,
      signed_url: 'https://storage.example.ve/bdv_octubre.xlsx',
      expires_in: 3600,
    });

    renderAppAt(['/companies/comp-bdv-001'], FIRM_USER);

    expect(
      await screen.findByRole('heading', { name: /COMERCIALIZADORA LOS ANDES, C\.A\./i }),
    ).toBeTruthy();
    expect(screen.getByText('Multibanco · Autodeteccion por PDF')).toBeInTheDocument();

    // Default tab is Documentos en Base de Datos; switch to Mesa de Trabajo
    const workspaceTab = screen.getByRole('tab', { name: /Mesa de Trabajo/i });
    expect(workspaceTab).toHaveAttribute('aria-selected', 'false');
    await user.click(workspaceTab);
    expect(workspaceTab).toHaveAttribute('aria-selected', 'true');
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();

    const fileInput = screen.getByLabelText(/Seleccionar estado de cuenta PDF/i);
    const bdvPdf = new File(['%PDF-1.4 BDV'], 'BDV_0102_7885_OCTUBRE_2026.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(fileInput, { target: { files: [bdvPdf] } });

    await user.click(screen.getByRole('button', { name: /Procesar PDF/i }));

    await waitFor(() => {
      expect(processSpy).toHaveBeenCalledWith({
        companyId: 'comp-bdv-001',
        periodLabel: 'OCTUBRE 2026',
        file: bdvPdf,
      });
    });

    const badge = await screen.findByTestId('sudeban-detection-badge');
    expect(within(badge).getByText(/SUDEBAN 0102/i)).toBeTruthy();
    expect(within(badge).getByText(/604 movimientos/i)).toBeTruthy();

    // Summary-first hierarchy: MonthlySummaryCard (2_Conciliacion_Fiscal) appears BEFORE UnclassifiedRowsBanner
    const summarySection = screen.getByLabelText(/Resumen mensual contable y Cuadro de Conciliacion Fiscal/i);
    const alertsSection = screen.getByLabelText(/Alertas de clasificacion manual/i);
    expect(
      summarySection.compareDocumentPosition(alertsSection) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    // UnclassifiedRowsBanner preserves leading zeros
    expect(screen.getByText('0120200010268')).toBeTruthy();
    expect(screen.getByText('118')).toBeTruthy();

    // MonthlySummaryCard 4 inflow KPIs + 11 rows (41..52)
    expect(screen.getByText('LIQ_POS')).toBeTruthy();
    expect(screen.getByText('PAGO_MOVIL')).toBeTruthy();
    expect(screen.getByText('ABONO_INT')).toBeTruthy();
    expect(screen.getByText('OTROS_CREDITOS')).toBeTruthy();
    expect(document.querySelectorAll('tr[data-excel-row]')).toHaveLength(11);

    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});

    // Trigger Excel download from MonthlySummaryCard
    await user.click(screen.getByRole('button', { name: /Descargar Excel \(\.xlsx\)/i }));
    await waitFor(() => {
      expect(downloadSpy).toHaveBeenCalledWith(BDV_SAMPLE_STATEMENT_604.id, 'xlsx');
    });
    expect(anchorClickSpy).toHaveBeenCalledTimes(1);

    // Quick-switch back to Documentos en Base de Datos shows stored statement
    await user.click(
      screen.getByRole('button', { name: /Ver Todos los Documentos en Base de Datos \(1\)/i }),
    );
    const historySection = screen.getByLabelText(/Registro Historico de Documentos en Base de Datos/i);
    expect(within(historySection).getByText(/BDV_0102_7885_OCTUBRE_2026\.pdf/i)).toBeTruthy();
  });

  it('opens Mesa de Trabajo directly via ?tab=workspace and processes BDT (autodetect 0175, 230 tx: 154 debits / 76 credits)', async () => {
    const user = userEvent.setup();

    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(DEMO_COMPANIES);
    vi.spyOn(statementsApi, 'listStatements').mockResolvedValue([]);
    const processSpy = vi
      .spyOn(statementsApi, 'processStatement')
      .mockResolvedValueOnce(BDT_SAMPLE_STATEMENT_230);

    renderAppAt(['/companies/comp-bdt-002?tab=workspace'], FIRM_USER);

    expect(
      await screen.findByRole('heading', { name: /DISTRIBUIDORA EL SOL, C\.A\./i }),
    ).toBeTruthy();
    expect(screen.getByRole('tab', { name: /Mesa de Trabajo/i })).toHaveAttribute(
      'aria-selected',
      'true',
    );

    const fileInput = screen.getByLabelText(/Seleccionar estado de cuenta PDF/i);
    const bdtPdf = new File(['%PDF-1.4 BDT'], 'BDT_0175_4041_OCTUBRE_2026.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(fileInput, { target: { files: [bdtPdf] } });

    await user.click(screen.getByRole('button', { name: /Procesar PDF/i }));

    await waitFor(() => {
      expect(processSpy).toHaveBeenCalledWith({
        companyId: 'comp-bdt-002',
        periodLabel: 'OCTUBRE 2026',
        file: bdtPdf,
      });
    });

    const badge = await screen.findByTestId('sudeban-detection-badge');
    expect(within(badge).getByText(/SUDEBAN 0175/i)).toBeTruthy();
    expect(within(badge).getByText(/230 movimientos/i)).toBeTruthy();
    expect(within(badge).getByText(/154 debitos/i)).toBeTruthy();
    expect(within(badge).getByText(/76 creditos/i)).toBeTruthy();

    expect(screen.getByText('0009182736451')).toBeTruthy();
    expect(screen.getByText('154 debitos / 76 creditos')).toBeTruthy();
    expect(document.querySelectorAll('tr[data-excel-row]')).toHaveLength(11);

    const summarySection = screen.getByLabelText(/Resumen mensual contable y Cuadro de Conciliacion Fiscal/i);
    const alertsSection = screen.getByLabelText(/Alertas de clasificacion manual/i);
    expect(
      summarySection.compareDocumentPosition(alertsSection) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it('processes both BDV (0102, 604 tx) and BDT (0175, 230 tx) PDFs under a single company and lists both in Documentos en Base de Datos with detected bank and account number', async () => {
    const user = userEvent.setup();

    const bdtForSameCompany = {
      ...BDT_SAMPLE_STATEMENT_230,
      id: 'stmt-bdt-nov-2026',
      company_id: 'comp-bdv-001',
      period_label: 'NOVIEMBRE 2026',
      original_pdf_filename: 'BDT_0175_4041_NOVIEMBRE_2026.pdf',
      excel_storage_path:
        'firm-demo-001/comp-bdv-001/20261130_NOVIEMBRE_2026/ESTADO_DE_CUENTA_J405128904_BDT_NOVIEMBRE_2026.xlsx',
    };

    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(DEMO_COMPANIES);
    const listSpy = vi
      .spyOn(statementsApi, 'listStatements')
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([BDV_SAMPLE_STATEMENT_604])
      .mockResolvedValueOnce([bdtForSameCompany, BDV_SAMPLE_STATEMENT_604]);

    const processSpy = vi
      .spyOn(statementsApi, 'processStatement')
      .mockResolvedValueOnce(BDV_SAMPLE_STATEMENT_604)
      .mockResolvedValueOnce(bdtForSameCompany);

    renderAppAt(['/companies/comp-bdv-001?tab=workspace'], FIRM_USER);

    expect(
      await screen.findByRole('heading', { name: /COMERCIALIZADORA LOS ANDES, C\.A\./i }),
    ).toBeInTheDocument();
    expect(screen.getByText('Multibanco · Autodeteccion por PDF')).toBeInTheDocument();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();

    const fileInput = screen.getByLabelText(/Seleccionar estado de cuenta PDF/i);
    const periodInput = screen.getByLabelText(/Periodo del Estado de Cuenta/i);

    const bdvPdf = new File(['%PDF-1.4 BDV'], 'BDV_0102_7885_OCTUBRE_2026.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(fileInput, { target: { files: [bdvPdf] } });
    await user.click(screen.getByRole('button', { name: /Procesar PDF/i }));

    const bdvBadge = await screen.findByTestId('sudeban-detection-badge');
    expect(within(bdvBadge).getByText(/SUDEBAN 0102/i)).toBeInTheDocument();
    expect(within(bdvBadge).getByText(/0102\*\*\*\*7885/)).toBeInTheDocument();
    expect(within(bdvBadge).getByText(/604 movimientos/i)).toBeInTheDocument();

    const bdtPdf = new File(['%PDF-1.4 BDT'], 'BDT_0175_4041_NOVIEMBRE_2026.pdf', {
      type: 'application/pdf',
    });
    await user.clear(periodInput);
    await user.type(periodInput, 'NOVIEMBRE 2026');
    fireEvent.change(fileInput, { target: { files: [bdtPdf] } });
    await user.click(screen.getByRole('button', { name: /Procesar PDF/i }));

    await waitFor(() => {
      expect(processSpy).toHaveBeenCalledTimes(2);
    });
    const bdtBadge = await screen.findByTestId('sudeban-detection-badge');
    expect(within(bdtBadge).getByText(/SUDEBAN 0175/i)).toBeInTheDocument();
    expect(within(bdtBadge).getByText(/0175-\*\*\*\*-\*\*-\*\*\*\*\*4041/)).toBeInTheDocument();
    expect(within(bdtBadge).getByText(/230 movimientos/i)).toBeInTheDocument();

    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledTimes(3);
    });

    await user.click(
      screen.getByRole('button', { name: /Ver Todos los Documentos en Base de Datos \(2\)/i }),
    );

    const historySection = screen.getByLabelText(/Registro Historico de Documentos en Base de Datos/i);
    expect(within(historySection).getByText(/0102 · Banco de Venezuela/i)).toBeInTheDocument();
    expect(within(historySection).getByText(/Cuenta: 0102\*\*\*\*7885/)).toHaveClass('tabular-nums');
    expect(
      within(historySection).getByText(/0175 · Banco Digital de los Trabajadores/i),
    ).toBeInTheDocument();
    expect(within(historySection).getByText(/Cuenta: 0175-\*\*\*\*-\*\*-\*\*\*\*\*4041/)).toHaveClass(
      'tabular-nums',
    );
  });

  it('displays real error alert in CompanyWorkspace when processStatement rejects instead of faking local save', async () => {
    const user = userEvent.setup();

    vi.spyOn(companiesApi, 'listCompanies').mockResolvedValueOnce(DEMO_COMPANIES);
    vi.spyOn(statementsApi, 'listStatements').mockResolvedValueOnce([]);
    vi.spyOn(statementsApi, 'processStatement').mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 500, data: { detail: 'Error de persistencia en base de datos' } },
    });

    renderAppAt(['/companies/comp-bdv-001?tab=workspace'], FIRM_USER);

    expect(
      await screen.findByRole('heading', { name: /COMERCIALIZADORA LOS ANDES, C\.A\./i }),
    ).toBeInTheDocument();

    const fileInput = screen.getByLabelText(/Seleccionar estado de cuenta PDF/i);
    const pdfFile = new File(['%PDF-1.4'], 'fallo.pdf', { type: 'application/pdf' });
    fireEvent.change(fileInput, { target: { files: [pdfFile] } });
    await user.click(screen.getByRole('button', { name: /Procesar PDF/i }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/Error de persistencia en base de datos/i);
    expect(
      screen.getByRole('button', { name: /Ver Todos los Documentos en Base de Datos \(0\)/i }),
    ).toBeInTheDocument();
  });
});

describe('Zero-Emoji & Neutral Placeholder Compliance Scan', () => {
  it('verifies zero emoji codepoints across front/src and frontend config files and zero legacy placeholder references in front/src', async () => {
    const fsModuleId: string = 'node:fs';
    const pathModuleId: string = 'node:path';
    const urlModuleId: string = 'node:url';

    const fs = (await import(/* @vite-ignore */ fsModuleId)) as {
      readdirSync: (
        dir: string,
        opts: { withFileTypes: true },
      ) => Array<{ name: string; isDirectory: () => boolean }>;
      readFileSync: (file: string, encoding: string) => string;
    };
    const path = (await import(/* @vite-ignore */ pathModuleId)) as {
      join: (...parts: string[]) => string;
      resolve: (...parts: string[]) => string;
      relative: (from: string, to: string) => string;
      dirname: (p: string) => string;
    };
    const { fileURLToPath } = (await import(/* @vite-ignore */ urlModuleId)) as {
      fileURLToPath: (url: string) => string;
    };

    function walkFiles(dir: string): string[] {
      const collected: string[] = [];
      const entries = fs.readdirSync(dir, { withFileTypes: true });
      for (const entry of entries) {
        const fullPath = path.join(dir, entry.name);
        if (entry.isDirectory()) {
          collected.push(...walkFiles(fullPath));
        } else {
          collected.push(fullPath);
        }
      }
      return collected;
    }

    const currentDir = path.dirname(fileURLToPath(import.meta.url));
    const frontRoot = path.resolve(currentDir, '..', '..');
    const srcRoot = path.join(frontRoot, 'src');
    const srcFiles = walkFiles(srcRoot);
    const filesToScan = [
      ...srcFiles,
      path.join(frontRoot, 'index.html'),
      path.join(frontRoot, 'vite.config.ts'),
      path.join(frontRoot, 'package.json'),
    ];

    expect(filesToScan.length).toBeGreaterThan(10);

    const emojiRegex = /\p{Extended_Pictographic}/u;
    const legacyRefRegex = new RegExp(
      [
        'cyb' + 'er',
        'cib' + 'er',
        ['Cuadro', 'Abuela'].join(' '),
        ['Cuadro', 'Abuela'].join('_'),
        ['Cuadro', 'Abuela'].join(''),
        ['1_Movimientos_Diarios', 'BDV'].join('_'),
      ].join('|'),
      'i',
    );
    const violations: string[] = [];
    const legacyRefViolations: string[] = [];

    for (const filePath of filesToScan) {
      const content = fs.readFileSync(filePath, 'utf8');
      if (emojiRegex.test(content)) {
        violations.push(path.relative(frontRoot, filePath));
      }
    }

    for (const filePath of srcFiles) {
      const content = fs.readFileSync(filePath, 'utf8');
      if (legacyRefRegex.test(content)) {
        legacyRefViolations.push(path.relative(frontRoot, filePath));
      }
    }

    expect(violations).toEqual([]);
    expect(legacyRefViolations).toEqual([]);
  });
});
