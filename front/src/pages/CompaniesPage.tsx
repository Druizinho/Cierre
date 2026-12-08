import { useCallback, useEffect, useId, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  FileSpreadsheet,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  XCircle,
} from 'lucide-react';
import { companiesApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { CompanyResponse } from '../types/domain';
import { CompanyFormModal, extractApiErrorMessage } from '../components/CompanyFormModal';

function CompaniesSkeletonGrid() {
  return (
    <div
      role="status"
      aria-label="Cargando empresas cliente"
      aria-busy="true"
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 300px), 1fr))',
        gap: 'var(--space-4)',
      }}
    >
      {[0, 1, 2].map((index) => (
        <div key={index} className="card" aria-hidden="true">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'flex-start',
              gap: 'var(--space-3)',
              marginBottom: 'var(--space-4)',
            }}
          >
            <div className="skeleton" style={{ height: '22px', width: '70%' }} />
            <div className="skeleton" style={{ height: '22px', width: '64px' }} />
          </div>
          <div className="skeleton" style={{ height: '16px', width: '42%', marginBottom: 'var(--space-3)' }} />
          <div className="skeleton" style={{ height: '28px', width: '85%', marginBottom: 'var(--space-5)' }} />
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              paddingTop: 'var(--space-3)',
              borderTop: '1px solid var(--border-subtle)',
            }}
          >
            <div className="skeleton" style={{ height: '32px', width: '72px' }} />
            <div className="skeleton" style={{ height: '32px', width: '165px' }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export function CompaniesPage() {
  const { user, isOnline } = useAuth();
  const [searchParams] = useSearchParams();
  const searchInputId = useId();
  const deleteTitleId = useId();
  const deleteDescId = useId();

  const requestedFirmId = searchParams.get('firm_id');
  const effectiveFirmId = requestedFirmId || user?.firm_id || undefined;

  const [companies, setCompanies] = useState<CompanyResponse[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>('');

  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [editingCompany, setEditingCompany] = useState<CompanyResponse | null>(null);

  const [deletingCompany, setDeletingCompany] = useState<CompanyResponse | null>(null);
  const [isDeletingCompany, setIsDeletingCompany] = useState<boolean>(false);
  const [deleteCompanyError, setDeleteCompanyError] = useState<string | null>(null);

  const loadCompanies = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await companiesApi.listCompanies(effectiveFirmId);
      setCompanies(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(
        extractApiErrorMessage(
          err,
          'No se pudo cargar el listado de empresas cliente. Verifica tu conexion.',
        ),
      );
    } finally {
      setLoading(false);
    }
  }, [effectiveFirmId]);

  useEffect(() => {
    void loadCompanies();
  }, [loadCompanies]);

  useEffect(() => {
    if (!deletingCompany) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isDeletingCompany) {
        event.preventDefault();
        setDeletingCompany(null);
        setDeleteCompanyError(null);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [deletingCompany, isDeletingCompany]);

  const filteredCompanies = useMemo(() => {
    const cleanQuery = searchQuery.trim().toLowerCase();
    if (!cleanQuery) {
      return companies;
    }
    const compactQuery = cleanQuery.replace(/-/g, '');
    return companies.filter((company) => {
      const matchesName = company.business_name.toLowerCase().includes(cleanQuery);
      const rifLower = company.rif.toLowerCase();
      const matchesRif =
        rifLower.includes(cleanQuery) ||
        rifLower.replace(/-/g, '').includes(compactQuery);
      return matchesName || matchesRif;
    });
  }, [companies, searchQuery]);

  const openCreateModal = () => {
    setEditingCompany(null);
    setIsModalOpen(true);
  };

  const openEditModal = (company: CompanyResponse) => {
    setEditingCompany(company);
    setIsModalOpen(true);
  };

  const closeModal = () => {
    setIsModalOpen(false);
    setEditingCompany(null);
  };

  const handleModalSuccess = (saved: CompanyResponse) => {
    setCompanies((prev) => {
      const exists = prev.some((item) => item.id === saved.id);
      if (exists) {
        return prev.map((item) => (item.id === saved.id ? saved : item));
      }
      return [saved, ...prev];
    });
    closeModal();
  };

  const openDeleteModal = (company: CompanyResponse) => {
    setDeleteCompanyError(null);
    setDeletingCompany(company);
  };

  const closeDeleteModal = () => {
    if (!isDeletingCompany) {
      setDeletingCompany(null);
      setDeleteCompanyError(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deletingCompany || isDeletingCompany) {
      return;
    }
    setDeleteCompanyError(null);
    setIsDeletingCompany(true);
    try {
      await companiesApi.deleteCompany(deletingCompany.id);
      setCompanies((prev) => prev.filter((item) => item.id !== deletingCompany.id));
      setStatusNotice(`Empresa ${deletingCompany.business_name} eliminada permanentemente.`);
      setDeletingCompany(null);
    } catch (err) {
      setDeleteCompanyError(
        extractApiErrorMessage(err, 'No se pudo eliminar la empresa cliente.'),
      );
    } finally {
      setIsDeletingCompany(false);
    }
  };

  return (
    <main className="app-container">
      <header
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'flex-end',
          justifyContent: 'space-between',
          gap: 'var(--space-4)',
          marginBottom: 'var(--space-6)',
        }}
      >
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
            <h1>Empresas Cliente</h1>
            <p
              style={{
                marginTop: 'var(--space-1)',
                fontSize: 'var(--text-sm)',
                color: 'var(--text-secondary)',
              }}
            >
              Directorio contable activo con acceso directo a documentos en BD y mesas de trabajo.
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
          <button
            type="button"
            className="btn btn-secondary"
            aria-label="Actualizar lista de empresas"
            onClick={() => void loadCompanies()}
            disabled={loading}
          >
            <RefreshCw size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>Actualizar</span>
          </button>
          <button type="button" className="btn btn-primary" onClick={openCreateModal}>
            <Plus size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>Nueva Empresa Cliente</span>
          </button>
        </div>
      </header>

      {!isOnline && (
        <div
          role="alert"
          className="alert-banner alert-error"
          style={{
            backgroundColor: 'var(--color-error-bg)',
            marginBottom: 'var(--space-4)',
          }}
        >
          <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
          <span>
            Sin conexion a internet. Las operaciones con el servidor requieren red activa.
          </span>
        </div>
      )}

      {statusNotice && (
        <div
          role="status"
          className="alert-banner"
          style={{
            backgroundColor: 'var(--color-success-bg)',
            borderColor: 'var(--color-success)',
            color: 'var(--color-success)',
            marginBottom: 'var(--space-4)',
          }}
        >
          <CheckCircle2 size={18} strokeWidth={1.75} aria-hidden="true" />
          <span>{statusNotice}</span>
        </div>
      )}

      <section
        aria-label="Busqueda de empresas"
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-3)',
          marginBottom: 'var(--space-5)',
        }}
      >
        <div style={{ position: 'relative', flex: '1 1 320px', maxWidth: '480px' }}>
          <label htmlFor={searchInputId} className="sr-only">
            Buscar empresa por Razon Social o RIF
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
            id={searchInputId}
            type="search"
            className="input"
            placeholder="Buscar por Razon Social o RIF..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            style={{
              paddingLeft: '38px',
              paddingRight: searchQuery ? '38px' : 'var(--space-3)',
            }}
          />
          {searchQuery && (
            <button
              type="button"
              className="btn-ghost"
              aria-label="Limpiar busqueda"
              onClick={() => setSearchQuery('')}
              style={{
                position: 'absolute',
                right: '6px',
                top: '50%',
                transform: 'translateY(-50%)',
                border: 'none',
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

        {!loading && !error && companies.length > 0 && (
          <p
            className="tabular-nums"
            style={{
              fontSize: 'var(--text-sm)',
              color: 'var(--text-secondary)',
            }}
          >
            {filteredCompanies.length === companies.length
              ? `${companies.length} ${companies.length === 1 ? 'empresa registrada' : 'empresas registradas'}`
              : `${filteredCompanies.length} de ${companies.length} empresas`}
          </p>
        )}
      </section>

      {error && (
        <div
          role="alert"
          className="alert-banner alert-error"
          style={{
            backgroundColor: 'var(--color-error-bg)',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            marginBottom: 'var(--space-5)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
            <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void loadCompanies()}
          >
            <RefreshCw size={14} strokeWidth={1.75} aria-hidden="true" />
            <span>Reintentar</span>
          </button>
        </div>
      )}

      {loading && <CompaniesSkeletonGrid />}

      {!loading && !error && companies.length === 0 && (
        <section
          className="card"
          style={{
            borderRadius: 'var(--radius-xl)',
            padding: 'var(--space-8) var(--space-6)',
            textAlign: 'center',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 'var(--space-3)',
          }}
        >
          <div
            style={{
              width: '52px',
              height: '52px',
              borderRadius: 'var(--radius-lg)',
              backgroundColor: 'var(--bg-subtle)',
              border: '1px solid var(--border-default)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--text-secondary)',
            }}
          >
            <Building2 size={26} strokeWidth={1.75} aria-hidden="true" />
          </div>
          <h2 className="card-title">Aun no hay empresas cliente registradas</h2>
          <p
            style={{
              maxWidth: '460px',
              fontSize: 'var(--text-sm)',
              color: 'var(--text-secondary)',
            }}
          >
            Registra la primera empresa cliente de la firma para procesar extractos bancarios
            PDF y generar el Cuadro de Conciliacion Fiscal mensual.
          </p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={openCreateModal}
            style={{ marginTop: 'var(--space-2)' }}
          >
            <Plus size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>Nueva Empresa Cliente</span>
          </button>
        </section>
      )}

      {!loading && !error && companies.length > 0 && filteredCompanies.length === 0 && (
        <section
          className="card"
          style={{
            borderRadius: 'var(--radius-xl)',
            padding: 'var(--space-8) var(--space-6)',
            textAlign: 'center',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 'var(--space-3)',
          }}
        >
          <div
            style={{
              width: '48px',
              height: '48px',
              borderRadius: 'var(--radius-lg)',
              backgroundColor: 'var(--bg-subtle)',
              border: '1px solid var(--border-default)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--text-secondary)',
            }}
          >
            <Search size={22} strokeWidth={1.75} aria-hidden="true" />
          </div>
          <h2 className="card-title">Sin coincidencias para "{searchQuery.trim()}"</h2>
          <p
            style={{
              maxWidth: '440px',
              fontSize: 'var(--text-sm)',
              color: 'var(--text-secondary)',
            }}
          >
            No encontramos empresas con esa Razon Social o numero de RIF. Limpia el filtro
            para ver todas las empresas registradas.
          </p>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setSearchQuery('')}
          >
            Limpiar filtro
          </button>
        </section>
      )}

      {!loading && !error && filteredCompanies.length > 0 && (
        <section
          aria-label="Listado de empresas cliente"
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(min(100%, 320px), 1fr))',
            gap: 'var(--space-4)',
          }}
        >
          {filteredCompanies.map((company) => (
              <article
                key={company.id}
                className="card"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: 'var(--space-4)',
                }}
              >
                <div>
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'flex-start',
                      justifyContent: 'space-between',
                      gap: 'var(--space-2)',
                      marginBottom: 'var(--space-2)',
                    }}
                  >
                    <h2
                      style={{
                        fontSize: 'var(--text-base)',
                        fontWeight: 600,
                        color: 'var(--text-primary)',
                        lineHeight: 1.35,
                      }}
                    >
                      {company.business_name}
                    </h2>
                    <span
                      className={`badge ${company.is_active ? 'badge-success' : 'badge-error'}`}
                    >
                      {company.is_active ? (
                        <>
                          <CheckCircle2 size={12} strokeWidth={1.75} aria-hidden="true" />
                          <span>Activa</span>
                        </>
                      ) : (
                        <>
                          <XCircle size={12} strokeWidth={1.75} aria-hidden="true" />
                          <span>Inactiva</span>
                        </>
                      )}
                    </span>
                  </div>

                  <p
                    style={{
                      fontSize: 'var(--text-sm)',
                      color: 'var(--text-secondary)',
                      marginBottom: 'var(--space-3)',
                    }}
                  >
                    <span>RIF </span>
                    <span
                      className="tabular-nums"
                      style={{ fontWeight: 500, color: 'var(--text-primary)' }}
                    >
                      {company.rif}
                    </span>
                  </p>

                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      gap: 'var(--space-2)',
                    }}
                  >
                    <span className="badge badge-info">Multibanco · Autodeteccion por PDF</span>
                  </div>
                </div>

                <div
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 'var(--space-2)',
                    paddingTop: 'var(--space-3)',
                    borderTop: '1px solid var(--border-subtle)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 'var(--space-2)',
                    }}
                  >
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      aria-label={`Editar ${company.business_name}`}
                      onClick={() => openEditModal(company)}
                    >
                      <Pencil size={14} strokeWidth={1.75} aria-hidden="true" />
                      <span>Editar</span>
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      aria-label={`Eliminar ${company.business_name}`}
                      onClick={() => openDeleteModal(company)}
                      style={{ color: 'var(--color-error)' }}
                    >
                      <Trash2 size={14} strokeWidth={1.75} aria-hidden="true" />
                      <span>Eliminar</span>
                    </button>
                  </div>

                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      gap: 'var(--space-2)',
                    }}
                  >
                    <Link
                      to={`/companies/${company.id}?tab=documents`}
                      className="btn btn-secondary btn-sm"
                      style={{ flex: '1 1 auto' }}
                    >
                      <FileSpreadsheet size={15} strokeWidth={1.75} aria-hidden="true" />
                      <span>Ver Documentos en BD</span>
                    </Link>
                    <Link
                      to={`/companies/${company.id}?tab=workspace`}
                      className="btn btn-primary btn-sm"
                      style={{ flex: '1 1 auto' }}
                    >
                      <span>Abrir Mesa de Trabajo</span>
                      <ArrowRight size={15} strokeWidth={1.75} aria-hidden="true" />
                    </Link>
                  </div>
                </div>
              </article>
          ))}
        </section>
      )}

      <CompanyFormModal
        isOpen={isModalOpen}
        onClose={closeModal}
        onSuccess={handleModalSuccess}
        company={editingCompany}
        firmId={user?.role === 'superadmin' ? (effectiveFirmId ?? null) : null}
      />

      {deletingCompany && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeDeleteModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby={deleteTitleId}
            aria-describedby={deleteDescId}
          >
            <div className="card-header">
              <h2 id={deleteTitleId} className="card-title">
                Confirmar Eliminacion de Empresa
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeDeleteModal}
                aria-label="Cerrar modal de eliminacion"
                disabled={isDeletingCompany}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {deleteCompanyError && (
              <div
                role="alert"
                className="alert-banner alert-error"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
                <span>{deleteCompanyError}</span>
              </div>
            )}

            <div
              id={deleteDescId}
              className="alert-banner alert-warning"
              style={{ marginBottom: 'var(--space-4)' }}
            >
              <AlertTriangle size={18} strokeWidth={1.75} aria-hidden="true" />
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' }}>
                <strong>
                  {deletingCompany.business_name} ({deletingCompany.rif})
                </strong>
                <span>
                  Esta accion eliminara de forma permanente la empresa, todos los documentos
                  generados en base de datos y sus archivos .pdf/.xlsx almacenados en Supabase
                  Storage.
                </span>
              </div>
            </div>

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'flex-end',
                gap: 'var(--space-2)',
              }}
            >
              <button
                type="button"
                className="btn btn-secondary"
                onClick={closeDeleteModal}
                disabled={isDeletingCompany}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleConfirmDelete()}
                disabled={isDeletingCompany}
                style={{
                  backgroundColor: 'var(--color-error)',
                  borderColor: 'var(--color-error)',
                }}
              >
                {isDeletingCompany ? (
                  <>
                    <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminando...</span>
                  </>
                ) : (
                  <>
                    <Trash2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminar Empresa</span>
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

export default CompaniesPage;
