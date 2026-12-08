// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PdfDropzone } from '../components/PdfDropzone';
import { UnclassifiedRowsBanner } from '../components/UnclassifiedRowsBanner';
import { MonthlySummaryCard } from '../components/MonthlySummaryCard';
import { BDV_SAMPLE_STATEMENT_604, BDT_SAMPLE_STATEMENT_230 } from '../api/client';
import type { ReviewAlertItem } from '../types/domain';

afterEach(() => {
  cleanup();
});

describe('UnclassifiedRowsBanner', () => {
  it('renders nothing when unclassifiedCount is 0', () => {
    const { container } = render(
      <UnclassifiedRowsBanner unclassifiedCount={0} items={[]} />,
    );
    expect(container.firstChild).toBeNull();
  });

  it('renders exact Excel rows, leading-zero references, DD/MM/YYYY dates, and signed amounts', () => {
    render(
      <UnclassifiedRowsBanner
        unclassifiedCount={BDV_SAMPLE_STATEMENT_604.unclassified_rows_count}
        items={BDV_SAMPLE_STATEMENT_604.unclassified_rows_detail}
      />,
    );

    expect(screen.getByText(/revision manual/i)).toBeTruthy();
    expect(screen.getByText('1_Movimientos_Diarios')).toBeInTheDocument();
    expect(screen.getByText('2_Conciliacion_Fiscal')).toBeInTheDocument();
    expect(screen.getByText(/Columna H \(Categoria Manual - Opcional\)/i)).toBeInTheDocument();
    expect(screen.getByText('118')).toBeTruthy();
    expect(screen.getByText('0120200010268')).toBeTruthy();
    expect(screen.getByText('08/10/2026')).toBeTruthy();
    expect(screen.getByText('-6.839,00 Bs')).toBeTruthy();
    expect(screen.getByText('402')).toBeTruthy();
    expect(screen.getByText('0004501928374')).toBeTruthy();
    expect(screen.getByText('21/10/2026')).toBeTruthy();
    expect(screen.getByText('-14.250,50 Bs')).toBeTruthy();
    expect(BDT_SAMPLE_STATEMENT_230.unclassified_rows_detail[0].review_reason).toContain(
      'Columna H',
    );
  });

  it('renders all 38 mixed ND and NC alert rows in tbody without truncation or pagination', () => {
    const ndItems: ReviewAlertItem[] = Array.from({ length: 35 }, (_, idx) => {
      const day = String((idx % 28) + 1).padStart(2, '0');
      const refNum = String(100000 + idx).padStart(10, '0');
      return {
        excel_row: 20 + idx,
        tx_date: `2026-10-${day}`,
        reference: refNum,
        description: `EGRESO MANUAL PROVEEDOR ${idx + 1}`,
        movement_type: 'ND',
        amount: 1000 + idx + 0.25,
        assigned_category: 'OTROS_EGRESOS',
        review_reason: 'Debito sin regla automatica en Columna H',
      };
    });

    const ncItems: ReviewAlertItem[] = Array.from({ length: 3 }, (_, idx) => ({
      excel_row: 100 + idx,
      tx_date: `2026-10-${String(10 + idx).padStart(2, '0')}`,
      reference: `99000000${idx + 1}`,
      description: `ABONO MANUAL NO IDENTIFICADO ${idx + 1}`,
      movement_type: 'NC',
      amount: 2500 + idx + 0.5,
      assigned_category: 'OTROS_CREDITOS',
      review_reason: 'Credito sin regla automatica en Columna H',
    }));

    const mixedItems = [...ndItems, ...ncItems];
    expect(mixedItems).toHaveLength(38);

    const { container } = render(
      <UnclassifiedRowsBanner unclassifiedCount={mixedItems.length} items={mixedItems} />,
    );

    expect(screen.getByText(/Columna H \(Categoria Manual - Opcional\)/i)).toBeInTheDocument();
    const heading = screen.getByRole('heading', { level: 2 });
    expect(within(heading).getByText('38')).toBeInTheDocument();
    expect(heading).toHaveTextContent(/38\s+movimientos requieren revision manual/i);

    const tbody = container.querySelector('tbody');
    expect(tbody).not.toBeNull();
    const rows = within(tbody!).getAllByRole('row');
    expect(rows).toHaveLength(38);

    mixedItems.forEach((item, index) => {
      const row = rows[index];
      const day = item.tx_date.slice(8, 10);
      const month = item.tx_date.slice(5, 7);
      const year = item.tx_date.slice(0, 4);
      const expectedDate = `${day}/${month}/${year}`;

      expect(within(row).getByText(String(item.excel_row))).toBeInTheDocument();
      expect(within(row).getByText(expectedDate)).toBeInTheDocument();
      expect(within(row).getByText(item.reference)).toBeInTheDocument();
      expect(within(row).getByText(item.description)).toBeInTheDocument();
      expect(within(row).getByText(item.movement_type)).toBeInTheDocument();
      expect(within(row).getByText(item.assigned_category)).toBeInTheDocument();

      const expectedSign = item.movement_type === 'NC' ? '+' : '-';
      const [intPart, decPart] = item.amount.toFixed(2).split('.');
      const dottedInt = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
      expect(
        within(row).getByText(`${expectedSign}${dottedInt},${decPart} Bs`),
      ).toBeInTheDocument();
    });
  });

  it('renders searchbox, movement filter chips with counts, and live status counter, and filters interactively', async () => {
    const user = userEvent.setup();
    const alerts: ReviewAlertItem[] = [
      ...BDV_SAMPLE_STATEMENT_604.unclassified_rows_detail,
      {
        excel_row: 510,
        tx_date: '2026-10-28',
        reference: '8800112233',
        description: 'ABONO EXTRAORDINARIO CLIENTE VIP',
        movement_type: 'NC',
        amount: 3450.75,
        assigned_category: 'OTROS_CREDITOS',
        review_reason: 'Credito sin regla automatica en Columna H',
      },
    ];

    const { container } = render(
      <UnclassifiedRowsBanner unclassifiedCount={alerts.length} items={alerts} />,
    );

    const searchInput = screen.getByRole('searchbox', {
      name: /Buscar alertas por concepto, referencia, fecha, fila o monto/i,
    });
    expect(searchInput).toBeInTheDocument();

    const chipGroup = screen.getByRole('group', {
      name: /Filtrar alertas por tipo de movimiento/i,
    });
    const allChip = within(chipGroup).getByRole('button', { name: /Todos \(3\)/i });
    const ndChip = within(chipGroup).getByRole('button', { name: /Debitos ND \(2\)/i });
    const ncChip = within(chipGroup).getByRole('button', { name: /Creditos NC \(1\)/i });

    expect(allChip).toHaveAttribute('aria-pressed', 'true');
    expect(ndChip).toHaveAttribute('aria-pressed', 'false');
    expect(ncChip).toHaveAttribute('aria-pressed', 'false');

    const status = screen.getByRole('status');
    expect(status).toHaveAttribute('aria-live', 'polite');
    expect(status).toHaveTextContent('Mostrando 3 de 3 alertas');

    // Filter by NC chip
    await user.click(ncChip);
    expect(ncChip).toHaveAttribute('aria-pressed', 'true');
    expect(allChip).toHaveAttribute('aria-pressed', 'false');
    expect(status).toHaveTextContent('Mostrando 1 de 3 alertas');
    expect(within(container.querySelector('tbody')!).getAllByRole('row')).toHaveLength(1);
    expect(screen.getByText('8800112233')).toBeInTheDocument();

    // Filter back to Todos and search by amount
    await user.click(allChip);
    expect(status).toHaveTextContent('Mostrando 3 de 3 alertas');

    await user.type(searchInput, '-6.839,00 Bs');
    expect(status).toHaveTextContent('Mostrando 1 de 3 alertas');
    expect(screen.getByText('0120200010268')).toBeInTheDocument();

    // Clear search using inline button and check focus returns to searchbox
    const clearButton = screen.getByRole('button', { name: /Limpiar busqueda de alertas/i });
    await user.click(clearButton);
    expect(searchInput).toHaveValue('');
    expect(searchInput).toHaveFocus();
    expect(status).toHaveTextContent('Mostrando 3 de 3 alertas');
  });

  it('shows empty-filter state when no alerts match and resets both filters via Limpiar filtros', async () => {
    const user = userEvent.setup();
    render(
      <UnclassifiedRowsBanner
        unclassifiedCount={BDV_SAMPLE_STATEMENT_604.unclassified_rows_count}
        items={BDV_SAMPLE_STATEMENT_604.unclassified_rows_detail}
      />,
    );

    const searchInput = screen.getByRole('searchbox', {
      name: /Buscar alertas por concepto, referencia, fecha, fila o monto/i,
    });
    const ncChip = screen.getByRole('button', { name: /Creditos NC \(0\)/i });

    await user.click(ncChip);
    await user.type(searchInput, 'inexistente');

    expect(screen.getByRole('status')).toHaveTextContent('Mostrando 0 de 2 alertas');
    expect(
      screen.getByText('No se encontraron alertas que coincidan con los filtros aplicados.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();

    const resetButton = screen.getByRole('button', { name: /Limpiar filtros/i });
    await user.click(resetButton);

    expect(searchInput).toHaveValue('');
    expect(searchInput).toHaveFocus();
    expect(screen.getByRole('button', { name: /Todos \(2\)/i })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    expect(screen.getByRole('status')).toHaveTextContent('Mostrando 2 de 2 alertas');
    expect(screen.getByRole('table')).toBeInTheDocument();
  });

  it('resets searchQuery and movementFilter when items prop changes', async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <UnclassifiedRowsBanner
        unclassifiedCount={BDV_SAMPLE_STATEMENT_604.unclassified_rows_count}
        items={BDV_SAMPLE_STATEMENT_604.unclassified_rows_detail}
      />,
    );

    const searchInput = screen.getByRole('searchbox', {
      name: /Buscar alertas por concepto, referencia, fecha, fila o monto/i,
    });
    expect(searchInput).toHaveAttribute('type', 'text');

    await user.click(screen.getByRole('button', { name: /Debitos ND \(2\)/i }));
    await user.type(searchInput, '0120200010268');
    expect(screen.getByRole('status')).toHaveTextContent('Mostrando 1 de 2 alertas');

    rerender(
      <UnclassifiedRowsBanner
        unclassifiedCount={BDT_SAMPLE_STATEMENT_230.unclassified_rows_count}
        items={BDT_SAMPLE_STATEMENT_230.unclassified_rows_detail}
      />,
    );

    expect(searchInput).toHaveValue('');
    expect(
      screen.getByRole('button', {
        name: new RegExp(`Todos \\(${BDT_SAMPLE_STATEMENT_230.unclassified_rows_detail.length}\\)`, 'i'),
      }),
    ).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('status')).toHaveTextContent(
      `Mostrando ${BDT_SAMPLE_STATEMENT_230.unclassified_rows_detail.length} de ${BDT_SAMPLE_STATEMENT_230.unclassified_rows_detail.length} alertas`,
    );
  });
});

