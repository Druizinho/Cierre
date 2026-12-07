import axios, {
  AxiosError,
  CanceledError,
  type GenericAbortSignal,
  type InternalAxiosRequestConfig,
} from 'axios';
import { createClient, type SupabaseClient } from '@supabase/supabase-js';
import { beginWakeUpRequest, endWakeUpRequest } from './wakeupTracker';
import type {
  CompanyCreatePayload,
  CompanyResponse,
  CompanyUpdatePayload,
  FirmCreatePayload,
  FirmResponse,
  FirmUpdatePayload,
  GeneratedStatementResponse,
  StatementDownloadResponse,
  UserProfileCreatePayload,
  UserProfileResponse,
  UserProfileUpdatePayload,
} from '../types/domain';

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL as string | undefined)?.trim() || '';
const supabaseAnonKey =
  (import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined)?.trim() || '';

export const isSupabaseConfigured = Boolean(supabaseUrl && supabaseAnonKey);

export const supabase: SupabaseClient = createClient(
  isSupabaseConfigured ? supabaseUrl : 'https://placeholder.supabase.co',
  isSupabaseConfigured ? supabaseAnonKey : 'placeholder-anon-key',
  {
    auth: {
      persistSession: isSupabaseConfigured,
      autoRefreshToken: isSupabaseConfigured,
      detectSessionInUrl: isSupabaseConfigured,
    },
  },
);

const apiBaseUrl =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://localhost:8000';

export const apiClient = axios.create({
  baseURL: apiBaseUrl,
  timeout: 60_000,
});

let currentAuthToken: string | null = null;

export function setAuthToken(token: string | null): void {
  currentAuthToken = token && token.trim() ? token.trim() : null;
}

export function getAuthToken(): string | null {
  return currentAuthToken;
}

export const COLD_START_MAX_RETRIES = 2;
export const COLD_START_RETRY_DELAY_MS = 1_500;

const RETRYABLE_COLD_START_STATUSES = new Set([502, 503, 504]);
const NON_RETRYABLE_ERROR_CODES = new Set(['ERR_CANCELED', 'ECONNABORTED', 'ETIMEDOUT']);

interface WakeUpAxiosRequestConfig extends InternalAxiosRequestConfig {
  _wakeUpId?: symbol;
  _coldStartRetryCount?: number;
}

function createAbortError(config: WakeUpAxiosRequestConfig): CanceledError<unknown> {
  return new CanceledError('canceled', config);
}

function isRetryableColdStartError(
  error: unknown,
  config: WakeUpAxiosRequestConfig | undefined,
): boolean {
  if (!config) {
    return false;
  }
  if (!axios.isAxiosError(error)) {
    return false;
  }
  if (axios.isCancel(error)) {
    return false;
  }
  if (config.signal?.aborted) {
    return false;
  }
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    return false;
  }

  const method = config.method?.toUpperCase();
  if (method !== 'GET' && method !== 'HEAD') {
    return false;
  }

  const retryCount = config._coldStartRetryCount ?? 0;
  if (retryCount >= COLD_START_MAX_RETRIES) {
    return false;
  }

  const code = error.code;
  if (typeof code === 'string' && NON_RETRYABLE_ERROR_CODES.has(code)) {
    return false;
  }

  if (!error.response) {
    return true;
  }

  const status = error.response.status;
  return typeof status === 'number' && RETRYABLE_COLD_START_STATUSES.has(status);
}

function sleepWithAbort(
  delayMs: number,
  signal: GenericAbortSignal | undefined,
  config: WakeUpAxiosRequestConfig,
): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(createAbortError(config));
  }

  return new Promise<void>((resolve, reject) => {
    let settled = false;

    const cleanup = () => {
      if (signal?.removeEventListener) {
        signal.removeEventListener('abort', onAbort);
      }
    };

    const onAbort = () => {
      if (settled) {
        return;
      }
      settled = true;
      clearTimeout(timer);
      cleanup();
      reject(createAbortError(config));
    };

    const timer = setTimeout(() => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      resolve();
    }, delayMs);

    if (signal?.addEventListener) {
      signal.addEventListener('abort', onAbort, { once: true });
    }
  });
}

