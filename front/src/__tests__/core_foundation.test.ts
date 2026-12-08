// @vitest-environment jsdom
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {
  formatBs,
  formatSignedBs,
  formatIntegerVE,
  formatDateVE,
  buildConciliacionFiscalRows,
  syncThemeColorMeta,
} from '../utils/formatters';
import {
  apiClient,
  firmsApi,
  statementsApi,
  setAuthToken,
  getAuthToken,
  BDV_SAMPLE_STATEMENT_604,
  BDT_SAMPLE_STATEMENT_230,
} from '../api/client';
import { AuthProvider, useAuth } from '../context/AuthContext';
import type { StatementTotalsSummary } from '../types/domain';
import { ALL_CATEGORY_CODES, INFLOW_CATEGORIES, SUDEBAN_BANKS } from '../types/domain';

const SAMPLE_TOTALS: StatementTotalsSummary = {
  total_credits: 125400.5,
  total_debits: 98500.25,
  credits_count: 76,
  debits_count: 154,
  by_category: {
    LIQ_POS: 80000.0,
    PAGO_MOVIL: 45000.5,
    ABONO_INT: 400.0,
    OTROS_CREDITOS: 0.0,
  },
  comision_pm_otros: 1200.5,
  comision_pm_bdv: 350.25,
  comision_transf: 840.0,
  comision_pos: 2150.75,
  comision_otra: 110.0,
  subtotal_comisiones_bancarias: 4651.5,
  mto_cta: 250.0,
  igtf_impuesto: 980.0,
  ret_islr: 120.5,
  otros_egresos: 92498.25,
  total_columna_h: 4651.5,
  total_gastos_deducibles: 4901.5,
  total_cargos_bancarios_fiscales: 6002.0,
};

describe('Venezuelan Financial Formatters', () => {
  it('formats Bs amounts with dot thousands and comma 2 fixed decimals', () => {
    expect(formatBs(1234567.89)).toBe('1.234.567,89');
    expect(formatBs(0)).toBe('0,00');
    expect(formatBs(6839)).toBe('6.839,00');
    expect(formatBs(52114.23)).toBe('52.114,23');
    expect(formatBs(-1234.5)).toBe('-1.234,50');
  });

  it('formats signed Bs amounts with explicit polarity symbols', () => {
    expect(formatSignedBs(52114.23, 'NC')).toBe('+52.114,23 Bs');
    expect(formatSignedBs(6839, 'ND')).toBe('-6.839,00 Bs');
    expect(formatSignedBs(0, 'NC')).toBe('0,00 Bs');
    expect(formatSignedBs(0, 'ND')).toBe('0,00 Bs');
    expect(formatSignedBs(0, 'neutral')).toBe('0,00 Bs');
  });

  it('formats Venezuelan integers with dot thousands separator', () => {
    expect(formatIntegerVE(1234)).toBe('1.234');
    expect(formatIntegerVE(604)).toBe('604');
    expect(formatIntegerVE(0)).toBe('0');
  });

  it('formats ISO dates to DD/MM/YYYY without UTC timezone day shift', () => {
    expect(formatDateVE('2026-10-01')).toBe('01/10/2026');
    expect(formatDateVE('2026-10-31T00:00:00Z')).toBe('31/10/2026');
    expect(formatDateVE(null)).toBe('-');
    expect(formatDateVE(undefined)).toBe('-');
    expect(formatDateVE('')).toBe('-');
  });
});

