import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Search, XCircle } from 'lucide-react';
import type { ReviewAlertItem } from '../types/domain';
import { filterReviewAlerts, type AlertMovementFilter } from '../utils/alertSearch';
import { formatDateVE, formatIntegerVE, formatSignedBs } from '../utils/formatters';

export interface UnclassifiedRowsBannerProps {
  unclassifiedCount: number;
  items: ReviewAlertItem[];
}

export function UnclassifiedRowsBanner({
  unclassifiedCount,
  items,
}: UnclassifiedRowsBannerProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [movementFilter, setMovementFilter] = useState<AlertMovementFilter>('ALL');
  const searchInputId = useId();
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setSearchQuery('');
    setMovementFilter('ALL');
  }, [items]);

  const totalCount = items.length;
  const { ndCount, ncCount } = useMemo(() => {
    let nd = 0;
    let nc = 0;
    for (const item of items) {
      if (item.movement_type === 'ND') {
        nd += 1;
      } else if (item.movement_type === 'NC') {
        nc += 1;
      }
    }
    return { ndCount: nd, ncCount: nc };
  }, [items]);

  const filteredItems = useMemo(
    () => filterReviewAlerts(items, searchQuery, movementFilter),
    [items, searchQuery, movementFilter],
  );

  if (unclassifiedCount <= 0 || items.length === 0) {
    return null;
  }

  function handleClearSearch() {
    setSearchQuery('');
    searchInputRef.current?.focus();
  }

  function handleResetFilters() {
    setSearchQuery('');
    setMovementFilter('ALL');
    searchInputRef.current?.focus();
  }

  const filterChips: ReadonlyArray<{ key: AlertMovementFilter; label: string }> = [
    { key: 'ALL', label: `Todos (${formatIntegerVE(totalCount)})` },
    { key: 'ND', label: `Debitos ND (${formatIntegerVE(ndCount)})` },
    { key: 'NC', label: `Creditos NC (${formatIntegerVE(ncCount)})` },
  ];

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
            de <strong>2_Conciliacion_Fiscal</strong>.
          </p>
        </div>
      </div>

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-3)',
        }}
      >
        <div style={{ position: 'relative', flex: '1 1 280px', maxWidth: '460px' }}>
          <label htmlFor={searchInputId} className="sr-only">
            Buscar alertas por concepto, referencia, fecha, fila o monto
          </label>
          <Search
            size={16}
            strokeWidth={1.75}
            aria-hidden="true"
            style={{
              position: 'absolute',
              left: '12px',
              top: '50%',
              transform: 'translateY(-50%)',
              color: 'var(--text-muted)',
              pointerEvents: 'none',
            }}
          />
          <input
            ref={searchInputRef}
            id={searchInputId}
            type="text"
            role="searchbox"
            name="alert-search"
            autoComplete="off"
            className="input"
            placeholder="Buscar por concepto, referencia, fecha, fila o monto..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            style={{
              backgroundColor: 'var(--bg-surface)',
              paddingLeft: '38px',
              paddingRight: searchQuery ? '38px' : 'var(--space-3)',
            }}
          />
          {searchQuery && (
            <button
              type="button"
              className="btn-ghost"
              aria-label="Limpiar busqueda de alertas"
              onClick={handleClearSearch}
              style={{
                position: 'absolute',
                right: '6px',
                top: '50%',
                transform: 'translateY(-50%)',
                border: 'none',
                minWidth: '28px',
                minHeight: '28px',
                padding: '4px',
                borderRadius: 'var(--radius-sm)',
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
              }}
            >
              <XCircle size={15} strokeWidth={1.75} aria-hidden="true" />
            </button>
          )}
        </div>

        <div
          role="group"
          aria-label="Filtrar alertas por tipo de movimiento"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            gap: 'var(--space-2)',
          }}
        >
          {filterChips.map((chip) => {
            const isActive = movementFilter === chip.key;
            return (
              <button
                key={chip.key}
                type="button"
                className="chip tabular-nums"
                aria-pressed={isActive}
                onClick={() => setMovementFilter(chip.key)}
                style={isActive ? undefined : { backgroundColor: 'var(--bg-surface)' }}
              >
                {chip.label}
              </button>
            );
          })}
        </div>

        <p
          role="status"
          aria-live="polite"
          className="tabular-nums"
          style={{
            fontSize: 'var(--text-xs)',
            fontWeight: 500,
            color: 'var(--text-secondary)',
            marginLeft: 'auto',
          }}
        >
          Mostrando {formatIntegerVE(filteredItems.length)} de {formatIntegerVE(items.length)}{' '}
          alertas
        </p>
      </div>

      {filteredItems.length > 0 ? (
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
              {filteredItems.map((item) => {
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
      ) : (
        <div
          style={{
            backgroundColor: 'var(--bg-surface)',
            border: '1px solid var(--border-default)',
            borderRadius: 'var(--radius-md)',
            padding: 'var(--space-6) var(--space-4)',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 'var(--space-3)',
            textAlign: 'center',
          }}
        >
          <Search
            size={20}
            strokeWidth={1.75}
            aria-hidden="true"
            style={{ color: 'var(--text-muted)' }}
          />
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
            No se encontraron alertas que coincidan con los filtros aplicados.
          </p>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleResetFilters}
          >
            Limpiar filtros
          </button>
        </div>
      )}
    </section>
  );
}