apiClient.interceptors.request.use(
  async (rawConfig) => {
    const config = rawConfig as WakeUpAxiosRequestConfig;
    try {
      if (!currentAuthToken && isSupabaseConfigured) {
        try {
          const { data } = await supabase.auth.getSession();
          if (data?.session?.access_token) {
            currentAuthToken = data.session.access_token;
          }
        } catch {
          // Proceed without token if session hydration fails.
        }
      }
      if (currentAuthToken) {
        config.headers.set('Authorization', `Bearer ${currentAuthToken}`);
      }
      config._wakeUpId ??= beginWakeUpRequest();
      return config;
    } catch (error) {
      endWakeUpRequest(config._wakeUpId);
      throw error;
    }
  },
  (error: unknown) => {
    const config = (error as { config?: WakeUpAxiosRequestConfig } | null | undefined)?.config;
    endWakeUpRequest(config?._wakeUpId);
    return Promise.reject(error);
  },
);

apiClient.interceptors.response.use(
  (response) => {
    const config = response.config as WakeUpAxiosRequestConfig | undefined;
    endWakeUpRequest(config?._wakeUpId);
    return response;
  },
  async (error: unknown) => {
    const config = (error as Partial<AxiosError> | null | undefined)?.config as
      | WakeUpAxiosRequestConfig
      | undefined;

    if (!isRetryableColdStartError(error, config) || !config) {
      endWakeUpRequest(config?._wakeUpId);
      return Promise.reject(error);
    }

    const nextRetryCount = (config._coldStartRetryCount ?? 0) + 1;
    config._coldStartRetryCount = nextRetryCount;
    const delayMs = COLD_START_RETRY_DELAY_MS * nextRetryCount;

    try {
      await sleepWithAbort(delayMs, config.signal, config);
    } catch (abortError) {
      endWakeUpRequest(config._wakeUpId);
      return Promise.reject(abortError);
    }

    if (config.signal?.aborted) {
      endWakeUpRequest(config._wakeUpId);
      return Promise.reject(createAbortError(config));
    }

    return apiClient.request(config);
  },
);