describe('2_Conciliacion_Fiscal 11-row breakdown', () => {
  it('builds exact 11 rows corresponding to Excel rows 41..52', () => {
    const rows = buildConciliacionFiscalRows(SAMPLE_TOTALS);
    expect(rows).toHaveLength(11);
    expect(rows.map((r) => r.excelRow)).toEqual([41, 42, 43, 44, 45, 46, 47, 48, 49, 51, 52]);

    const row42 = rows.find((r) => r.excelRow === 42);
    const row46 = rows.find((r) => r.excelRow === 46);
    const row51 = rows.find((r) => r.excelRow === 51);
    const row52 = rows.find((r) => r.excelRow === 52);

    expect(row42).toMatchObject({
      code: 'COMISION_PM_BDV',
      kind: 'detail',
      amount: SAMPLE_TOTALS.comision_pm_bdv,
    });
    expect(row46).toMatchObject({
      code: 'SUBTOTAL_COMISIONES',
      kind: 'subtotal',
      amount: SAMPLE_TOTALS.subtotal_comisiones_bancarias,
    });
    expect(row51).toMatchObject({
      code: 'TOTAL_GASTOS_DEDUCIBLES',
      kind: 'total',
      amount: SAMPLE_TOTALS.total_gastos_deducibles,
    });
    expect(row52).toMatchObject({
      code: 'TOTAL_CARGOS_FISCALES',
      kind: 'total',
      amount: SAMPLE_TOTALS.total_cargos_bancarios_fiscales,
    });
  });
});

describe('Theme & PWA Meta Synchronization', () => {
  beforeEach(() => {
    document.head.innerHTML = '<meta name="theme-color" content="#f8f7f4" />';
    document.documentElement.removeAttribute('data-theme');
  });

  it('syncs data-theme attribute and theme-color meta tag for dark and light modes', () => {
    syncThemeColorMeta('dark');
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute('content')).toBe('#111110');

    syncThemeColorMeta('light');
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute('content')).toBe('#f8f7f4');
  });
});

describe('Domain constants and deterministic bank fixtures', () => {
  it('exports 13 universal categories, 4 inflow categories, and SUDEBAN banks', () => {
    expect(ALL_CATEGORY_CODES).toHaveLength(13);
    expect(INFLOW_CATEGORIES).toEqual(['LIQ_POS', 'PAGO_MOVIL', 'ABONO_INT', 'OTROS_CREDITOS']);
    expect(SUDEBAN_BANKS.find((b) => b.code === 'BDV')?.sudebanCode).toBe('0102');
    expect(SUDEBAN_BANKS.find((b) => b.code === 'BDT')?.sudebanCode).toBe('0175');
  });

  it('provides mathematically consistent BDV (604 tx) and BDT (230 tx) fixtures', () => {
    expect(BDV_SAMPLE_STATEMENT_604.sudeban_code).toBe('0102');
    expect(BDV_SAMPLE_STATEMENT_604.account_number).toBe('0102****7885');
    expect(BDV_SAMPLE_STATEMENT_604.transactions_count).toBe(604);
    expect(
      BDV_SAMPLE_STATEMENT_604.totals_summary.credits_count +
        BDV_SAMPLE_STATEMENT_604.totals_summary.debits_count,
    ).toBe(604);

    expect(BDT_SAMPLE_STATEMENT_230.sudeban_code).toBe('0175');
    expect(BDT_SAMPLE_STATEMENT_230.account_number).toBe('0175-****-**-*****4041');
    expect(BDT_SAMPLE_STATEMENT_230.transactions_count).toBe(230);
    expect(BDT_SAMPLE_STATEMENT_230.totals_summary.debits_count).toBe(154);
    expect(BDT_SAMPLE_STATEMENT_230.totals_summary.credits_count).toBe(76);
  });
});

