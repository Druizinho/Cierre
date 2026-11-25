import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { CheckCircle2, Info, Loader2, XCircle } from 'lucide-react';
import { companiesApi } from '../api/client';
import type {
  CompanyCreatePayload,
  CompanyResponse,
  CompanyUpdatePayload,
} from '../types/domain';

export interface CompanyFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: (company: CompanyResponse) => void;
  company?: CompanyResponse | null;
  firmId?: string | null;
}

export function extractApiErrorMessage(err: unknown, fallback: string): string {
  if (err && typeof err === 'object') {
    const maybeAxios = err as {
      response?: { data?: { detail?: unknown; message?: unknown } };
      message?: unknown;
    };
    const detail = maybeAxios.response?.data?.detail;
    if (typeof detail === 'string' && detail.trim()) {
      return detail.trim();
    }
    const apiMessage = maybeAxios.response?.data?.message;
    if (typeof apiMessage === 'string' && apiMessage.trim()) {
      return apiMessage.trim();
    }
    if (typeof maybeAxios.message === 'string' && maybeAxios.message.trim()) {
      return maybeAxios.message.trim();
    }
  }
  if (typeof err === 'string' && err.trim()) {
    return err.trim();
  }
  return fallback;
}

export function CompanyFormModal({
  isOpen,
  onClose,
  onSuccess,
  company = null,
  firmId = null,
}: CompanyFormModalProps) {
  const isEditMode = Boolean(company);
  const titleId = useId();
  const descriptionId = useId();
  const businessNameId = useId();
  const rifId = useId();
  const rifHintId = useId();
  const isActiveId = useId();

  const businessNameInputRef = useRef<HTMLInputElement | null>(null);

  const [businessName, setBusinessName] = useState('');
  const [rif, setRif] = useState('');
  const [isActive, setIsActive] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    if (company) {
      setBusinessName(company.business_name);
      setRif(company.rif.toUpperCase());
      setIsActive(company.is_active);
    } else {
      setBusinessName('');
      setRif('');
      setIsActive(true);
    }
    setError(null);
    setIsSubmitting(false);

    const frame = window.requestAnimationFrame(() => {
      businessNameInputRef.current?.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [isOpen, company]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isSubmitting) {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, isSubmitting, onClose]);

  if (!isOpen) {
    return null;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }

    const cleanName = businessName.trim();
    const cleanRif = rif.trim().toUpperCase();

    if (!cleanName) {
      setError('La Razon Social de la empresa es obligatoria.');
      return;
    }
    if (!cleanRif) {
      setError('El RIF de la empresa es obligatorio (ej. J-40123456-7).');
      return;
    }

    setError(null);
    setIsSubmitting(true);

    try {
      let saved: CompanyResponse;
      if (company) {
        const updatePayload: CompanyUpdatePayload = {
          business_name: cleanName,
          rif: cleanRif,
          is_active: isActive,
        };
        saved = await companiesApi.updateCompany(company.id, updatePayload);
      } else {
        const createPayload: CompanyCreatePayload = {
          business_name: cleanName,
          rif: cleanRif,
          ...(firmId ? { firm_id: firmId } : {}),
        };
        saved = await companiesApi.createCompany(createPayload);
      }
      onSuccess(saved);
    } catch (err) {
      setError(
        extractApiErrorMessage(
          err,
          isEditMode
            ? 'No se pudieron guardar los cambios de la empresa.'
            : 'No se pudo registrar la empresa cliente.',
        ),
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div
      className="modal-overlay"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isSubmitting) {
          onClose();
        }
      }}
    >
      <div
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'space-between',
            gap: 'var(--space-3)',
            marginBottom: 'var(--space-4)',
          }}
        >
          <div>
            <h2 id={titleId} className="card-title">
              {isEditMode ? 'Editar Empresa Cliente' : 'Nueva Empresa Cliente'}
            </h2>
            <p
              id={descriptionId}
              style={{
                marginTop: 'var(--space-1)',
                fontSize: 'var(--text-sm)',
                color: 'var(--text-secondary)',
              }}
            >
              {isEditMode
                ? 'Actualiza los datos fiscales y el estado de la empresa cliente.'
                : 'Registra una empresa cliente para procesar sus extractos bancarios mensuales.'}
            </p>
          </div>
          <button
            type="button"
            className="icon-btn"
            aria-label="Cerrar modal"
            disabled={isSubmitting}
            onClick={onClose}
          >
            <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="alert-banner alert-error"
            style={{
              backgroundColor: 'var(--color-error-bg)',
              marginBottom: 'var(--space-4)',
            }}
          >
            <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} noValidate>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
            <div>
              <label className="label" htmlFor={businessNameId}>
                Razon Social
              </label>
              <input
                ref={businessNameInputRef}
                id={businessNameId}
                name="business_name"
                type="text"
                className="input"
                required
                aria-required="true"
                aria-invalid={Boolean(error && !businessName.trim())}
                placeholder="Ej. COMERCIALIZADORA LOS ANDES, C.A."
                value={businessName}
                onChange={(e) => setBusinessName(e.target.value)}
                disabled={isSubmitting}
              />
            </div>

            <div>
              <label className="label" htmlFor={rifId}>
                RIF
              </label>
              <input
                id={rifId}
                name="rif"
                type="text"
                className="input tabular-nums"
                required
                aria-required="true"
                aria-describedby={rifHintId}
                aria-invalid={Boolean(error && !rif.trim())}
                placeholder="J-40123456-7"
                value={rif}
                onChange={(e) => setRif(e.target.value.toUpperCase())}
                disabled={isSubmitting}
              />
              <span
                id={rifHintId}
                style={{
                  display: 'block',
                  marginTop: 'var(--space-1)',
                  fontSize: 'var(--text-xs)',
                  color: 'var(--text-muted)',
                }}
              >
                Se normaliza automaticamente en mayusculas (formato J-40123456-7).
              </span>
            </div>

            <div
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: 'var(--space-2)',
                padding: 'var(--space-3)',
                borderRadius: 'var(--radius-md)',
                backgroundColor: 'var(--bg-subtle)',
                border: '1px solid var(--border-subtle)',
                fontSize: 'var(--text-xs)',
                color: 'var(--text-secondary)',
              }}
            >
              <Info
                size={16}
                strokeWidth={1.75}
                aria-hidden="true"
                style={{ marginTop: '1px', color: 'var(--color-info)' }}
              />
              <span>
                El banco SUDEBAN y el numero de cuenta se detectan automaticamente al subir cada PDF bancario.
              </span>
            </div>

            {isEditMode && (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: 'var(--space-3)',
                  borderRadius: 'var(--radius-md)',
                  backgroundColor: 'var(--bg-subtle)',
                  border: '1px solid var(--border-subtle)',
                }}
              >
                <label
                  htmlFor={isActiveId}
                  style={{
                    fontSize: 'var(--text-sm)',
                    fontWeight: 500,
                    color: 'var(--text-primary)',
                    cursor: 'pointer',
                  }}
                >
                  Empresa activa en cartera
                </label>
                <input
                  id={isActiveId}
                  name="is_active"
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                  disabled={isSubmitting}
                  style={{ width: '16px', height: '16px', cursor: 'pointer' }}
                />
              </div>
            )}

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'flex-end',
                gap: 'var(--space-3)',
                marginTop: 'var(--space-2)',
                paddingTop: 'var(--space-4)',
                borderTop: '1px solid var(--border-subtle)',
              }}
            >
              <button
                type="button"
                className="btn btn-secondary"
                onClick={onClose}
                disabled={isSubmitting}
              >
                Cancelar
              </button>
              <button type="submit" className="btn btn-primary" disabled={isSubmitting}>
                {isSubmitting ? (
                  <>
                    <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Guardando...</span>
                  </>
                ) : (
                  <>
                    <CheckCircle2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>{isEditMode ? 'Guardar Cambios' : 'Guardar Empresa'}</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

export default CompanyFormModal;