export const firmsApi = {
  async listFirms(): Promise<FirmResponse[]> {
    const response = await apiClient.get<FirmResponse[]>('/api/firms');
    return response.data;
  },

  async createFirm(payload: FirmCreatePayload): Promise<FirmResponse> {
    const sanitizedBody: Record<string, unknown> = {
      name: payload.name.trim(),
      rif: payload.rif?.trim() || null,
      contact_email: payload.contact_email?.trim() || payload.admin_email?.trim() || null,
      is_active: payload.is_active ?? true,
    };

    const adminFullName = payload.admin_full_name?.trim();
    if (adminFullName) {
      sanitizedBody.admin_full_name = adminFullName;
    }

    const adminEmail = payload.admin_email?.trim();
    if (adminEmail) {
      sanitizedBody.admin_email = adminEmail;
    }

    const adminPassword = payload.admin_password?.trim();
    if (adminPassword) {
      sanitizedBody.admin_password = adminPassword;
    }

    const response = await apiClient.post<FirmResponse>('/api/firms', sanitizedBody);
    return response.data;
  },

  async updateFirm(firmId: string, payload: FirmUpdatePayload): Promise<FirmResponse> {
    const response = await apiClient.patch<FirmResponse>(`/api/firms/${firmId}`, payload);
    return response.data;
  },

  async deleteFirm(firmId: string): Promise<{ deleted: boolean; id: string }> {
    const response = await apiClient.delete<{ deleted: boolean; id: string }>(
      `/api/firms/${firmId}`,
    );
    return response.data;
  },

  async listUsers(): Promise<UserProfileResponse[]> {
    const response = await apiClient.get<UserProfileResponse[]>('/api/firms/users');
    return response.data;
  },

  async createUser(payload: UserProfileCreatePayload): Promise<UserProfileResponse> {
    const sanitizedBody: UserProfileCreatePayload = {
      email: payload.email.trim(),
      password: payload.password.trim(),
      full_name: payload.full_name?.trim() || null,
      role: payload.role,
      firm_id: payload.role === 'accounting_firm' ? payload.firm_id?.trim() || null : null,
    };
    const response = await apiClient.post<UserProfileResponse>('/api/firms/users', sanitizedBody);
    return response.data;
  },

  async updateUser(
    userId: string,
    payload: UserProfileUpdatePayload,
  ): Promise<UserProfileResponse> {
    const sanitizedBody: UserProfileUpdatePayload = {};
    if (payload.email !== undefined) {
      const cleanEmail = payload.email.trim();
      if (cleanEmail) {
        sanitizedBody.email = cleanEmail;
      }
    }
    if (payload.password !== undefined) {
      const cleanPassword = payload.password.trim();
      if (cleanPassword) {
        sanitizedBody.password = cleanPassword;
      }
    }
    if (payload.full_name !== undefined) {
      sanitizedBody.full_name = payload.full_name?.trim() || null;
    }
    if (payload.role !== undefined) {
      sanitizedBody.role = payload.role;
    }
    if (payload.role === 'superadmin') {
      sanitizedBody.firm_id = null;
    } else if (payload.firm_id !== undefined) {
      sanitizedBody.firm_id = payload.firm_id?.trim() || null;
    }

    const response = await apiClient.patch<UserProfileResponse>(
      `/api/firms/users/${userId}`,
      sanitizedBody,
    );
    return response.data;
  },

  async deleteUser(userId: string): Promise<{ deleted: boolean; id: string }> {
    const response = await apiClient.delete<{ deleted: boolean; id: string }>(
      `/api/firms/users/${userId}`,
    );
    return response.data;
  },
};

export const companiesApi = {
  async listCompanies(firmId?: string): Promise<CompanyResponse[]> {
    const response = await apiClient.get<CompanyResponse[]>('/api/companies', {
      params: firmId ? { firm_id: firmId } : undefined,
    });
    return response.data;
  },

  async createCompany(payload: CompanyCreatePayload): Promise<CompanyResponse> {
    const response = await apiClient.post<CompanyResponse>('/api/companies', payload);
    return response.data;
  },

  async updateCompany(
    companyId: string,
    payload: CompanyUpdatePayload,
  ): Promise<CompanyResponse> {
    const response = await apiClient.patch<CompanyResponse>(
      `/api/companies/${companyId}`,
      payload,
    );
    return response.data;
  },

  async deleteCompany(companyId: string): Promise<{ deleted: boolean; id: string }> {
    const response = await apiClient.delete<{ deleted: boolean; id: string }>(
      `/api/companies/${companyId}`,
    );
    return response.data;
  },
};

export const statementsApi = {
  async processStatement(params: {
    companyId: string;
    periodLabel: string;
    file: File;
    bankCode?: string;
  }): Promise<GeneratedStatementResponse> {
    const formData = new FormData();
    formData.append('company_id', params.companyId);
    formData.append('period_label', params.periodLabel);
    formData.append('file', params.file);
    if (params.bankCode && params.bankCode !== 'AUTO') {
      formData.append('bank_code', params.bankCode);
    }

    const response = await apiClient.post<GeneratedStatementResponse>(
      '/api/statements/process',
      formData,
    );
    return response.data;
  },

  async listStatements(companyId: string): Promise<GeneratedStatementResponse[]> {
    const response = await apiClient.get<GeneratedStatementResponse[]>('/api/statements', {
      params: { company_id: companyId },
    });
    return response.data;
  },

  async getDownloadUrl(
    statementId: string,
    fileType: 'xlsx' | 'pdf',
  ): Promise<StatementDownloadResponse> {
    const response = await apiClient.get<StatementDownloadResponse>(
      `/api/statements/${statementId}/download`,
      { params: { file_type: fileType } },
    );
    return response.data;
  },

  async deleteStatement(statementId: string): Promise<{ deleted: boolean; id: string }> {
    const response = await apiClient.delete<{ deleted: boolean; id: string }>(
      `/api/statements/${statementId}`,
    );
    return response.data;
  },
};