describe('API Client contracts & sanitization', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    setAuthToken(null);
  });

  it('forwards non-empty admin fields in firmsApi.createFirm payload', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValueOnce({
      data: {
        id: 'firm-123',
        name: 'Firma Contable Andina',
        rif: 'J-50012345-6',
        contact_email: 'admin@andina.ve',
        is_active: true,
        created_at: '2026-10-01T10:00:00Z',
      },
    });

    const created = await firmsApi.createFirm({
      name: 'Firma Contable Andina',
      rif: 'J-50012345-6',
      admin_full_name: 'Carlos Perez',
      admin_email: 'admin@andina.ve',
      admin_password: '  clave123  ',
    });

    expect(postSpy).toHaveBeenCalledWith('/api/firms', {
      name: 'Firma Contable Andina',
      rif: 'J-50012345-6',
      contact_email: 'admin@andina.ve',
      is_active: true,
      admin_full_name: 'Carlos Perez',
      admin_email: 'admin@andina.ve',
      admin_password: 'clave123',
    });
    expect(created.id).toBe('firm-123');
  });

  it('stores and retrieves bearer token safely', () => {
    expect(getAuthToken()).toBeNull();
    setAuthToken('jwt-token-abc');
    expect(getAuthToken()).toBe('jwt-token-abc');
  });

  it('propagates /api/statements/process errors without silent fallback to /parse or /export-excel', async () => {
    const serverError = {
      isAxiosError: true,
      response: { status: 502, data: { detail: 'Storage unavailable' } },
    };

    const postSpy = vi.spyOn(apiClient, 'post').mockRejectedValueOnce(serverError);

    const pdfFile = new File(['%PDF-1.4'], 'bdt_octubre.pdf', { type: 'application/pdf' });
    await expect(
      statementsApi.processStatement({
        companyId: 'comp-bdt-001',
        periodLabel: 'OCTUBRE 2026',
        file: pdfFile,
      }),
    ).rejects.toEqual(serverError);

    expect(postSpy).toHaveBeenCalledTimes(1);
    expect(postSpy.mock.calls[0][0]).toBe('/api/statements/process');
    const sentFormData = postSpy.mock.calls[0][1] as FormData;
    expect(sentFormData.get('company_id')).toBe('comp-bdt-001');
    expect(sentFormData.get('period_label')).toBe('OCTUBRE 2026');
    expect(sentFormData.get('file')).toBe(pdfFile);
    expect(sentFormData.get('bank_code')).toBeNull();
  });
});

function AuthHarness() {
  const { user, theme, isOnline, toggleTheme, signOut } = useAuth();
  return React.createElement(
    'div',
    null,
    React.createElement('span', { 'data-testid': 'user-role' }, user?.role ?? 'none'),
    React.createElement('span', { 'data-testid': 'theme-val' }, theme),
    React.createElement('span', { 'data-testid': 'online-val' }, isOnline ? 'online' : 'offline'),
    React.createElement('button', { type: 'button', onClick: toggleTheme }, 'Toggle Theme'),
    React.createElement('button', { type: 'button', onClick: () => void signOut() }, 'Sign Out'),
  );
}

describe('AuthContext & Provider', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    document.head.innerHTML = '<meta name="theme-color" content="#f8f7f4" />';
  });

  it('manages initialUser state, theme toggling, online/offline events, and signOut', async () => {
    const user = userEvent.setup();
    render(
      React.createElement(AuthProvider, {
        initialUser: {
          id: 'user-firm-1',
          email: 'contador@firma.ve',
          role: 'accounting_firm',
          full_name: 'Lic. Maria Gonzalez',
          firm_id: 'firm-001',
          company_id: null,
        },
        children: React.createElement(AuthHarness),
      }),
    );

    expect(screen.getByTestId('user-role').textContent).toBe('accounting_firm');
    expect(screen.getByTestId('theme-val').textContent).toBe('light');

    await user.click(screen.getByText('Toggle Theme'));
    expect(screen.getByTestId('theme-val').textContent).toBe('dark');
    expect(localStorage.getItem('cierre_theme')).toBe('dark');
    expect(document.querySelector('meta[name="theme-color"]')?.getAttribute('content')).toBe('#111110');

    act(() => {
      window.dispatchEvent(new Event('offline'));
    });
    expect(screen.getByTestId('online-val').textContent).toBe('offline');

    act(() => {
      window.dispatchEvent(new Event('online'));
    });
    expect(screen.getByTestId('online-val').textContent).toBe('online');

    await user.click(screen.getByText('Sign Out'));
    expect(screen.getByTestId('user-role').textContent).toBe('none');
  });
});