describe('MonthlySummaryCard', () => {
  it('renders all 4 inflow KPIs and all 11 rows (41..52) of 2_Conciliacion_Fiscal for BDV (604 tx)', async () => {
    const user = userEvent.setup();
    const onDownload = vi.fn();

    render(
      <MonthlySummaryCard
        statement={BDV_SAMPLE_STATEMENT_604}
        onDownloadExcel={onDownload}
      />,
    );

    expect(
      screen.getByLabelText('Resumen mensual contable y Cuadro de Conciliacion Fiscal'),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', {
        level: 3,
        name: 'Desglose Fiscal y Comisiones — 2_Conciliacion_Fiscal (Filas 41..52)',
      }),
    ).toBeInTheDocument();

    expect(screen.getByText(/0102 · Banco de Venezuela/)).toBeInTheDocument();
    const accountChip = screen.getByText(/0102\*\*\*\*7885/);
    expect(accountChip).toBeInTheDocument();
    expect(accountChip).toHaveClass('tabular-nums');

    expect(screen.getByText('LIQ_POS')).toBeTruthy();
    expect(screen.getByText('PAGO_MOVIL')).toBeTruthy();
    expect(screen.getByText('ABONO_INT')).toBeTruthy();
    expect(screen.getByText('OTROS_CREDITOS')).toBeTruthy();

    expect(screen.getByText('+742.114,23 Bs')).toBeTruthy();
    expect(screen.getByText('+1.234.567,89 Bs')).toBeTruthy();
    expect(screen.getByText('-1.189.420,45 Bs')).toBeTruthy();
    expect(screen.getByText('604')).toBeTruthy();

    const rows = document.querySelectorAll('tr[data-excel-row]');
    expect(rows).toHaveLength(11);
    const excelRowNumbers = Array.from(rows).map((row) =>
      Number(row.getAttribute('data-excel-row')),
    );
    expect(excelRowNumbers).toEqual([41, 42, 43, 44, 45, 46, 47, 48, 49, 51, 52]);

    expect(screen.getByText('Subtotal Comisiones Bancarias')).toBeTruthy();
    expect(
      screen.getByText('TOTAL COMISIONES Y GASTOS BANCARIOS DEDUCIBLES DEL MES'),
    ).toBeTruthy();
    expect(
      screen.getByText('TOTAL CARGOS BANCARIOS Y FISCALES DEL MES'),
    ).toBeTruthy();
    expect(screen.getByText('-19.200,00 Bs')).toBeTruthy();
    expect(screen.getByText('-19.650,00 Bs')).toBeTruthy();
    expect(screen.getByText('-21.892,63 Bs')).toBeTruthy();

    await user.click(screen.getByRole('button', { name: /Descargar Excel/i }));
    expect(onDownload).toHaveBeenCalledWith(BDV_SAMPLE_STATEMENT_604);
  });

  it('renders BDT (0175, 230 tx: 154 debits / 76 credits) inflow KPIs and 11-row breakdown', () => {
    render(<MonthlySummaryCard statement={BDT_SAMPLE_STATEMENT_230} />);

    expect(screen.getByText(/0175 · Banco Digital de los Trabajadores/)).toBeInTheDocument();
    const accountChip = screen.getByText(/0175-\*\*\*\*-\*\*-\*\*\*\*\*4041/);
    expect(accountChip).toBeInTheDocument();
    expect(accountChip).toHaveClass('tabular-nums');
    expect(screen.getByText('230')).toBeTruthy();
    expect(screen.getByText('154 debitos / 76 creditos')).toBeTruthy();
    expect(screen.getByText('+318.450,00 Bs')).toBeTruthy();
    expect(screen.getByText('-8.900,00 Bs')).toBeTruthy();
    expect(screen.getByText('-9.220,00 Bs')).toBeTruthy();
    expect(screen.getByText('-10.092,80 Bs')).toBeTruthy();

    const rows = document.querySelectorAll('tr[data-excel-row]');
    expect(rows).toHaveLength(11);
  });
});

