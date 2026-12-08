import { describe, it, expect } from 'vitest';
import {
  filterReviewAlerts,
  normalizeSearchText,
  type AlertMovementFilter,
} from '../utils/alertSearch';
import type { ReviewAlertItem } from '../types/domain';

const SAMPLE_ALERTS: ReviewAlertItem[] = [
  {
    excel_row: 118,
    tx_date: '2026-10-08',
    reference: '0120200010268',
    description: 'TRF MB A TERCEROS PROVEEDOR LOGISTICA',
    movement_type: 'ND',
    amount: 6839.0,
    assigned_category: 'OTROS_EGRESOS',
    review_reason: 'Debito sin regla automatica en Columna H',
  },
  {
    excel_row: 402,
    tx_date: '2026-10-21',
    reference: '0004501928374',
    description: 'CARGO ESPECIAL MANTENIMIENTO POS COMERCIO',
    movement_type: 'ND',
    amount: 14250.5,
    assigned_category: 'COMISION_POS',
    review_reason: 'Comision con monto variable requiere validacion',
  },
  {
    excel_row: 515,
    tx_date: '2026-10-25',
    reference: '',
    description: 'ABONO INTERESES BANCARIOS ESPECIAL',
    movement_type: 'NC',
    amount: 1234.56,
    assigned_category: 'OTROS_CREDITOS',
    review_reason: 'Credito no identificado para conciliacion',
  },
];

describe('normalizeSearchText', () => {
  it('strips diacritics, lowercases, and trims whitespace', () => {
    expect(normalizeSearchText('  Comisión Pago Móvil  ')).toBe('comision pago movil');
    expect(normalizeSearchText('CRÉDITO BANCARIO')).toBe('credito bancario');
  });
});

describe('filterReviewAlerts', () => {
  it('returns all items preserving order when query is empty and filter is ALL', () => {
    const result = filterReviewAlerts(SAMPLE_ALERTS, '   ', 'ALL');
    expect(result).toEqual(SAMPLE_ALERTS);
  });

  it('filters by movementFilter ND and NC', () => {
    const filters: AlertMovementFilter[] = ['ND', 'NC'];
    expect(filterReviewAlerts(SAMPLE_ALERTS, '', filters[0]).map((i) => i.excel_row)).toEqual([
      118, 402,
    ]);
    expect(filterReviewAlerts(SAMPLE_ALERTS, '', filters[1]).map((i) => i.excel_row)).toEqual([
      515,
    ]);
  });

  it('matches description and review_reason case- and accent-insensitively', () => {
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'logística').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'validación').map((i) => i.excel_row),
    ).toEqual([402]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'conciliación').map((i) => i.excel_row),
    ).toEqual([515]);
  });

  it('matches leading-zero references and fallback hyphen when reference is empty', () => {
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '0120200010268').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '000450').map((i) => i.excel_row),
    ).toEqual([402]);

    const noHyphenNcAlerts: ReviewAlertItem[] = [
      {
        excel_row: 601,
        tx_date: '25/10/2026',
        reference: '',
        description: 'ABONO SIN REFERENCIA',
        movement_type: 'NC',
        amount: 500.0,
        assigned_category: 'OTROS_CREDITOS',
        review_reason: 'Credito manual',
      },
      {
        excel_row: 602,
        tx_date: '25/10/2026',
        reference: '9999',
        description: 'ABONO CON REFERENCIA',
        movement_type: 'NC',
        amount: 500.0,
        assigned_category: 'OTROS_CREDITOS',
        review_reason: 'Credito manual',
      },
    ];
    expect(filterReviewAlerts([noHyphenNcAlerts[0]], '-').map((i) => i.excel_row)).toEqual([601]);
    expect(filterReviewAlerts([noHyphenNcAlerts[1]], '-')).toEqual([]);
    expect(filterReviewAlerts(noHyphenNcAlerts, '-').map((i) => i.excel_row)).toEqual([601]);
  });

  it('matches excel_row numbers without confusing them with signed amounts', () => {
    expect(filterReviewAlerts(SAMPLE_ALERTS, '118').map((i) => i.excel_row)).toEqual([118]);
    expect(filterReviewAlerts(SAMPLE_ALERTS, '402').map((i) => i.excel_row)).toEqual([402]);
    expect(filterReviewAlerts(SAMPLE_ALERTS, '-118')).toEqual([]);
  });

  it('matches both ISO YYYY-MM-DD and VE DD/MM/YYYY dates without amount collisions', () => {
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '2026-10-08').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '21/10/2026').map((i) => i.excel_row),
    ).toEqual([402]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '25/10/2026').map((i) => i.excel_row),
    ).toEqual([515]);
  });

  it('matches category code, spaced category code, and Spanish category label', () => {
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'COMISION_POS').map((i) => i.excel_row),
    ).toEqual([402]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'otros egresos').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'Otros Créditos').map((i) => i.excel_row),
    ).toEqual([515]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'Mantenimiento POS').map((i) => i.excel_row),
    ).toEqual([402]);
  });

  it('matches VE, plain dot/comma, partial, signed, and pasted Bs amounts', () => {
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '6.839,00').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '6839,00').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '6839.00').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '6839').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '14.250,5').map((i) => i.excel_row),
    ).toEqual([402]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '1.234.5').map((i) => i.excel_row),
    ).toEqual([515]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '-6.839,00 Bs').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '-6.839,00 Bs.').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'Bs. 1.234,56').map((i) => i.excel_row),
    ).toEqual([515]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'Bs.1.234,56').map((i) => i.excel_row),
    ).toEqual([515]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '+Bs.1.234,56').map((i) => i.excel_row),
    ).toEqual([515]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'Bs.-6.839,00').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '1.234.').map((i) => i.excel_row),
    ).toEqual([515]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '1,234.').map((i) => i.excel_row),
    ).toEqual([515]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, '+1.234,56bs').map((i) => i.excel_row),
    ).toEqual([515]);
    // Sign enforces polarity and never falls back to unsigned text match
    expect(filterReviewAlerts(SAMPLE_ALERTS, '+6.839,00')).toEqual([]);
    expect(filterReviewAlerts(SAMPLE_ALERTS, '-1.234,56')).toEqual([]);
  });

  it('requires all space-separated tokens to match AND combines with movementFilter', () => {
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'proveedor 08/10/2026', 'ND').map((i) => i.excel_row),
    ).toEqual([118]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'proveedor 08/10/2026', 'NC'),
    ).toEqual([]);
    expect(
      filterReviewAlerts(SAMPLE_ALERTS, 'comision 14.250,50').map((i) => i.excel_row),
    ).toEqual([402]);
  });
});
