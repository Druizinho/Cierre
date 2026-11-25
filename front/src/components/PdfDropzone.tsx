import { useRef, useState, type ChangeEvent, type DragEvent, type FormEvent } from 'react';
import {
  CheckCircle2,
  FileSpreadsheet,
  Loader2,
  Upload,
} from 'lucide-react';
import type { GeneratedStatementResponse } from '../types/domain';
import { formatIntegerVE } from '../utils/formatters';

export interface PdfDropzoneProps {
  isProcessing?: boolean;
  error?: string | null;
  lastProcessedStatement?: GeneratedStatementResponse | null;
  onProcess: (params: {
    file: File;
    periodLabel: string;
  }) => Promise<void> | void;
}

function isPdfFile(file: File): boolean {
  return (
    file.name.toLowerCase().endsWith('.pdf') ||
    file.type.toLowerCase() === 'application/pdf'
  );
}

function formatFileSizeKb(bytes: number): string {
  const kb = Math.max(1, Math.round(bytes / 1024));
  return `${formatIntegerVE(kb)} KB`;
}

export function PdfDropzone({
  isProcessing = false,
  error = null,
  lastProcessedStatement = null,
  onProcess,
}: PdfDropzoneProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [periodLabel, setPeriodLabel] = useState<string>('OCTUBRE 2026');
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const activeError = localError || error;

  function acceptFile(candidate: File | null | undefined) {
    if (!candidate) {
      return;
    }
    if (!isPdfFile(candidate)) {
      setSelectedFile(null);
      setLocalError('Solo se permiten archivos en formato PDF (.pdf).');
      return;
    }
    setLocalError(null);
    setSelectedFile(candidate);
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    acceptFile(file);
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!isProcessing) {
      setIsDragging(true);
    }
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
    if (isProcessing) {
      return;
    }
    const file = event.dataTransfer.files?.[0];
    acceptFile(file);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLocalError(null);

    if (!selectedFile) {
      setLocalError('Seleccione un archivo PDF de estado de cuenta antes de procesar.');
      return;
    }
    const cleanPeriod = periodLabel.trim();
    if (!cleanPeriod) {
      setLocalError('Ingrese una etiqueta de periodo contable (ej. OCTUBRE 2026).');
      return;
    }

    await onProcess({
      file: selectedFile,
      periodLabel: cleanPeriod,
    });
  }

  return (
    <section className="card" aria-label="Carga y procesamiento de estado de cuenta PDF">
      <div className="card-header" style={{ flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
          <FileSpreadsheet size={20} strokeWidth={1.75} aria-hidden="true" />
          <h2 className="card-title">Procesar Estado de Cuenta PDF</h2>
        </div>
        <span className="badge badge-info">
          Autodeteccion SUDEBAN de Banco y Cuenta
        </span>
      </div>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        noValidate
        style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
      >
        <div>
          <label htmlFor="period-label-input" className="label">
            Periodo del Estado de Cuenta
          </label>
          <input
            id="period-label-input"
            name="period_label"
            type="text"
            className="input"
            value={periodLabel}
            onChange={(e) => setPeriodLabel(e.target.value)}
            placeholder="Ej. OCTUBRE 2026"
            disabled={isProcessing}
            required
          />
        </div>

        <div
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          style={{
            border: `1.5px dashed ${
              isDragging ? 'var(--border-focus)' : 'var(--border-strong)'
            }`,
            borderRadius: 'var(--radius-md)',
            backgroundColor: isDragging ? 'var(--bg-hover)' : 'var(--bg-subtle)',
            padding: 'var(--space-5)',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 'var(--space-2)',
            textAlign: 'center',
            transition: 'border-color var(--duration-fast) var(--ease-out), background-color var(--duration-fast) var(--ease-out)',
          }}
        >
          <Upload
            size={24}
            strokeWidth={1.75}
            aria-hidden="true"
            style={{ color: 'var(--text-secondary)' }}
          />
          <p style={{ fontWeight: 500, color: 'var(--text-primary)' }}>
            Arrastre el estado de cuenta PDF aqui o seleccione un archivo
          </p>
          <p style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
            Clasificacion determinista multi-banco (BDV 0102, BDT 0175 y banca venezolana)
          </p>

          <input
            ref={fileInputRef}
            id="pdf-file-input"
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleFileChange}
            disabled={isProcessing}
            className="sr-only"
          />

          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'center',
              gap: 'var(--space-3)',
              marginTop: 'var(--space-2)',
            }}
          >
            <label
              htmlFor="pdf-file-input"
              className="btn btn-secondary btn-sm"
              style={{ cursor: isProcessing ? 'not-allowed' : 'pointer' }}
            >
              Seleccionar estado de cuenta PDF
            </label>

            {selectedFile && (
              <span
                className="badge badge-info tabular-nums"
                data-testid="selected-pdf-name"
              >
                {selectedFile.name} ({formatFileSizeKb(selectedFile.size)})
              </span>
            )}
          </div>
        </div>

        {activeError && (
          <div className="alert-banner alert-error" role="alert">
            <span>{activeError}</span>
          </div>
        )}

        {isProcessing && (
          <div
            className="alert-banner"
            role="status"
            aria-live="polite"
            style={{ alignItems: 'center' }}
          >
            <Loader2 size={18} strokeWidth={1.75} aria-hidden="true" />
            <span>Procesando estado de cuenta en memoria RAM...</span>
          </div>
        )}

        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 'var(--space-3)',
          }}
        >
          <button
            type="submit"
            className="btn btn-primary"
            disabled={isProcessing || !selectedFile}
          >
            {isProcessing ? (
              <>
                <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                Procesando...
              </>
            ) : (
              <>
                <Upload size={16} strokeWidth={1.75} aria-hidden="true" />
                Procesar PDF y Generar Excel
              </>
            )}
          </button>

          {lastProcessedStatement && !isProcessing && (
            <div
              data-testid="sudeban-detection-badge"
              style={{
                display: 'inline-flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                gap: 'var(--space-2)',
                padding: 'var(--space-2) var(--space-3)',
                borderRadius: 'var(--radius-md)',
                backgroundColor: 'var(--color-success-bg)',
                color: 'var(--color-success)',
                fontSize: 'var(--text-xs)',
                fontWeight: 600,
              }}
            >
              <CheckCircle2 size={15} strokeWidth={1.75} aria-hidden="true" />
              <span className="tabular-nums">
                SUDEBAN {lastProcessedStatement.sudeban_code || 'N/D'}
              </span>
              <span>
                {lastProcessedStatement.bank_name || lastProcessedStatement.bank_code}
              </span>
              {lastProcessedStatement.account_number && (
                <>
                  <span aria-hidden="true">|</span>
                  <span className="tabular-nums">
                    Cuenta: {lastProcessedStatement.account_number}
                  </span>
                </>
              )}
              <span aria-hidden="true">|</span>
              <span className="tabular-nums">
                {formatIntegerVE(lastProcessedStatement.transactions_count)} movimientos
              </span>
              <span className="tabular-nums">
                ({formatIntegerVE(lastProcessedStatement.totals_summary.debits_count)} debitos /{' '}
                {formatIntegerVE(lastProcessedStatement.totals_summary.credits_count)} creditos)
              </span>
            </div>
          )}
        </div>
      </form>
    </section>
  );
}
