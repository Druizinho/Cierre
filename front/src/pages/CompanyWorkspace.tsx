import { useCallback, useEffect, useMemo, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Building2,
  CheckCircle2,
  Database,
  Download,
  FileSpreadsheet,
  Loader2,
  Plus,
  RefreshCw,
  Trash2,
  XCircle,
} from 'lucide-react';
import { companiesApi, statementsApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { PdfDropzone } from '../components/PdfDropzone';
import { UnclassifiedRowsBanner } from '../components/UnclassifiedRowsBanner';
import { MonthlySummaryCard } from '../components/MonthlySummaryCard';
import type { CompanyResponse, GeneratedStatementResponse } from '../types/domain';
import {
  formatDateVE,
  formatIntegerVE,
  formatSignedBs,
} from '../utils/formatters';

type CompanyTab = 'documents' | 'workspace';

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err && typeof err === 'object') {
    const axiosLike = err as {
      response?: { data?: { detail?: unknown; message?: unknown } };
      message?: unknown;
    };
    const detail = axiosLike.response?.data?.detail;
    if (typeof detail === 'string' && detail.trim()) {
      return detail.trim();
    }
    const respMsg = axiosLike.response?.data?.message;
    if (typeof respMsg === 'string' && respMsg.trim()) {
      return respMsg.trim();
    }
    if (typeof axiosLike.message === 'string' && axiosLike.message.trim()) {
      return axiosLike.message.trim();
    }
  }
  return fallback;
}

function triggerFileDownload(url: string, filename: string): void {
  if (typeof document === 'undefined') {
    return;
  }
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = 'noopener noreferrer';
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
}