export const DEMO_FIRMS: FirmResponse[] = [
  {
    id: 'firm-demo-001',
    name: 'Contadores Asociados Caracas, S.C.',
    rif: 'J-40192837-5',
    contact_email: 'administracion@contadoresccs.ve',
    is_active: true,
    created_at: '2026-01-15T14:00:00Z',
  },
  {
    id: 'firm-demo-002',
    name: 'Consultoria Fiscal Occidente, C.A.',
    rif: 'J-31564789-2',
    contact_email: 'contacto@fiscaloccidente.ve',
    is_active: true,
    created_at: '2026-03-22T10:30:00Z',
  },
  {
    id: 'firm-demo-003',
    name: 'Auditoria Integral Valencia, S.R.L.',
    rif: 'J-29841205-0',
    contact_email: 'info@auditoriavalencia.ve',
    is_active: false,
    created_at: '2025-11-08T16:45:00Z',
  },
];

export const DEMO_COMPANIES: CompanyResponse[] = [
  {
    id: 'comp-bdv-001',
    firm_id: 'firm-demo-001',
    business_name: 'COMERCIALIZADORA LOS ANDES, C.A.',
    rif: 'J-40512890-4',
    default_bank: 'BDV',
    account_mask: '0102****7885',
    is_active: true,
    created_at: '2026-02-01T09:00:00Z',
  },
  {
    id: 'comp-bdt-002',
    firm_id: 'firm-demo-001',
    business_name: 'DISTRIBUIDORA EL SOL, C.A.',
    rif: 'J-41209876-1',
    default_bank: 'BDT',
    account_mask: '0175-****-**-*****4041',
    is_active: true,
    created_at: '2026-04-12T11:20:00Z',
  },
];

export const BDV_SAMPLE_STATEMENT_604: GeneratedStatementResponse = {
  id: 'stmt-bdv-oct-2026',
  firm_id: 'firm-demo-001',
  company_id: 'comp-bdv-001',
  bank_code: 'BDV',
  bank_name: 'Banco de Venezuela',
  sudeban_code: '0102',
  account_number: '0102****7885',
  period_label: 'OCTUBRE 2026',
  original_pdf_filename: 'BDV_0102_7885_OCTUBRE_2026.pdf',
  pdf_storage_path: 'firm-demo-001/comp-bdv-001/20261031_OCTUBRE_2026/original.pdf',
  excel_storage_path:
    'firm-demo-001/comp-bdv-001/20261031_OCTUBRE_2026/ESTADO_DE_CUENTA_J405128904_BDV_OCTUBRE_2026.xlsx',
  transactions_count: 604,
  unclassified_rows_count: 2,
  unclassified_rows_detail: [
    {
      excel_row: 118,
      tx_date: '2026-10-08',
      reference: '0120200010268',
      description: 'PAGO A TERCEROS BDV PROVEEDOR INSUMOS',
      movement_type: 'ND',
      amount: 6839.0,
      assigned_category: 'OTROS_EGRESOS',
      review_reason: 'Transferencia saliente a tercero requiere verificacion de proveedor',
    },
    {
      excel_row: 402,
      tx_date: '2026-10-21',
      reference: '0004501928374',
      description: 'PAGO A OTROS BANCOS DISTR COMERCIAL',
      movement_type: 'ND',
      amount: 14250.5,
      assigned_category: 'OTROS_EGRESOS',
      review_reason: 'Pago saliente a otro banco sin regla automatica especifica',
    },
  ],
  totals_summary: {
    total_credits: 1234567.89,
    total_debits: 1189420.45,
    credits_count: 248,
    debits_count: 356,
    by_category: {
      LIQ_POS: 742114.23,
      PAGO_MOVIL: 486210.16,
      ABONO_INT: 1243.5,
      OTROS_CREDITOS: 5000.0,
      COMISION_PM_OTROS: 3420.8,
      COMISION_PM_BDV: 1150.4,
      COMISION_TRANSF: 2890.0,
      COMISION_POS: 11420.65,
      COMISION_OTRA: 318.15,
      MTO_CTA: 450.0,
      IGTF_IMPUESTO: 2180.45,
      RET_ISLR: 62.18,
      OTROS_EGRESOS: 1167527.82,
    },
    comision_pm_otros: 3420.8,
    comision_pm_bdv: 1150.4,
    comision_transf: 2890.0,
    comision_pos: 11420.65,
    comision_otra: 318.15,
    subtotal_comisiones_bancarias: 19200.0,
    mto_cta: 450.0,
    igtf_impuesto: 2180.45,
    ret_islr: 62.18,
    otros_egresos: 1167527.82,
    total_columna_h: 19200.0,
    total_gastos_deducibles: 19650.0,
    total_cargos_bancarios_fiscales: 21892.63,
  },
  created_by: 'demo-firm-user-1',
  created_at: '2026-10-31T18:15:00Z',
  excel_download_url: null,
  pdf_download_url: null,
};

