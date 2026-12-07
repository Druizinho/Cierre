import { AlertTriangle } from 'lucide-react';
import type { ReviewAlertItem } from '../types/domain';
import { formatDateVE, formatIntegerVE, formatSignedBs } from '../utils/formatters';

export interface UnclassifiedRowsBannerProps {
  unclassifiedCount: number;
  items: ReviewAlertItem[];
}

export function UnclassifiedRowsBanner({
  unclassifiedCount,
  items,
}: UnclassifiedRowsBannerProps) {
  if (unclassifiedCount <= 0 || items.length === 0) {
    return null;
  }

  return (
    <section
      aria-label="Alertas de clasificacion manual"
      style={{
        backgroundColor: 'var(--color-warning-bg)',
        border: '1px solid var(--color-warning-border)',
        borderRadius: 'var(--radius-lg)',
        padding: 'var(--space-5)',
        display: 'flex',
        flexDirection: 'column',
        gap: 'var(--space-4)',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'flex-start',
          gap: 'var(--space-3)',
          color: 'var(--color-warning)',
        }}
      >
        <AlertTriangle
          size={20}
          strokeWidth={1.75}
          aria-hidden="true"
          style={{ marginTop: '2px' }}
        />
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' }}>
          <h2
            style={{
              fontSize: 'var(--text-base)',
              fontWeight: 600,
              color: 'var(--color-warning)',
            }}
          >
            <span className="tabular-nums">{formatIntegerVE(unclassifiedCount)}</span>{' '}
            {unclassifiedCount === 1
              ? 'movimiento requiere revision manual'
              : 'movimientos requieren revision manual'}
          </h2>
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
            Revise las siguientes filas en la hoja{' '}
            <strong>1_Movimientos_Diarios</strong> del Excel descargado y ajuste la categoria
            en <strong>Columna H (Categoria Manual - Opcional)</strong> sin romper las formulas
            de <strong>2_Cuadro_Abuela</strong>.
          </p>
        </div>
      </div>

      <div className="table-scroll-container">
        <table>
          <thead>
            <tr>
              <th scope="col" className="num-col">
                Fila Excel
              </th>
              <th scope="col">Fecha</th>
              <th scope="col">Referencia</th>
              <th scope="col">Concepto</th>
              <th scope="col" className="num-col">
                Monto (Bs)
              </th>
              <th scope="col">Categoria</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const isCredit = item.movement_type === 'NC';
              return (
                <tr key={`${item.excel_row}-${item.reference}-${item.tx_date}`}>
                  <td className="num-col tabular-nums" style={{ fontWeight: 600 }}>
                    {item.excel_row}
                  </td>
                  <td className="tabular-nums" style={{ whiteSpace: 'nowrap' }}>
                    {formatDateVE(item.tx_date)}
                  </td>
                  <td className="tabular-nums" style={{ whiteSpace: 'nowrap' }}>
                    {item.reference || '-'}
                  </td>
                  <td>
                    <div style={{ fontWeight: 500, color: 'var(--text-primary)' }}>
                      {item.description}
                    </div>
                    {item.review_reason && (
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
                        {item.review_reason}
                      </div>
                    )}
                  </td>
                  <td className="num-col tabular-nums">
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        justifyContent: 'flex-end',
                        gap: 'var(--space-2)',
                      }}
                    >
                      <span
                        className={`badge ${isCredit ? 'badge-credit' : 'badge-debit'}`}
                      >
                        {item.movement_type}
                      </span>
                      <span className={isCredit ? 'amount-credit' : 'amount-debit'}>
                        {formatSignedBs(item.amount, item.movement_type)}
                      </span>
                    </span>
                  </td>
                  <td>
                    <span className="badge badge-warning">{item.assigned_category}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