export function CompanyWorkspace() {
  const { id: companyId } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const { user } = useAuth();

  const [activeTab, setActiveTab] = useState<CompanyTab>(() =>
    searchParams.get('tab') === 'workspace' ? 'workspace' : 'documents',
  );

  const [company, setCompany] = useState<CompanyResponse | null>(null);
  const [statements, setStatements] = useState<GeneratedStatementResponse[]>([]);
  const [activeStatement, setActiveStatement] =
    useState<GeneratedStatementResponse | null>(null);
  const [lastProcessed, setLastProcessed] =
    useState<GeneratedStatementResponse | null>(null);

  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [processError, setProcessError] = useState<string | null>(null);
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [downloadNotice, setDownloadNotice] = useState<string | null>(null);

  const [deletingStatement, setDeletingStatement] =
    useState<GeneratedStatementResponse | null>(null);
  const [isDeletingStatement, setIsDeletingStatement] = useState<boolean>(false);
  const [deleteStatementError, setDeleteStatementError] = useState<string | null>(null);

  useEffect(() => {
    const tabParam = searchParams.get('tab');
    if (tabParam === 'workspace') {
      setActiveTab('workspace');
    } else if (tabParam === 'documents') {
      setActiveTab('documents');
    }
  }, [searchParams]);

  const switchTab = useCallback(
    (nextTab: CompanyTab) => {
      setActiveTab(nextTab);
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.set('tab', nextTab);
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const loadWorkspaceData = useCallback(async () => {
    if (!companyId) {
      setLoadError('Identificador de empresa invalido.');
      setLoading(false);
      return;
    }

    setLoading(true);
    setLoadError(null);
    try {
      const firmScope =
        user?.role === 'accounting_firm' ? (user.firm_id ?? undefined) : undefined;
      const [companiesList, historyList] = await Promise.all([
        companiesApi.listCompanies(firmScope),
        statementsApi.listStatements(companyId),
      ]);

      const foundCompany = companiesList.find((c) => c.id === companyId) ?? null;
      setCompany(foundCompany);

      const safeHistory = Array.isArray(historyList) ? historyList : [];
      setStatements(safeHistory);
      setActiveStatement((prev) => {
        if (prev && safeHistory.some((item) => item.id === prev.id)) {
          return prev;
        }
        return safeHistory[0] ?? null;
      });
    } catch (err) {
      setLoadError(
        extractErrorMessage(
          err,
          'No se pudo cargar la informacion de la empresa ni su historial de estados de cuenta.',
        ),
      );
    } finally {
      setLoading(false);
    }
  }, [companyId, user?.role, user?.firm_id]);

  useEffect(() => {
    void loadWorkspaceData();
  }, [loadWorkspaceData]);

  useEffect(() => {
    if (!deletingStatement) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isDeletingStatement) {
        event.preventDefault();
        setDeletingStatement(null);
        setDeleteStatementError(null);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [deletingStatement, isDeletingStatement]);

  async function handleProcessPdf(params: {
    file: File;
    periodLabel: string;
  }) {
    if (!companyId) {
      return;
    }
    setProcessError(null);
    setDownloadError(null);
    setDownloadNotice(null);
    setIsProcessing(true);

    try {
      const processed = await statementsApi.processStatement({
        companyId,
        periodLabel: params.periodLabel,
        file: params.file,
      });

      setLastProcessed(processed);
      setActiveStatement(processed);
      setStatements((prev) => {
        const withoutDup = prev.filter((item) => item.id !== processed.id);
        return [processed, ...withoutDup];
      });

      void statementsApi
        .listStatements(companyId)
        .then((refreshed) => {
          if (Array.isArray(refreshed) && refreshed.length > 0) {
            setStatements(refreshed);
          }
        })
        .catch(() => {
          // Keep optimistic statement returned by processStatement if background sync fails.
        });
    } catch (err) {
      setProcessError(
        extractErrorMessage(
          err,
          'Error al procesar el estado de cuenta PDF. Verifique el archivo e intente nuevamente.',
        ),
      );
    } finally {
      setIsProcessing(false);
    }
  }

  async function handleDownloadFile(
    statement: GeneratedStatementResponse,
    fileType: 'xlsx' | 'pdf',
  ) {
    const key = `${statement.id}:${fileType}`;
    setDownloadingKey(key);
    setDownloadError(null);
    setDownloadNotice(null);

    try {
      if (fileType === 'xlsx' && statement.excel_download_url) {
        const fallbackName =
          statement.excel_storage_path.split('/').pop() ||
          `ESTADO_DE_CUENTA_${statement.bank_code}_${statement.period_label}.xlsx`;
        triggerFileDownload(statement.excel_download_url, fallbackName);
        setDownloadNotice(`Descarga iniciada: ${fallbackName}`);
        return;
      }

      if (fileType === 'pdf' && statement.pdf_download_url) {
        const fallbackPdf = statement.original_pdf_filename || 'original.pdf';
        triggerFileDownload(statement.pdf_download_url, fallbackPdf);
        setDownloadNotice(`Descarga iniciada: ${fallbackPdf}`);
        return;
      }

      const downloadInfo = await statementsApi.getDownloadUrl(statement.id, fileType);
      triggerFileDownload(downloadInfo.signed_url, downloadInfo.filename);
      setDownloadNotice(`Descarga iniciada: ${downloadInfo.filename}`);
    } catch (err) {
      setDownloadError(
        extractErrorMessage(
          err,
          `No se pudo obtener el enlace de descarga (${fileType.toUpperCase()}).`,
        ),
      );
    } finally {
      setDownloadingKey(null);
    }
  }

  function openDeleteStatementModal(stmt: GeneratedStatementResponse) {
    setDeleteStatementError(null);
    setDeletingStatement(stmt);
  }

  function closeDeleteStatementModal() {
    if (!isDeletingStatement) {
      setDeletingStatement(null);
      setDeleteStatementError(null);
    }
  }

  async function handleConfirmDeleteStatement() {
    if (!deletingStatement || isDeletingStatement) {
      return;
    }
    setDeleteStatementError(null);
    setIsDeletingStatement(true);
    try {
      await statementsApi.deleteStatement(deletingStatement.id);
      const remaining = statements.filter((item) => item.id !== deletingStatement.id);
      setStatements(remaining);
      if (activeStatement?.id === deletingStatement.id) {
        setActiveStatement(remaining[0] ?? null);
      }
      if (lastProcessed?.id === deletingStatement.id) {
        setLastProcessed(null);
      }
      setDownloadNotice(
        `Documento de ${deletingStatement.period_label} eliminado de la base de datos.`,
      );
      setDeletingStatement(null);
    } catch (err) {
      setDeleteStatementError(
        extractErrorMessage(err, 'No se pudo eliminar el documento de la base de datos.'),
      );
    } finally {
      setIsDeletingStatement(false);
    }
  }

  function handleTabKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>) {
    if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      event.preventDefault();
      switchTab(activeTab === 'documents' ? 'workspace' : 'documents');
    }
  }

  const totalTransactionsCount = useMemo(
    () => statements.reduce((sum, item) => sum + (item.transactions_count || 0), 0),
    [statements],
  );

  return (
    <main
      className="app-container"
      style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}
    >
      {/* Encabezado de Empresa Cliente */}
      <header
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 'var(--space-3)',
        }}
      >
        <div>
          <Link to="/companies" className="btn btn-ghost btn-sm">
            <ArrowLeft size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>Volver a Empresas</span>
          </Link>
        </div>

        <div
          className="card"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 'var(--space-4)',
          }}
        >
          {loading ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)', width: '100%' }}>
              <div className="skeleton" style={{ height: '28px', width: '48%' }} />
              <div className="skeleton" style={{ height: '20px', width: '32%' }} />
            </div>
          ) : (
            <>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
                <div
                  style={{
                    width: '44px',
                    height: '44px',
                    borderRadius: 'var(--radius-lg)',
                    backgroundColor: 'var(--bg-subtle)',
                    border: '1px solid var(--border-default)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'var(--text-primary)',
                    flexShrink: 0,
                  }}
                >
                  <Building2 size={22} strokeWidth={1.75} aria-hidden="true" />
                </div>
                <div>
                  <h1>{company?.business_name || 'Mesa de Trabajo Contable'}</h1>
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      gap: 'var(--space-2)',
                      marginTop: 'var(--space-1)',
                      fontSize: 'var(--text-sm)',
                      color: 'var(--text-secondary)',
                    }}
                  >
                    {company?.rif && (
                      <span>
                        RIF:{' '}
                        <strong className="tabular-nums" style={{ color: 'var(--text-primary)' }}>
                          {company.rif}
                        </strong>
                      </span>
                    )}
                    <span className="badge badge-info">Multibanco · Autodeteccion por PDF</span>
                  </div>
                </div>
              </div>

              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => void loadWorkspaceData()}
                disabled={loading}
              >
                <RefreshCw size={15} strokeWidth={1.75} aria-hidden="true" />
                <span>Actualizar</span>
              </button>
            </>
          )}
        </div>

        {/* Barra de Pestanas (2 Vistas de Empresa) */}
        <div
          role="tablist"
          aria-label="Vistas de la empresa"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            gap: 'var(--space-2)',
            padding: 'var(--space-2)',
            borderRadius: 'var(--radius-lg)',
            backgroundColor: 'var(--bg-surface)',
            border: '1px solid var(--border-default)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          <button
            id="tab-documents"
            type="button"
            role="tab"
            aria-selected={activeTab === 'documents'}
            aria-controls="panel-documents"
            className={activeTab === 'documents' ? 'btn btn-primary btn-sm' : 'btn btn-ghost btn-sm'}
            onClick={() => switchTab('documents')}
            onKeyDown={handleTabKeyDown}
          >
            <Database size={15} strokeWidth={1.75} aria-hidden="true" />
            <span>Documentos en Base de Datos</span>
            <span
              className="badge tabular-nums"
              style={{
                backgroundColor:
                  activeTab === 'documents' ? 'rgba(255, 255, 255, 0.16)' : 'var(--bg-subtle)',
                color: activeTab === 'documents' ? 'var(--text-on-accent)' : 'var(--text-secondary)',
              }}
            >
              {formatIntegerVE(statements.length)}
            </span>
          </button>
          <button
            id="tab-workspace"
            type="button"
            role="tab"
            aria-selected={activeTab === 'workspace'}
            aria-controls="panel-workspace"
            className={activeTab === 'workspace' ? 'btn btn-primary btn-sm' : 'btn btn-ghost btn-sm'}
            onClick={() => switchTab('workspace')}
            onKeyDown={handleTabKeyDown}
          >
            <FileSpreadsheet size={15} strokeWidth={1.75} aria-hidden="true" />
            <span>Mesa de Trabajo</span>
          </button>
        </div>
      </header>

      {loadError && (
        <div className="alert-banner alert-error" role="alert">
          <AlertTriangle size={18} strokeWidth={1.75} aria-hidden="true" />
          <span>{loadError}</span>
        </div>
      )}

      {downloadError && (
        <div className="alert-banner alert-error" role="alert">
          <AlertTriangle size={18} strokeWidth={1.75} aria-hidden="true" />
          <span>{downloadError}</span>
        </div>
      )}

      {downloadNotice && (
        <div
          className="alert-banner"
          role="status"
          style={{
            backgroundColor: 'var(--color-success-bg)',
            borderColor: 'var(--color-success)',
            color: 'var(--color-success)',
          }}
        >
          <CheckCircle2 size={18} strokeWidth={1.75} aria-hidden="true" />
          <span>{downloadNotice}</span>
        </div>
      )}

      {activeTab === 'documents' ? (
        <div
          id="panel-documents"
          role="tabpanel"
          aria-labelledby="tab-documents"
          style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-5)' }}
        >
          {/* Resumen de Repositorio en BD + CTA */}
          <section
            className="card"
            aria-label="Resumen de documentos en base de datos"
            style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
          >
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 'var(--space-3)',
              }}
            >
              <div>
                <h2 className="card-title">Repositorio de Documentos en Base de Datos</h2>
                <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-muted)', marginTop: 'var(--space-1)' }}>
                  Bitacora de estados de cuenta PDF y libros Excel (.xlsx) respaldados en Storage.
                </p>
              </div>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => switchTab('workspace')}
              >
                <Plus size={16} strokeWidth={1.75} aria-hidden="true" />
                <span>Procesar Estado de Cuenta (Mesa de Trabajo)</span>
              </button>
            </div>

            <div className="kpi-grid">
              <div className="kpi-card">
                <span className="kpi-label">Total Documentos en Base de Datos</span>
                <span className="kpi-value tabular-nums">
                  {formatIntegerVE(statements.length)}
                </span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Total Movimientos Registrados</span>
                <span className="kpi-value tabular-nums">
                  {formatIntegerVE(totalTransactionsCount)}
                </span>
              </div>
              <div className="kpi-card">
                <span className="kpi-label">Ultimo Periodo Procesado</span>
                <span className="kpi-value" style={{ fontSize: 'var(--text-lg)' }}>
                  {statements[0]?.period_label || 'Sin registros'}
                </span>
              </div>
            </div>
          </section>

          {/* Tabla Historica Detallada */}
          <section
            className="card"
            aria-label="Registro Historico de Documentos en Base de Datos"
          >
            <div className="card-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                <Database size={20} strokeWidth={1.75} aria-hidden="true" />
                <h2 className="card-title">
                  Registro Historico de Documentos en Base de Datos
                </h2>
              </div>
              <span
                className="tabular-nums"
                style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}
              >
                {formatIntegerVE(statements.length)}{' '}
                {statements.length === 1 ? 'registro guardado' : 'registros guardados'}
              </span>
            </div>

            {loading ? (
              <div
                aria-busy="true"
                aria-label="Cargando documentos en base de datos"
                style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}
              >
                <div className="skeleton" style={{ height: '38px', width: '100%' }} />
                <div className="skeleton" style={{ height: '38px', width: '100%' }} />
              </div>
            ) : statements.length === 0 ? (
              <div
                style={{
                  padding: 'var(--space-6)',
                  textAlign: 'center',
                  borderRadius: 'var(--radius-md)',
                  backgroundColor: 'var(--bg-subtle)',
                  color: 'var(--text-secondary)',
                  fontSize: 'var(--text-sm)',
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  gap: 'var(--space-3)',
                }}
              >
                <p>
                  Aun no existen estados de cuenta almacenados en base de datos para esta empresa.
                </p>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => switchTab('workspace')}
                >
                  <Plus size={15} strokeWidth={1.75} aria-hidden="true" />
                  <span>Ir a Mesa de Trabajo</span>
                </button>
              </div>
            ) : (
              <div className="table-scroll-container">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Periodo</th>
                      <th scope="col">Fecha de Creacion</th>
                      <th scope="col">Banco y Cuenta Detectada</th>
                      <th scope="col">Documentos en Base de Datos</th>
                      <th scope="col" className="num-col">
                        Movs
                      </th>
                      <th scope="col" className="num-col">
                        Entradas / Salidas (Bs)
                      </th>
                      <th scope="col" className="num-col">
                        Alertas
                      </th>
                      <th scope="col">Acciones</th>
                    </tr>
                  </thead>
                  <tbody>
                    {statements.map((stmt) => {
                      const isActive = activeStatement?.id === stmt.id;
                      const isDownloadingXlsx = downloadingKey === `${stmt.id}:xlsx`;
                      const isDownloadingPdf = downloadingKey === `${stmt.id}:pdf`;
                      const excelFilename =
                        stmt.excel_storage_path.split('/').pop() || 'Conciliacion.xlsx';

                      return (
                        <tr key={stmt.id}>
                          <td>
                            <div
                              style={{
                                display: 'flex',
                                alignItems: 'center',
                                gap: 'var(--space-2)',
                                fontWeight: 600,
                              }}
                            >
                              <span>{stmt.period_label}</span>
                              {isActive && <span className="badge badge-info">Activo</span>}
                            </div>
                          </td>
                          <td className="tabular-nums" style={{ whiteSpace: 'nowrap' }}>
                            {formatDateVE(stmt.created_at)}
                          </td>
                          <td className="tabular-nums">
                            <div
                              style={{
                                display: 'flex',
                                flexDirection: 'column',
                                gap: '2px',
                                minWidth: '180px',
                              }}
                            >
                              <span style={{ fontWeight: 500, color: 'var(--text-primary)' }}>
                                {stmt.sudeban_code
                                  ? `${stmt.sudeban_code} · ${stmt.bank_name || stmt.bank_code}`
                                  : stmt.bank_name || stmt.bank_code}
                              </span>
                              {stmt.account_number && (
                                <span
                                  className="tabular-nums"
                                  style={{
                                    fontSize: 'var(--text-xs)',
                                    color: 'var(--text-secondary)',
                                  }}
                                >
                                  Cuenta: {stmt.account_number}
                                </span>
                              )}
                            </div>
                          </td>
                          <td>
                            <div
                              style={{
                                display: 'flex',
                                flexDirection: 'column',
                                gap: 'var(--space-1)',
                                minWidth: '220px',
                              }}
                            >
                              <div style={{ fontSize: 'var(--text-xs)', fontWeight: 500 }}>
                                PDF: {stmt.original_pdf_filename}
                              </div>
                              <div
                                style={{
                                  fontSize: 'var(--text-xs)',
                                  color: 'var(--text-secondary)',
                                }}
                              >
                                Excel: {excelFilename}
                              </div>
                              <div>
                                <span className="badge badge-success">
                                  <CheckCircle2 size={11} strokeWidth={1.75} aria-hidden="true" />
                                  <span>Almacenado en BD</span>
                                </span>
                              </div>
                            </div>
                          </td>
                          <td className="num-col tabular-nums">
                            {formatIntegerVE(stmt.transactions_count)}
                          </td>
                          <td className="num-col tabular-nums">
                            <div
                              style={{
                                display: 'flex',
                                flexDirection: 'column',
                                alignItems: 'flex-end',
                                gap: '2px',
                              }}
                            >
                              <span className="amount-credit">
                                {formatSignedBs(stmt.totals_summary.total_credits, 'NC')}
                              </span>
                              <span className="amount-debit">
                                {formatSignedBs(stmt.totals_summary.total_debits, 'ND')}
                              </span>
                            </div>
                          </td>
                          <td className="num-col tabular-nums">
                            <span
                              className={`badge ${
                                stmt.unclassified_rows_count > 0
                                  ? 'badge-warning'
                                  : 'badge-success'
                              }`}
                            >
                              {stmt.unclassified_rows_count > 0
                                ? `${formatIntegerVE(stmt.unclassified_rows_count)} por revisar`
                                : '0'}
                            </span>
                          </td>
                          <td>
                            <div
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 'var(--space-2)',
                              }}
                            >
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => {
                                  setActiveStatement(stmt);
                                  switchTab('workspace');
                                }}
                              >
                                Ver Resultado
                              </button>
                              <button
                                type="button"
                                className="btn btn-primary btn-sm"
                                aria-label={`Descargar Excel ${stmt.period_label}`}
                                disabled={isDownloadingXlsx}
                                onClick={() => void handleDownloadFile(stmt, 'xlsx')}
                              >
                                {isDownloadingXlsx ? (
                                  <Loader2 size={14} strokeWidth={1.75} aria-hidden="true" />
                                ) : (
                                  <Download size={14} strokeWidth={1.75} aria-hidden="true" />
                                )}
                                <span>.xlsx</span>
                              </button>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                aria-label={`Descargar PDF ${stmt.period_label}`}
                                disabled={isDownloadingPdf}
                                onClick={() => void handleDownloadFile(stmt, 'pdf')}
                              >
                                {isDownloadingPdf ? (
                                  <Loader2 size={14} strokeWidth={1.75} aria-hidden="true" />
                                ) : (
                                  <Download size={14} strokeWidth={1.75} aria-hidden="true" />
                                )}
                                <span>.pdf</span>
                              </button>
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                aria-label={`Eliminar documento ${stmt.period_label}`}
                                onClick={() => openDeleteStatementModal(stmt)}
                                style={{ color: 'var(--color-error)' }}
                              >
                                <Trash2 size={14} strokeWidth={1.75} aria-hidden="true" />
                                <span>Eliminar</span>
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      ) : (
        <div
          id="panel-workspace"
          role="tabpanel"
          aria-labelledby="tab-workspace"
          style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}
        >
          {/* Seccion 1: Carga y Procesamiento PDF */}
          <PdfDropzone
            isProcessing={isProcessing}
            error={processError}
            lastProcessedStatement={lastProcessed}
            onProcess={handleProcessPdf}
          />

          {/* Seccion 2 (PRIMERO ANTES DE ALERTAS): Resultado Contable del Periodo (Cuadro de Conciliacion Fiscal) */}
          {activeStatement && (
            <MonthlySummaryCard
              statement={activeStatement}
              onDownloadExcel={(stmt) => void handleDownloadFile(stmt, 'xlsx')}
              isDownloading={downloadingKey === `${activeStatement.id}:xlsx`}
            />
          )}

          {/* Seccion 3 (DEBAJO DEL RESULTADO): Alertas Condicionales de Clasificacion Manual */}
          {activeStatement && (
            <UnclassifiedRowsBanner
              unclassifiedCount={activeStatement.unclassified_rows_count}
              items={activeStatement.unclassified_rows_detail}
            />
          )}

          {/* Seccion 4: Enlace rapido al Repositorio en Base de Datos */}
          <div
            className="card"
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-3)',
            }}
          >
            <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
              Consulta el historico completo de archivos PDF y Excel almacenados para esta empresa.
            </span>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => switchTab('documents')}
            >
              <Database size={16} strokeWidth={1.75} aria-hidden="true" />
              <span>
                Ver Todos los Documentos en Base de Datos ({formatIntegerVE(statements.length)})
              </span>
            </button>
          </div>
        </div>
      )}

      {deletingStatement && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeDeleteStatementModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-statement-modal-title"
          >
            <div className="card-header">
              <h2 id="delete-statement-modal-title" className="card-title">
                Confirmar Eliminacion de Documento
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeDeleteStatementModal}
                aria-label="Cerrar modal de eliminacion de documento"
                disabled={isDeletingStatement}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {deleteStatementError && (
              <div
                className="alert-banner alert-error"
                role="alert"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <span>{deleteStatementError}</span>
              </div>
            )}

            <div className="alert-banner alert-warning" style={{ marginBottom: 'var(--space-4)' }}>
              <AlertTriangle size={18} strokeWidth={1.75} aria-hidden="true" />
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' }}>
                <strong>
                  Periodo {deletingStatement.period_label} ({deletingStatement.original_pdf_filename})
                </strong>
                <span>
                  Esta accion eliminara de forma permanente el registro en base de datos y los
                  archivos .pdf y .xlsx asociados en Storage.
                </span>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 'var(--space-2)' }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={closeDeleteStatementModal}
                disabled={isDeletingStatement}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleConfirmDeleteStatement()}
                disabled={isDeletingStatement}
                style={{
                  backgroundColor: 'var(--color-error)',
                  borderColor: 'var(--color-error)',
                }}
              >
                {isDeletingStatement ? (
                  <>
                    <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminando...</span>
                  </>
                ) : (
                  <>
                    <Trash2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminar Documento</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

export default CompanyWorkspace;