export const BDT_SAMPLE_STATEMENT_230: GeneratedStatementResponse = {
  id: 'stmt-bdt-oct-2026',
  firm_id: 'firm-demo-001',
  company_id: 'comp-bdt-002',
  bank_code: 'BDT',
  bank_name: 'Banco Digital de los Trabajadores',
  sudeban_code: '0175',
  account_number: '0175-****-**-*****4041',
  period_label: 'OCTUBRE 2026',
  original_pdf_filename: 'BDT_0175_4041_OCTUBRE_2026.pdf',
  pdf_storage_path: 'firm-demo-001/comp-bdt-002/20261031_OCTUBRE_2026/original.pdf',
  excel_storage_path:
    'firm-demo-001/comp-bdt-002/20261031_OCTUBRE_2026/ESTADO_DE_CUENTA_J412098761_BDT_OCTUBRE_2026.xlsx',
  transactions_count: 230,
  unclassified_rows_count: 1,
  unclassified_rows_detail: [
    {
      excel_row: 64,
      tx_date: '2026-10-14',
      reference: '0009182736451',
      description: 'CR. INM. PAGO PROVEEDOR TECNOLOGICO',
      movement_type: 'ND',
      amount: 12450.0,
      assigned_category: 'OTROS_EGRESOS',
      review_reason: 'Credito inmediato saliente (ND) requiere revision manual en Columna H',
    },
  ],
  totals_summary: {
    total_credits: 482910.4,
    total_debits: 461205.8,
    credits_count: 76,
    debits_count: 154,
    by_category: {
      LIQ_POS: 318450.0,
      PAGO_MOVIL: 163820.4,
      ABONO_INT: 640.0,
      OTROS_CREDITOS: 0.0,
      COMISION_PM_OTROS: 1480.25,
      COMISION_PM_BDV: 410.0,
      COMISION_TRANSF: 1920.5,
      COMISION_POS: 4875.15,
      COMISION_OTRA: 214.1,
      MTO_CTA: 320.0,
      IGTF_IMPUESTO: 840.8,
      RET_ISLR: 32.0,
      OTROS_EGRESOS: 451113.0,
    },
    comision_pm_otros: 1480.25,
    comision_pm_bdv: 410.0,
    comision_transf: 1920.5,
    comision_pos: 4875.15,
    comision_otra: 214.1,
    subtotal_comisiones_bancarias: 8900.0,
    mto_cta: 320.0,
    igtf_impuesto: 840.8,
    ret_islr: 32.0,
    otros_egresos: 451113.0,
    total_columna_h: 8900.0,
    total_gastos_deducibles: 9220.0,
    total_cargos_bancarios_fiscales: 10092.8,
  },
  created_by: 'demo-firm-user-1',
  created_at: '2026-10-31T19:00:00Z',
  excel_download_url: null,
  pdf_download_url: null,
};