describe('PdfDropzone', () => {
  it('omits manual bank selector, validates PDF selection, submits { file, periodLabel }, and displays detected SUDEBAN bank and account number', async () => {
    const user = userEvent.setup();
    const onProcess = vi.fn().mockResolvedValue(undefined);

    const { rerender } = render(<PdfDropzone onProcess={onProcess} />);

    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    expect(screen.getByText('Autodeteccion SUDEBAN de Banco y Cuenta')).toBeInTheDocument();

    const fileInput = screen.getByLabelText(/Seleccionar estado de cuenta PDF/i) as HTMLInputElement;

    const badFile = new File(['hello'], 'notas.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [badFile] } });
    expect(screen.getByRole('alert').textContent).toMatch(/PDF/i);

    const validPdf = new File(['%PDF-1.4'], 'bdt_octubre.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(fileInput, { target: { files: [validPdf] } });

    const periodInput = screen.getByLabelText(/Periodo del Estado de Cuenta/i);
    await user.clear(periodInput);
    await user.type(periodInput, 'NOVIEMBRE 2026');

    await user.click(screen.getByRole('button', { name: /Procesar PDF/i }));
    expect(onProcess).toHaveBeenCalledWith({
      file: validPdf,
      periodLabel: 'NOVIEMBRE 2026',
    });

    rerender(
      <PdfDropzone
        onProcess={onProcess}
        lastProcessedStatement={BDT_SAMPLE_STATEMENT_230}
      />,
    );

    const badge = screen.getByTestId('sudeban-detection-badge');
    expect(within(badge).getByText(/SUDEBAN 0175/i)).toBeTruthy();
    expect(within(badge).getByText(/Banco Digital de los Trabajadores/i)).toBeTruthy();
    const detectedAccount = within(badge).getByText(/0175-\*\*\*\*-\*\*-\*\*\*\*\*4041/);
    expect(detectedAccount).toBeInTheDocument();
    expect(detectedAccount).toHaveClass('tabular-nums');
    expect(within(badge).getByText(/230 movimientos/i)).toBeTruthy();
    expect(within(badge).getByText(/154 debitos/i)).toBeTruthy();
    expect(within(badge).getByText(/76 creditos/i)).toBeTruthy();
  });

  it('displays inline RAM processing indicator when isProcessing is true', () => {
    render(<PdfDropzone onProcess={vi.fn()} isProcessing />);
    expect(screen.getByText(/Procesando estado de cuenta en memoria RAM/i)).toBeTruthy();
  });
});
