import { Download, FileSpreadsheet } from 'lucide-react';
import {
  CATEGORY_LABELS,
  INFLOW_CATEGORIES,
  type GeneratedStatementResponse,
} from '../types/domain';
import {
  buildConciliacionFiscalRows,
  formatIntegerVE,
  formatSignedBs,
} from '../utils/formatters';

export interface MonthlySummaryCardProps {
  statement: GeneratedStatementResponse;
  onDownloadExcel?: (statement: GeneratedStatementResponse) => void;
  isDownloading?: boolean;
}

export function MonthlySummaryCard({
  statement,
  onDownloadExcel,
  isDownloading = false,
}: MonthlySummaryCardProps) {
  const { totals_summary: totals } = statement;
  const conciliacionRows = buildConciliacionFiscalRows(totals);

  return (
    <section
      className="card"
      aria-label="Resumen mensual contable y Cuadro de Conciliacion Fiscal"
      style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-5)' }}
    >
      <div className="card-header" style={{ marginBottom: 0, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
            <FileSpreadsheet size={20} strokeWidth={1.75} aria-hidden="true" />
            <h2 className="card-title">Resumen Mensual Contable</h2>
          </div>
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              gap: 'var(--space-2)',
              fontSize: 'var(--text-xs)',
              color: 'var(--text-muted)',
            }}
          >
            <span className="badge badge-info">{statement.period_label}</span>
            <span className="badge badge-info tabular-nums">
              {statement.sudeban_code
                ? `${statement.sudeban_code} · ${statement.bank_name || statement.bank_code}`
                : statement.bank_name || statement.bank_code}
            </span>
            {statement.account_number && (
              <span className="badge badge-info tabular-nums">
                Cuenta: {statement.account_number}
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          className="btn btn-primary"
          disabled={isDownloading}
          onClick={() => onDownloadExcel?.(statement)}
        >
          <Download size={16} strokeWidth={1.75} aria-hidden="true" />
          {isDownloading ? 'Descargando Excel...' : 'Descargar Excel (.xlsx)'}
        </button>
      </div>

      {/* Totales Generales del Periodo */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-2)',
            }}
          >
            <span className="kpi-label">Total Entradas (Creditos)</span>
            <span className="badge badge-credit">NC</span>
          </div>
          <span className="kpi-value amount-credit tabular-nums">
            {formatSignedBs(totals.total_credits, 'NC')}
          </span>
          <span className="tabular-nums" style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
            {formatIntegerVE(totals.credits_count)} creditos
          </span>
        </div>

        <div className="kpi-card">
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-2)',
            }}
          >
            <span className="kpi-label">Total Salidas (Debitos)</span>
            <span className="badge badge-debit">ND</span>
          </div>
          <span className="kpi-value amount-debit tabular-nums">
            {formatSignedBs(totals.total_debits, 'ND')}
          </span>
          <span className="tabular-nums" style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
            {formatIntegerVE(totals.debits_count)} debitos
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Movimientos Extraidos</span>
          <span className="kpi-value tabular-nums">
            {formatIntegerVE(statement.transactions_count)}
          </span>
          <span className="tabular-nums" style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
            {formatIntegerVE(totals.debits_count)} debitos / {formatIntegerVE(totals.credits_count)} creditos
          </span>
        </div>
      </div>

      {/* 4 Tarjetas KPI de Ingresos */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
        <h3 style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
          Ingresos por Concepto (Creditos NC)
        </h3>
        <div className="kpi-grid">
          {INFLOW_CATEGORIES.map((categoryCode) => {
            const amount = totals.by_category?.[categoryCode] ?? 0;
            const hasPositive = Math.abs(amount) >= 0.005;
            return (
              <div key={categoryCode} className="kpi-card">
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 'var(--space-2)',
                  }}
                >
                  <span className="kpi-label">{CATEGORY_LABELS[categoryCode]}</span>
                  <span className="badge badge-credit">{categoryCode}</span>
                </div>
                <span
                  className={`kpi-value tabular-nums ${hasPositive ? 'amount-credit' : ''}`}
                  style={{ fontSize: 'var(--text-lg)' }}
                >
                  {formatSignedBs(amount, 'NC')}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Desglose de 11 Filas de 2_Conciliacion_Fiscal (Filas 41..52) */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 'var(--space-2)',
          }}
        >
          <h3 style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
            Desglose Fiscal y Comisiones — 2_Conciliacion_Fiscal (Filas 41..52)
          </h3>
          <span className="tabular-nums" style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
            11 conceptos deterministas
          </span>
        </div>

        <div className="table-scroll-container">
          <table>
            <thead>
              <tr>
                <th scope="col">Fila / Concepto Contable</th>
                <th scope="col" className="num-col">
                  Monto (Bs)
                </th>
              </tr>
            </thead>
            <tbody>
              {conciliacionRows.map((row) => {
                const isTotal = row.kind === 'total';
                const isSubtotal = row.kind === 'subtotal';
                const isEmphasized = isTotal || isSubtotal;
                const rowBackground = isTotal
                  ? 'var(--bg-subtle)'
                  : isSubtotal
                    ? 'var(--bg-app)'
                    : undefined;

                return (
                  <tr
                    key={row.excelRow}
                    data-excel-row={row.excelRow}
                    data-row-kind={row.kind}
                    style={{
                      backgroundColor: rowBackground,
                      borderTop: isEmphasized
                        ? '1px solid var(--border-strong)'
                        : undefined,
                    }}
                  >
                    <td
                      style={{
                        backgroundColor: rowBackground,
                        fontWeight: isEmphasized ? 600 : 400,
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          flexWrap: 'wrap',
                          gap: 'var(--space-2)',
                        }}
                      >
                        <span
                          className="badge badge-info tabular-nums"
                          style={{ minWidth: '58px', justifyContent: 'center' }}
                        >
                          Fila {row.excelRow}
                        </span>
                        <span style={{ color: 'var(--text-primary)' }}>{row.label}</span>
                        {row.kind === 'detail' && (
                          <span
                            style={{
                              fontSize: 'var(--text-xs)',
                              color: 'var(--text-muted)',
                            }}
                          >
                            {row.code}
                          </span>
                        )}
                      </div>
                    </td>
                    <td
                      className={`num-col tabular-nums ${
                        Math.abs(row.amount) >= 0.005 ? 'amount-debit' : ''
                      }`}
                      style={{
                        backgroundColor: rowBackground,
                        fontWeight: isTotal ? 700 : isSubtotal ? 600 : 500,
                      }}
                    >
                      {formatSignedBs(row.amount, 'ND')}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
