// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { PdfDropzone } from '../components/PdfDropzone';
import { UnclassifiedRowsBanner } from '../components/UnclassifiedRowsBanner';
import { MonthlySummaryCard } from '../components/MonthlySummaryCard';
import { BDV_SAMPLE_STATEMENT_604, BDT_SAMPLE_STATEMENT_230 } from '../api/client';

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
    expect(screen.getByText('118')).toBeTruthy();
    expect(screen.getByText('0120200010268')).toBeTruthy();
    expect(screen.getByText('08/10/2026')).toBeTruthy();
    expect(screen.getByText('-6.839,00 Bs')).toBeTruthy();
    expect(screen.getByText('402')).toBeTruthy();
    expect(screen.getByText('0004501928374')).toBeTruthy();
    expect(screen.getByText('21/10/2026')).toBeTruthy();
    expect(screen.getByText('-14.250,50 Bs')).toBeTruthy();
  });
});

describe('MonthlySummaryCard', () => {
  it('renders all 4 inflow KPIs and all 11 rows (41..52) of 2_Cuadro_Abuela for BDV (604 tx)', async () => {
    const user = userEvent.setup();
    const onDownload = vi.fn();

    render(
      <MonthlySummaryCard
        statement={BDV_SAMPLE_STATEMENT_604}
        onDownloadExcel={onDownload}
      />,
    );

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
