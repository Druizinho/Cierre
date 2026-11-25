import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Eye,
  EyeOff,
  Loader2,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  UserPlus,
  Users,
  XCircle,
} from 'lucide-react';
import { firmsApi } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { formatIntegerVE } from '../utils/formatters';
import type {
  FirmResponse,
  UserProfileResponse,
  UserProfileUpdatePayload,
} from '../types/domain';

interface AssignedAdminInfo {
  adminFullName: string;
  adminEmail: string;
}

function extractApiError(err: unknown, fallback: string): string {
  if (err && typeof err === 'object') {
    const maybeAxios = err as {
      response?: { data?: { detail?: unknown; message?: unknown } };
      message?: unknown;
    };
    const detail = maybeAxios.response?.data?.detail;
    if (typeof detail === 'string' && detail.trim()) {
      return detail.trim();
    }
    const respMsg = maybeAxios.response?.data?.message;
    if (typeof respMsg === 'string' && respMsg.trim()) {
      return respMsg.trim();
    }
    if (err instanceof Error && err.message.trim()) {
      return err.message.trim();
    }
  }
  return fallback;
}

export function SuperAdminPage() {
  const { user } = useAuth();

  const [firms, setFirms] = useState<FirmResponse[]>([]);
  const [users, setUsers] = useState<UserProfileResponse[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [usersLoading, setUsersLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [statusNotice, setStatusNotice] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [togglingFirmId, setTogglingFirmId] = useState<string | null>(null);
  const [assignedAdmins, setAssignedAdmins] = useState<Record<string, AssignedAdminInfo>>({});

  // Create Firm + Initial Admin modal state
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [isCreating, setIsCreating] = useState<boolean>(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const [firmName, setFirmName] = useState<string>('');
  const [firmRif, setFirmRif] = useState<string>('');
  const [contactEmail, setContactEmail] = useState<string>('');
  const [adminFullName, setAdminFullName] = useState<string>('');
  const [adminEmail, setAdminEmail] = useState<string>('');
  const [adminPassword, setAdminPassword] = useState<string>('');
  const [showFirmAdminPassword, setShowFirmAdminPassword] = useState<boolean>(false);

  // Edit Firm modal state
  const [editingFirm, setEditingFirm] = useState<FirmResponse | null>(null);
  const [isUpdatingFirm, setIsUpdatingFirm] = useState<boolean>(false);
  const [editFirmError, setEditFirmError] = useState<string | null>(null);
  const [editFirmName, setEditFirmName] = useState<string>('');
  const [editFirmRif, setEditFirmRif] = useState<string>('');
  const [editFirmEmail, setEditFirmEmail] = useState<string>('');
  const [editFirmIsActive, setEditFirmIsActive] = useState<boolean>(true);

  // Delete Firm modal state
  const [deletingFirm, setDeletingFirm] = useState<FirmResponse | null>(null);
  const [isDeletingFirm, setIsDeletingFirm] = useState<boolean>(false);
  const [deleteFirmError, setDeleteFirmError] = useState<string | null>(null);

  // Create User Profile modal state
  const [isUserModalOpen, setIsUserModalOpen] = useState<boolean>(false);
  const [isCreatingUser, setIsCreatingUser] = useState<boolean>(false);
  const [userModalError, setUserModalError] = useState<string | null>(null);
  const [userRole, setUserRole] = useState<'superadmin' | 'accounting_firm'>('accounting_firm');
  const [userFirmId, setUserFirmId] = useState<string>('');
  const [userFullName, setUserFullName] = useState<string>('');
  const [userEmail, setUserEmail] = useState<string>('');
  const [userPassword, setUserPassword] = useState<string>('');
  const [showUserPassword, setShowUserPassword] = useState<boolean>(false);

  // Edit User Profile modal state
  const [editingUser, setEditingUser] = useState<UserProfileResponse | null>(null);
  const [isUpdatingUser, setIsUpdatingUser] = useState<boolean>(false);
  const [editUserError, setEditUserError] = useState<string | null>(null);
  const [editUserRole, setEditUserRole] = useState<'superadmin' | 'accounting_firm'>(
    'accounting_firm',
  );
  const [editUserFirmId, setEditUserFirmId] = useState<string>('');
  const [editUserFullName, setEditUserFullName] = useState<string>('');
  const [editUserEmail, setEditUserEmail] = useState<string>('');
  const [editUserPassword, setEditUserPassword] = useState<string>('');
  const [showEditUserPassword, setShowEditUserPassword] = useState<boolean>(false);

  // Delete User Profile modal state
  const [deletingUser, setDeletingUser] = useState<UserProfileResponse | null>(null);
  const [isDeletingUser, setIsDeletingUser] = useState<boolean>(false);
  const [deleteUserError, setDeleteUserError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setUsersLoading(true);
    setLoadError(null);
    setUsersError(null);

    const [firmsResult, usersResult] = await Promise.allSettled([
      firmsApi.listFirms(),
      firmsApi.listUsers(),
    ]);

    if (firmsResult.status === 'fulfilled') {
      setFirms(Array.isArray(firmsResult.value) ? firmsResult.value : []);
    } else {
      setLoadError(
        extractApiError(firmsResult.reason, 'No se pudieron cargar las firmas contables.'),
      );
    }

    if (usersResult.status === 'fulfilled') {
      setUsers(Array.isArray(usersResult.value) ? usersResult.value : []);
    } else {
      setUsers([]);
      setUsersError(
        extractApiError(usersResult.reason, 'No se pudieron cargar los perfiles de usuario.'),
      );
    }

    setLoading(false);
    setUsersLoading(false);
  }, []);

  const reloadUsersOnly = useCallback(async () => {
    setUsersLoading(true);
    setUsersError(null);
    try {
      const data = await firmsApi.listUsers();
      setUsers(Array.isArray(data) ? data : []);
    } catch (err) {
      setUsersError(extractApiError(err, 'No se pudieron cargar los perfiles de usuario.'));
    } finally {
      setUsersLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') {
        return;
      }
      if (isModalOpen && !isCreating) {
        setIsModalOpen(false);
      } else if (editingFirm && !isUpdatingFirm) {
        setEditingFirm(null);
      } else if (deletingFirm && !isDeletingFirm) {
        setDeletingFirm(null);
      } else if (isUserModalOpen && !isCreatingUser) {
        setIsUserModalOpen(false);
      } else if (editingUser && !isUpdatingUser) {
        setEditingUser(null);
      } else if (deletingUser && !isDeletingUser) {
        setDeletingUser(null);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [
    isModalOpen,
    isCreating,
    editingFirm,
    isUpdatingFirm,
    deletingFirm,
    isDeletingFirm,
    isUserModalOpen,
    isCreatingUser,
    editingUser,
    isUpdatingUser,
    deletingUser,
    isDeletingUser,
  ]);

  const activeCount = useMemo(() => firms.filter((firm) => firm.is_active).length, [firms]);
  const inactiveCount = firms.length - activeCount;

  const firmsById = useMemo(() => {
    const map = new Map<string, string>();
    for (const firm of firms) {
      map.set(firm.id, firm.name);
    }
    return map;
  }, [firms]);

  const filteredFirms = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) {
      return firms;
    }
    return firms.filter((firm) => {
      const nameMatch = firm.name.toLowerCase().includes(q);
      const rifMatch = (firm.rif ?? '').toLowerCase().includes(q);
      const emailMatch = (firm.contact_email ?? '').toLowerCase().includes(q);
      return nameMatch || rifMatch || emailMatch;
    });
  }, [firms, searchQuery]);

  function openCreateModal() {
    setModalError(null);
    setFirmName('');
    setFirmRif('');
    setContactEmail('');
    setAdminFullName('');
    setAdminEmail('');
    setAdminPassword('');
    setShowFirmAdminPassword(false);
    setIsModalOpen(true);
  }

  function closeCreateModal() {
    if (!isCreating) {
      setIsModalOpen(false);
    }
  }

  function openEditFirmModal(firm: FirmResponse) {
    setEditFirmError(null);
    setEditFirmName(firm.name);
    setEditFirmRif(firm.rif ?? '');
    setEditFirmEmail(firm.contact_email ?? '');
    setEditFirmIsActive(firm.is_active);
    setEditingFirm(firm);
  }

  function closeEditFirmModal() {
    if (!isUpdatingFirm) {
      setEditingFirm(null);
    }
  }

  function openDeleteFirmModal(firm: FirmResponse) {
    setDeleteFirmError(null);
    setDeletingFirm(firm);
  }

  function closeDeleteFirmModal() {
    if (!isDeletingFirm) {
      setDeletingFirm(null);
    }
  }

  function openUserModal() {
    setUserModalError(null);
    setUserRole('accounting_firm');
    setUserFirmId('');
    setUserFullName('');
    setUserEmail('');
    setUserPassword('');
    setShowUserPassword(false);
    setIsUserModalOpen(true);
  }

  function closeUserModal() {
    if (!isCreatingUser) {
      setIsUserModalOpen(false);
    }
  }

  function openEditUserModal(profile: UserProfileResponse) {
    setEditUserError(null);
    setEditUserRole(profile.role === 'superadmin' ? 'superadmin' : 'accounting_firm');
    setEditUserFirmId(profile.firm_id ?? '');
    setEditUserFullName(profile.full_name ?? '');
    setEditUserEmail(profile.email ?? '');
    setEditUserPassword('');
    setShowEditUserPassword(false);
    setEditingUser(profile);
  }

  function closeEditUserModal() {
    if (!isUpdatingUser) {
      setEditingUser(null);
    }
  }

  function openDeleteUserModal(profile: UserProfileResponse) {
    setDeleteUserError(null);
    setDeletingUser(profile);
  }

  function closeDeleteUserModal() {
    if (!isDeletingUser) {
      setDeletingUser(null);
    }
  }

  async function handleToggleFirm(firm: FirmResponse) {
    setActionError(null);
    setTogglingFirmId(firm.id);
    try {
      const updated = await firmsApi.updateFirm(firm.id, { is_active: !firm.is_active });
      setFirms((prev) => prev.map((item) => (item.id === firm.id ? updated : item)));
    } catch (err) {
      setActionError(extractApiError(err, 'No se pudo actualizar el estado de la firma.'));
    } finally {
      setTogglingFirmId(null);
    }
  }

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setModalError(null);

    const cleanName = firmName.trim();
    const cleanRif = firmRif.trim().toUpperCase();
    const cleanContactEmail = contactEmail.trim();
    const cleanAdminName = adminFullName.trim();
    const cleanAdminEmail = adminEmail.trim();
    const cleanAdminPassword = adminPassword.trim();

    if (!cleanName) {
      setModalError('El nombre de la firma contable es obligatorio.');
      return;
    }

    if (cleanAdminEmail && cleanAdminPassword.length < 6) {
      setModalError(
        'La contrasena del administrador inicial es obligatoria y debe tener al menos 6 caracteres.',
      );
      return;
    }

    if (!cleanAdminEmail && cleanAdminPassword) {
      setModalError('Debe indicar el correo del administrador inicial junto con la contrasena.');
      return;
    }

    setIsCreating(true);
    try {
      const created = await firmsApi.createFirm({
        name: cleanName,
        rif: cleanRif || null,
        contact_email: cleanContactEmail || null,
        admin_full_name: cleanAdminName || undefined,
        admin_email: cleanAdminEmail || undefined,
        admin_password: cleanAdminPassword || undefined,
        is_active: true,
      });

      setFirms((prev) => [created, ...prev]);

      const resolvedAdminEmail = cleanAdminEmail || created.contact_email || '';
      if (resolvedAdminEmail || cleanAdminName) {
        setAssignedAdmins((prev) => ({
          ...prev,
          [created.id]: {
            adminFullName: cleanAdminName,
            adminEmail: resolvedAdminEmail,
          },
        }));
      }

      if (cleanAdminEmail && cleanAdminPassword) {
        try {
          const refreshedUsers = await firmsApi.listUsers();
          if (Array.isArray(refreshedUsers)) {
            setUsers(refreshedUsers);
          }
        } catch {
          // Keep current users list if secondary refresh is unavailable.
        }
      }

      setStatusNotice(
        resolvedAdminEmail
          ? `Firma ${created.name} registrada. Administrador inicial asignado: ${resolvedAdminEmail}.`
          : `Firma ${created.name} registrada exitosamente.`,
      );
      setIsModalOpen(false);
    } catch (err) {
      setModalError(extractApiError(err, 'No se pudo registrar la firma contable.'));
    } finally {
      setIsCreating(false);
    }
  }

  async function handleEditFirmSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingFirm || isUpdatingFirm) {
      return;
    }
    setEditFirmError(null);

    const cleanName = editFirmName.trim();
    const cleanRif = editFirmRif.trim().toUpperCase();
    const cleanEmail = editFirmEmail.trim();

    if (!cleanName) {
      setEditFirmError('El nombre de la firma contable es obligatorio.');
      return;
    }

    setIsUpdatingFirm(true);
    try {
      const updated = await firmsApi.updateFirm(editingFirm.id, {
        name: cleanName,
        rif: cleanRif || null,
        contact_email: cleanEmail || null,
        is_active: editFirmIsActive,
      });
      setFirms((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      setStatusNotice(`Firma ${updated.name} actualizada exitosamente.`);
      setEditingFirm(null);
    } catch (err) {
      setEditFirmError(extractApiError(err, 'No se pudieron guardar los cambios de la firma.'));
    } finally {
      setIsUpdatingFirm(false);
    }
  }

  async function handleConfirmDeleteFirm() {
    if (!deletingFirm || isDeletingFirm) {
      return;
    }
    setDeleteFirmError(null);
    setIsDeletingFirm(true);
    try {
      await firmsApi.deleteFirm(deletingFirm.id);
      setFirms((prev) => prev.filter((item) => item.id !== deletingFirm.id));
      setUsers((prev) => prev.filter((item) => item.firm_id !== deletingFirm.id));
      setStatusNotice(
        `Firma ${deletingFirm.name} y sus registros asociados eliminados en cascada.`,
      );
      setDeletingFirm(null);
    } catch (err) {
      setDeleteFirmError(extractApiError(err, 'No se pudo eliminar la firma contable.'));
    } finally {
      setIsDeletingFirm(false);
    }
  }

  async function handleCreateUserSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setUserModalError(null);

    const cleanFullName = userFullName.trim();
    const cleanEmail = userEmail.trim();
    const cleanPassword = userPassword.trim();
    const cleanFirmId = userFirmId.trim();

    if (userRole === 'accounting_firm' && !cleanFirmId) {
      setUserModalError('Debe seleccionar una firma contable para este perfil.');
      return;
    }

    if (!cleanEmail) {
      setUserModalError('El correo electronico es obligatorio.');
      return;
    }

    if (cleanPassword.length < 6) {
      setUserModalError('La contrasena inicial debe tener al menos 6 caracteres.');
      return;
    }

    setIsCreatingUser(true);
    try {
      const createdUser = await firmsApi.createUser({
        role: userRole,
        firm_id: userRole === 'accounting_firm' ? cleanFirmId : null,
        full_name: cleanFullName || null,
        email: cleanEmail,
        password: cleanPassword,
      });

      setUsers((prev) => [createdUser, ...prev]);
      setUsersError(null);
      setStatusNotice(
        `Perfil de usuario ${createdUser.email || cleanEmail} creado exitosamente.`,
      );
      setIsUserModalOpen(false);
    } catch (err) {
      setUserModalError(extractApiError(err, 'No se pudo crear el perfil de usuario.'));
    } finally {
      setIsCreatingUser(false);
    }
  }

  async function handleEditUserSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingUser || isUpdatingUser) {
      return;
    }
    setEditUserError(null);

    const cleanFullName = editUserFullName.trim();
    const cleanEmail = editUserEmail.trim();
    const cleanPassword = editUserPassword.trim();
    const cleanFirmId = editUserFirmId.trim();

    if (editUserRole === 'accounting_firm' && !cleanFirmId) {
      setEditUserError('Debe seleccionar una firma contable para este perfil.');
      return;
    }

    if (!cleanEmail) {
      setEditUserError('El correo electronico es obligatorio.');
      return;
    }

    if (cleanPassword && cleanPassword.length < 6) {
      setEditUserError('La nueva contrasena debe tener al menos 6 caracteres.');
      return;
    }

    const payload: UserProfileUpdatePayload = {
      email: cleanEmail,
      full_name: cleanFullName || null,
      role: editUserRole,
      firm_id: editUserRole === 'accounting_firm' ? cleanFirmId : null,
    };
    if (cleanPassword) {
      payload.password = cleanPassword;
    }

    setIsUpdatingUser(true);
    try {
      const updatedUser = await firmsApi.updateUser(editingUser.id, payload);
      setUsers((prev) => prev.map((item) => (item.id === updatedUser.id ? updatedUser : item)));
      setStatusNotice(
        `Perfil ${updatedUser.email || cleanEmail} actualizado exitosamente.`,
      );
      setEditingUser(null);
    } catch (err) {
      setEditUserError(extractApiError(err, 'No se pudo actualizar el perfil de usuario.'));
    } finally {
      setIsUpdatingUser(false);
    }
  }

  async function handleConfirmDeleteUser() {
    if (!deletingUser || isDeletingUser) {
      return;
    }
    setDeleteUserError(null);
    setIsDeletingUser(true);
    try {
      await firmsApi.deleteUser(deletingUser.id);
      setUsers((prev) => prev.filter((item) => item.id !== deletingUser.id));
      setStatusNotice(
        `Perfil ${deletingUser.email || deletingUser.full_name || deletingUser.id} eliminado.`,
      );
      setDeletingUser(null);
    } catch (err) {
      setDeleteUserError(extractApiError(err, 'No se pudo eliminar el perfil de usuario.'));
    } finally {
      setIsDeletingUser(false);
    }
  }

  return (
    <main className="app-container" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-4)',
          flexWrap: 'wrap',
        }}
      >
        <div>
          <h1>Administracion de Firmas Contables</h1>
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-muted)', marginTop: 'var(--space-1)' }}>
            Gestion multi-tenant de suscripciones y acceso para firmas contables.
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary" onClick={openUserModal}>
            <UserPlus size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>Nuevo Perfil de Usuario</span>
          </button>
          <button type="button" className="btn btn-primary" onClick={openCreateModal}>
            <Plus size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>Nueva Firma Contable</span>
          </button>
        </div>
      </div>

      <section aria-label="Resumen de firmas contables" className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">Total Firmas</span>
          <span className="kpi-value tabular-nums" data-testid="kpi-total-firms">
            {formatIntegerVE(firms.length)}
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Firmas Activas</span>
          <span className="kpi-value tabular-nums" data-testid="kpi-active-firms">
            {formatIntegerVE(activeCount)}
          </span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Firmas Inactivas</span>
          <span className="kpi-value tabular-nums" data-testid="kpi-inactive-firms">
            {formatIntegerVE(inactiveCount)}
          </span>
        </div>
      </section>

      {statusNotice && (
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
          <span>{statusNotice}</span>
        </div>
      )}

      {(loadError || actionError) && (
        <div className="alert-banner alert-error" role="alert">
          <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)', flexWrap: 'wrap' }}>
            <span>{loadError || actionError}</span>
            {loadError && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => void loadDashboard()}
              >
                Reintentar
              </button>
            )}
          </div>
        </div>
      )}

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 'var(--space-3)',
          flexWrap: 'wrap',
        }}
      >
        <div style={{ position: 'relative', flex: '1 1 280px', maxWidth: '420px' }}>
          <label htmlFor="firm-search" className="sr-only">
            Buscar firma contable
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
            id="firm-search"
            type="search"
            className="input"
            placeholder="Buscar firma por nombre, RIF o correo..."
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            style={{ paddingLeft: '36px' }}
          />
        </div>
      </div>

      {loading ? (
        <div className="card" aria-busy="true" aria-label="Cargando firmas contables">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
            <div className="skeleton" style={{ height: '38px', width: '100%' }} />
            <div className="skeleton" style={{ height: '38px', width: '100%' }} />
            <div className="skeleton" style={{ height: '38px', width: '100%' }} />
          </div>
        </div>
      ) : firms.length === 0 && !loadError ? (
        <div
          className="card"
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            textAlign: 'center',
            gap: 'var(--space-3)',
            padding: 'var(--space-8)',
          }}
        >
          <Building2 size={28} strokeWidth={1.75} aria-hidden="true" />
          <h2>No hay firmas contables registradas</h2>
          <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}>
            Cree la primera firma contable para habilitar el acceso de sus contadores y clientes.
          </p>
          <button type="button" className="btn btn-primary" onClick={openCreateModal}>
            <Plus size={16} strokeWidth={1.75} aria-hidden="true" />
            <span>Nueva Firma Contable</span>
          </button>
        </div>
      ) : filteredFirms.length === 0 ? (
        <div
          className="card"
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 'var(--space-4)',
            flexWrap: 'wrap',
          }}
        >
          <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
            No se encontraron firmas para el criterio buscado.
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => setSearchQuery('')}
          >
            Limpiar filtro
          </button>
        </div>
      ) : (
        <div className="table-scroll-container">
          <table aria-label="Firmas contables registradas">
            <thead>
              <tr>
                <th scope="col">Nombre de Firma</th>
                <th scope="col">RIF</th>
                <th scope="col">Correo Contacto</th>
                <th scope="col">Estado</th>
                <th scope="col">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {filteredFirms.map((firm) => {
                const adminInfo = assignedAdmins[firm.id];
                const isToggling = togglingFirmId === firm.id;

                return (
                  <tr key={firm.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{firm.name}</div>
                      {adminInfo?.adminEmail && (
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
                          Admin inicial: {adminInfo.adminEmail}
                        </div>
                      )}
                    </td>
                    <td className="tabular-nums">{firm.rif || '-'}</td>
                    <td>{firm.contact_email || '-'}</td>
                    <td>
                      <span className={firm.is_active ? 'badge badge-success' : 'badge badge-error'}>
                        {firm.is_active ? (
                          <CheckCircle2 size={13} strokeWidth={1.75} aria-hidden="true" />
                        ) : (
                          <XCircle size={13} strokeWidth={1.75} aria-hidden="true" />
                        )}
                        <span>{firm.is_active ? 'Activa' : 'Inactiva'}</span>
                      </span>
                    </td>
                    <td>
                      <div
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 'var(--space-2)',
                          flexWrap: 'wrap',
                        }}
                      >
                        <button
                          type="button"
                          role="switch"
                          aria-checked={firm.is_active}
                          aria-label={`Cambiar estado de ${firm.name}`}
                          className={firm.is_active ? 'toggle-switch is-active' : 'toggle-switch'}
                          disabled={isToggling}
                          onClick={() => void handleToggleFirm(firm)}
                        >
                          {isToggling
                            ? 'Actualizando...'
                            : firm.is_active
                              ? 'Activa'
                              : 'Inactiva'}
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          aria-label={`Editar ${firm.name}`}
                          onClick={() => openEditFirmModal(firm)}
                        >
                          <Pencil size={14} strokeWidth={1.75} aria-hidden="true" />
                          <span>Editar</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          aria-label={`Eliminar ${firm.name}`}
                          onClick={() => openDeleteFirmModal(firm)}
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

      <section
        aria-labelledby="users-section-heading"
        style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 'var(--space-3)',
            flexWrap: 'wrap',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
            <Users size={20} strokeWidth={1.75} aria-hidden="true" />
            <h2 id="users-section-heading">Perfiles de Usuario Registrados</h2>
          </div>
          <span
            className="tabular-nums"
            style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}
          >
            {formatIntegerVE(users.length)} {users.length === 1 ? 'perfil' : 'perfiles'}
          </span>
        </div>

        {usersLoading ? (
          <div className="card" aria-busy="true" aria-label="Cargando perfiles de usuario">
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
              <div className="skeleton" style={{ height: '38px', width: '100%' }} />
              <div className="skeleton" style={{ height: '38px', width: '100%' }} />
            </div>
          </div>
        ) : usersError && users.length === 0 ? (
          <div
            className="card"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 'var(--space-3)',
              flexWrap: 'wrap',
            }}
          >
            <span style={{ fontSize: 'var(--text-sm)', color: 'var(--text-secondary)' }}>
              {usersError}
            </span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void reloadUsersOnly()}
            >
              Reintentar
            </button>
          </div>
        ) : users.length === 0 ? (
          <div
            className="card"
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              textAlign: 'center',
              gap: 'var(--space-3)',
              padding: 'var(--space-6)',
            }}
          >
            <Users size={24} strokeWidth={1.75} aria-hidden="true" />
            <p style={{ fontSize: 'var(--text-sm)', color: 'var(--text-muted)' }}>
              Aun no hay perfiles de usuario listados. Cree un nuevo perfil para otorgar acceso.
            </p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={openUserModal}>
              <UserPlus size={15} strokeWidth={1.75} aria-hidden="true" />
              <span>Nuevo Perfil de Usuario</span>
            </button>
          </div>
        ) : (
          <div className="table-scroll-container">
            <table aria-label="Perfiles de usuario registrados">
              <thead>
                <tr>
                  <th scope="col">Nombre</th>
                  <th scope="col">Correo</th>
                  <th scope="col">Rol</th>
                  <th scope="col">Firma Contable Asociada</th>
                  <th scope="col">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {users.map((profile) => {
                  const associatedFirmName = profile.firm_id
                    ? (firmsById.get(profile.firm_id) ?? profile.firm_id)
                    : null;
                  const profileLabel = profile.email || profile.full_name || profile.id;
                  const isSelf = profile.id === user?.id;

                  return (
                    <tr key={profile.id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{profile.full_name || '-'}</div>
                      </td>
                      <td className="tabular-nums">{profile.email || '-'}</td>
                      <td>
                        {profile.role === 'superadmin' ? (
                          <span className="badge badge-info">
                            <ShieldCheck size={13} strokeWidth={1.75} aria-hidden="true" />
                            <span>SuperAdmin</span>
                          </span>
                        ) : profile.role === 'accounting_firm' ? (
                          <span className="badge badge-success">
                            <Building2 size={13} strokeWidth={1.75} aria-hidden="true" />
                            <span>Firma Contable</span>
                          </span>
                        ) : (
                          <span className="badge">{profile.role}</span>
                        )}
                      </td>
                      <td>
                        {profile.role === 'superadmin'
                          ? 'Acceso Global'
                          : (associatedFirmName ?? '-')}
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
                            aria-label={`Editar ${profileLabel}`}
                            onClick={() => openEditUserModal(profile)}
                          >
                            <Pencil size={14} strokeWidth={1.75} aria-hidden="true" />
                            <span>Editar</span>
                          </button>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            aria-label={`Eliminar ${profileLabel}`}
                            disabled={isSelf}
                            title={
                              isSelf
                                ? 'No puede eliminar su propia cuenta de SuperAdmin activa'
                                : undefined
                            }
                            onClick={() => openDeleteUserModal(profile)}
                            style={{ color: isSelf ? undefined : 'var(--color-error)' }}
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

      {isModalOpen && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeCreateModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-firm-modal-title"
          >
            <div className="card-header">
              <h2 id="create-firm-modal-title" className="card-title">
                Nueva Firma Contable + Admin Inicial
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeCreateModal}
                aria-label="Cerrar modal"
                disabled={isCreating}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {modalError && (
              <div
                className="alert-banner alert-error"
                role="alert"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <span>{modalError}</span>
              </div>
            )}

            <form
              noValidate
              onSubmit={(event) => void handleCreateSubmit(event)}
              style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
            >
              <div>
                <label htmlFor="firm-name" className="label">
                  Nombre de la Firma
                </label>
                <input
                  id="firm-name"
                  type="text"
                  className="input"
                  placeholder="Ej. Despacho Contable Caracas, C.A."
                  value={firmName}
                  onChange={(event) => setFirmName(event.target.value)}
                  disabled={isCreating}
                  required
                />
              </div>

              <div>
                <label htmlFor="firm-rif" className="label">
                  RIF
                </label>
                <input
                  id="firm-rif"
                  type="text"
                  className="input tabular-nums"
                  placeholder="J-40123456-7"
                  value={firmRif}
                  onChange={(event) => setFirmRif(event.target.value.toUpperCase())}
                  disabled={isCreating}
                />
              </div>

              <div>
                <label htmlFor="firm-contact-email" className="label">
                  Correo de Contacto
                </label>
                <input
                  id="firm-contact-email"
                  type="email"
                  className="input"
                  placeholder="contacto@firma.ve"
                  value={contactEmail}
                  onChange={(event) => setContactEmail(event.target.value)}
                  disabled={isCreating}
                />
              </div>

              <div
                style={{
                  paddingTop: 'var(--space-3)',
                  borderTop: '1px solid var(--border-subtle)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 'var(--space-3)',
                }}
              >
                <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--text-muted)' }}>
                  Administrador Inicial de la Firma
                </span>

                <div>
                  <label htmlFor="firm-admin-name" className="label">
                    Nombre del Admin Inicial
                  </label>
                  <input
                    id="firm-admin-name"
                    type="text"
                    className="input"
                    placeholder="Nombre y apellido"
                    value={adminFullName}
                    onChange={(event) => setAdminFullName(event.target.value)}
                    disabled={isCreating}
                  />
                </div>

                <div>
                  <label htmlFor="firm-admin-email" className="label">
                    Correo del Admin Inicial
                  </label>
                  <input
                    id="firm-admin-email"
                    type="email"
                    className="input"
                    placeholder="admin@firma.ve"
                    value={adminEmail}
                    onChange={(event) => setAdminEmail(event.target.value)}
                    disabled={isCreating}
                  />
                </div>

                <div>
                  <label htmlFor="firm-admin-password" className="label">
                    Contrasena del Admin Inicial
                  </label>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                    <input
                      id="firm-admin-password"
                      type={showFirmAdminPassword ? 'text' : 'password'}
                      className="input"
                      placeholder="Minimo 6 caracteres"
                      autoComplete="new-password"
                      value={adminPassword}
                      onChange={(event) => setAdminPassword(event.target.value)}
                      disabled={isCreating}
                      required={Boolean(adminEmail.trim())}
                      minLength={6}
                    />
                    <button
                      type="button"
                      className="icon-btn"
                      onClick={() => setShowFirmAdminPassword((prev) => !prev)}
                      aria-label={
                        showFirmAdminPassword
                          ? 'Ocultar contrasena'
                          : 'Mostrar contrasena'
                      }
                      aria-pressed={showFirmAdminPassword}
                      disabled={isCreating}
                    >
                      {showFirmAdminPassword ? (
                        <EyeOff size={18} strokeWidth={1.75} aria-hidden="true" />
                      ) : (
                        <Eye size={18} strokeWidth={1.75} aria-hidden="true" />
                      )}
                    </button>
                  </div>
                </div>
              </div>

              <div
                style={{
                  display: 'flex',
                  justifyContent: 'flex-end',
                  gap: 'var(--space-2)',
                  marginTop: 'var(--space-2)',
                }}
              >
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={closeCreateModal}
                  disabled={isCreating}
                >
                  Cancelar
                </button>
                <button type="submit" className="btn btn-primary" disabled={isCreating}>
                  {isCreating ? (
                    <>
                      <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                      <span>Registrando...</span>
                    </>
                  ) : (
                    <span>Registrar Firma</span>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {editingFirm && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeEditFirmModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-firm-modal-title"
          >
            <div className="card-header">
              <h2 id="edit-firm-modal-title" className="card-title">
                Editar Firma Contable
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeEditFirmModal}
                aria-label="Cerrar modal de edicion de firma"
                disabled={isUpdatingFirm}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {editFirmError && (
              <div
                className="alert-banner alert-error"
                role="alert"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <span>{editFirmError}</span>
              </div>
            )}

            <form
              noValidate
              onSubmit={(event) => void handleEditFirmSubmit(event)}
              style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
            >
              <div>
                <label htmlFor="edit-firm-name" className="label">
                  Nombre de la Firma
                </label>
                <input
                  id="edit-firm-name"
                  type="text"
                  className="input"
                  value={editFirmName}
                  onChange={(event) => setEditFirmName(event.target.value)}
                  disabled={isUpdatingFirm}
                  required
                />
              </div>

              <div>
                <label htmlFor="edit-firm-rif" className="label">
                  RIF
                </label>
                <input
                  id="edit-firm-rif"
                  type="text"
                  className="input tabular-nums"
                  placeholder="J-40123456-7"
                  value={editFirmRif}
                  onChange={(event) => setEditFirmRif(event.target.value.toUpperCase())}
                  disabled={isUpdatingFirm}
                />
              </div>

              <div>
                <label htmlFor="edit-firm-email" className="label">
                  Correo de Contacto
                </label>
                <input
                  id="edit-firm-email"
                  type="email"
                  className="input"
                  placeholder="contacto@firma.ve"
                  value={editFirmEmail}
                  onChange={(event) => setEditFirmEmail(event.target.value)}
                  disabled={isUpdatingFirm}
                />
              </div>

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
                  htmlFor="edit-firm-active"
                  style={{
                    fontSize: 'var(--text-sm)',
                    fontWeight: 500,
                    color: 'var(--text-primary)',
                    cursor: 'pointer',
                  }}
                >
                  Firma activa en plataforma
                </label>
                <input
                  id="edit-firm-active"
                  type="checkbox"
                  checked={editFirmIsActive}
                  onChange={(event) => setEditFirmIsActive(event.target.checked)}
                  disabled={isUpdatingFirm}
                  style={{ width: '16px', height: '16px', cursor: 'pointer' }}
                />
              </div>

              <div
                style={{
                  display: 'flex',
                  justifyContent: 'flex-end',
                  gap: 'var(--space-2)',
                  marginTop: 'var(--space-2)',
                }}
              >
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={closeEditFirmModal}
                  disabled={isUpdatingFirm}
                >
                  Cancelar
                </button>
                <button type="submit" className="btn btn-primary" disabled={isUpdatingFirm}>
                  {isUpdatingFirm ? (
                    <>
                      <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                      <span>Guardando...</span>
                    </>
                  ) : (
                    <span>Guardar Cambios</span>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {deletingFirm && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeDeleteFirmModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-firm-modal-title"
          >
            <div className="card-header">
              <h2 id="delete-firm-modal-title" className="card-title">
                Confirmar Eliminacion de Firma Contable
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeDeleteFirmModal}
                aria-label="Cerrar modal de eliminacion de firma"
                disabled={isDeletingFirm}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {deleteFirmError && (
              <div
                className="alert-banner alert-error"
                role="alert"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <span>{deleteFirmError}</span>
              </div>
            )}

            <div className="alert-banner alert-warning" style={{ marginBottom: 'var(--space-4)' }}>
              <AlertTriangle size={18} strokeWidth={1.75} aria-hidden="true" />
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' }}>
                <strong>{deletingFirm.name}</strong>
                <span>
                  Esta accion eliminara en cascada la firma contable, todos sus usuarios,
                  empresas cliente, documentos generados y archivos almacenados en Storage.
                </span>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 'var(--space-2)' }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={closeDeleteFirmModal}
                disabled={isDeletingFirm}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleConfirmDeleteFirm()}
                disabled={isDeletingFirm}
                style={{
                  backgroundColor: 'var(--color-error)',
                  borderColor: 'var(--color-error)',
                }}
              >
                {isDeletingFirm ? (
                  <>
                    <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminando...</span>
                  </>
                ) : (
                  <>
                    <Trash2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminar Firma</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {isUserModalOpen && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeUserModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="create-user-modal-title"
          >
            <div className="card-header">
              <h2 id="create-user-modal-title" className="card-title">
                Nuevo Perfil de Usuario
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeUserModal}
                aria-label="Cerrar modal de perfil"
                disabled={isCreatingUser}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {userModalError && (
              <div
                className="alert-banner alert-error"
                role="alert"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <span>{userModalError}</span>
              </div>
            )}

            <form
              noValidate
              onSubmit={(event) => void handleCreateUserSubmit(event)}
              style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
            >
              <div>
                <label htmlFor="user-role" className="label">
                  Rol
                </label>
                <select
                  id="user-role"
                  className="select"
                  value={userRole}
                  onChange={(event) => {
                    const nextRole = event.target.value as 'superadmin' | 'accounting_firm';
                    setUserRole(nextRole);
                    if (nextRole === 'superadmin') {
                      setUserFirmId('');
                    }
                  }}
                  disabled={isCreatingUser}
                >
                  <option value="accounting_firm">Firma Contable (accounting_firm)</option>
                  <option value="superadmin">SuperAdmin (superadmin)</option>
                </select>
              </div>

              {userRole === 'accounting_firm' && (
                <div>
                  <label htmlFor="user-firm-id" className="label">
                    Firma Contable
                  </label>
                  <select
                    id="user-firm-id"
                    className="select"
                    value={userFirmId}
                    onChange={(event) => setUserFirmId(event.target.value)}
                    disabled={isCreatingUser}
                    required
                  >
                    <option value="">Seleccione una firma contable...</option>
                    {firms.map((firm) => (
                      <option key={firm.id} value={firm.id}>
                        {firm.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label htmlFor="user-full-name" className="label">
                  Nombre Completo
                </label>
                <input
                  id="user-full-name"
                  type="text"
                  className="input"
                  placeholder="Ej. Lic. Maria Gonzalez"
                  value={userFullName}
                  onChange={(event) => setUserFullName(event.target.value)}
                  disabled={isCreatingUser}
                />
              </div>

              <div>
                <label htmlFor="user-email" className="label">
                  Correo Electronico
                </label>
                <input
                  id="user-email"
                  type="email"
                  className="input"
                  placeholder="usuario@firma.ve"
                  autoComplete="email"
                  value={userEmail}
                  onChange={(event) => setUserEmail(event.target.value)}
                  disabled={isCreatingUser}
                  required
                />
              </div>

              <div>
                <label htmlFor="user-password" className="label">
                  Contrasena Inicial
                </label>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                  <input
                    id="user-password"
                    type={showUserPassword ? 'text' : 'password'}
                    className="input"
                    placeholder="Minimo 6 caracteres"
                    autoComplete="new-password"
                    value={userPassword}
                    onChange={(event) => setUserPassword(event.target.value)}
                    disabled={isCreatingUser}
                    required
                    minLength={6}
                  />
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => setShowUserPassword((prev) => !prev)}
                    aria-label={showUserPassword ? 'Ocultar contrasena' : 'Mostrar contrasena'}
                    aria-pressed={showUserPassword}
                    disabled={isCreatingUser}
                  >
                    {showUserPassword ? (
                      <EyeOff size={18} strokeWidth={1.75} aria-hidden="true" />
                    ) : (
                      <Eye size={18} strokeWidth={1.75} aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              <div
                style={{
                  display: 'flex',
                  justifyContent: 'flex-end',
                  gap: 'var(--space-2)',
                  marginTop: 'var(--space-2)',
                }}
              >
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={closeUserModal}
                  disabled={isCreatingUser}
                >
                  Cancelar
                </button>
                <button type="submit" className="btn btn-primary" disabled={isCreatingUser}>
                  {isCreatingUser ? (
                    <>
                      <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                      <span>Creando...</span>
                    </>
                  ) : (
                    <span>Crear Perfil</span>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {editingUser && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeEditUserModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-user-modal-title"
          >
            <div className="card-header">
              <h2 id="edit-user-modal-title" className="card-title">
                Editar Perfil de Usuario
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeEditUserModal}
                aria-label="Cerrar modal de edicion de perfil"
                disabled={isUpdatingUser}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {editUserError && (
              <div
                className="alert-banner alert-error"
                role="alert"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <span>{editUserError}</span>
              </div>
            )}

            <form
              noValidate
              onSubmit={(event) => void handleEditUserSubmit(event)}
              style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}
            >
              <div>
                <label htmlFor="edit-user-role" className="label">
                  Rol
                </label>
                <select
                  id="edit-user-role"
                  className="select"
                  value={editUserRole}
                  onChange={(event) => {
                    const nextRole = event.target.value as 'superadmin' | 'accounting_firm';
                    setEditUserRole(nextRole);
                    if (nextRole === 'superadmin') {
                      setEditUserFirmId('');
                    }
                  }}
                  disabled={isUpdatingUser}
                >
                  <option value="accounting_firm">Firma Contable (accounting_firm)</option>
                  <option value="superadmin">SuperAdmin (superadmin)</option>
                </select>
              </div>

              {editUserRole === 'accounting_firm' && (
                <div>
                  <label htmlFor="edit-user-firm-id" className="label">
                    Firma Contable
                  </label>
                  <select
                    id="edit-user-firm-id"
                    className="select"
                    value={editUserFirmId}
                    onChange={(event) => setEditUserFirmId(event.target.value)}
                    disabled={isUpdatingUser}
                    required
                  >
                    <option value="">Seleccione una firma contable...</option>
                    {firms.map((firm) => (
                      <option key={firm.id} value={firm.id}>
                        {firm.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label htmlFor="edit-user-full-name" className="label">
                  Nombre Completo
                </label>
                <input
                  id="edit-user-full-name"
                  type="text"
                  className="input"
                  value={editUserFullName}
                  onChange={(event) => setEditUserFullName(event.target.value)}
                  disabled={isUpdatingUser}
                />
              </div>

              <div>
                <label htmlFor="edit-user-email" className="label">
                  Correo Electronico
                </label>
                <input
                  id="edit-user-email"
                  type="email"
                  className="input"
                  autoComplete="email"
                  value={editUserEmail}
                  onChange={(event) => setEditUserEmail(event.target.value)}
                  disabled={isUpdatingUser}
                  required
                />
              </div>

              <div>
                <label htmlFor="edit-user-password" className="label">
                  Nueva Contrasena (Opcional)
                </label>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                  <input
                    id="edit-user-password"
                    type={showEditUserPassword ? 'text' : 'password'}
                    className="input"
                    placeholder="Dejar vacio para mantener la actual"
                    autoComplete="new-password"
                    value={editUserPassword}
                    onChange={(event) => setEditUserPassword(event.target.value)}
                    disabled={isUpdatingUser}
                  />
                  <button
                    type="button"
                    className="icon-btn"
                    onClick={() => setShowEditUserPassword((prev) => !prev)}
                    aria-label={
                      showEditUserPassword ? 'Ocultar contrasena' : 'Mostrar contrasena'
                    }
                    aria-pressed={showEditUserPassword}
                    disabled={isUpdatingUser}
                  >
                    {showEditUserPassword ? (
                      <EyeOff size={18} strokeWidth={1.75} aria-hidden="true" />
                    ) : (
                      <Eye size={18} strokeWidth={1.75} aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              <div
                style={{
                  display: 'flex',
                  justifyContent: 'flex-end',
                  gap: 'var(--space-2)',
                  marginTop: 'var(--space-2)',
                }}
              >
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={closeEditUserModal}
                  disabled={isUpdatingUser}
                >
                  Cancelar
                </button>
                <button type="submit" className="btn btn-primary" disabled={isUpdatingUser}>
                  {isUpdatingUser ? (
                    <>
                      <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                      <span>Guardando...</span>
                    </>
                  ) : (
                    <span>Guardar Cambios</span>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {deletingUser && (
        <div
          className="modal-overlay"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              closeDeleteUserModal();
            }
          }}
        >
          <div
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-user-modal-title"
          >
            <div className="card-header">
              <h2 id="delete-user-modal-title" className="card-title">
                Confirmar Eliminacion de Perfil
              </h2>
              <button
                type="button"
                className="icon-btn"
                onClick={closeDeleteUserModal}
                aria-label="Cerrar modal de eliminacion de perfil"
                disabled={isDeletingUser}
              >
                <XCircle size={18} strokeWidth={1.75} aria-hidden="true" />
              </button>
            </div>

            {deleteUserError && (
              <div
                className="alert-banner alert-error"
                role="alert"
                style={{ marginBottom: 'var(--space-4)' }}
              >
                <span>{deleteUserError}</span>
              </div>
            )}

            <div className="alert-banner alert-warning" style={{ marginBottom: 'var(--space-4)' }}>
              <AlertTriangle size={18} strokeWidth={1.75} aria-hidden="true" />
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' }}>
                <strong>
                  {deletingUser.full_name || deletingUser.email || deletingUser.id}
                </strong>
                <span>
                  Se eliminara permanentemente el acceso de {deletingUser.email || 'este usuario'}{' '}
                  y su perfil asociado en la plataforma.
                </span>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 'var(--space-2)' }}>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={closeDeleteUserModal}
                disabled={isDeletingUser}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => void handleConfirmDeleteUser()}
                disabled={isDeletingUser}
                style={{
                  backgroundColor: 'var(--color-error)',
                  borderColor: 'var(--color-error)',
                }}
              >
                {isDeletingUser ? (
                  <>
                    <Loader2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminando...</span>
                  </>
                ) : (
                  <>
                    <Trash2 size={16} strokeWidth={1.75} aria-hidden="true" />
                    <span>Eliminar Perfil</span>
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

export default SuperAdminPage;
