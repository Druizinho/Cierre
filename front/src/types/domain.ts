export type UserRole = 'superadmin' | 'accounting_firm' | 'client_company';

export type ThemeMode = 'light' | 'dark';

export interface AuthenticatedUser {
  id: string;
  email: string | null;
  role: UserRole;
  full_name: string | null;
  firm_id: string | null;
  company_id: string | null;
}

export type CategoryCode =
  | 'LIQ_POS'
  | 'PAGO_MOVIL'
  | 'ABONO_INT'
  | 'OTROS_CREDITOS'
  | 'COMISION_PM_OTROS'
  | 'COMISION_PM_BDV'
  | 'COMISION_TRANSF'
  | 'COMISION_POS'
  | 'COMISION_OTRA'
  | 'MTO_CTA'
  | 'IGTF_IMPUESTO'
  | 'RET_ISLR'
  | 'OTROS_EGRESOS';

export const ALL_CATEGORY_CODES: readonly CategoryCode[] = [
  'LIQ_POS',
  'PAGO_MOVIL',
  'ABONO_INT',
  'OTROS_CREDITOS',
  'COMISION_PM_OTROS',
  'COMISION_PM_BDV',
  'COMISION_TRANSF',
  'COMISION_POS',
  'COMISION_OTRA',
  'MTO_CTA',
  'IGTF_IMPUESTO',
  'RET_ISLR',
  'OTROS_EGRESOS',
] as const;

export const INFLOW_CATEGORIES: readonly CategoryCode[] = [
  'LIQ_POS',
  'PAGO_MOVIL',
  'ABONO_INT',
  'OTROS_CREDITOS',
] as const;

export const CATEGORY_LABELS: Record<CategoryCode, string> = {
  LIQ_POS: 'Liquidacion Punto de Venta',
  PAGO_MOVIL: 'Pago Movil y Transferencias',
  ABONO_INT: 'Abono de Intereses',
  OTROS_CREDITOS: 'Otros Creditos',
  COMISION_PM_OTROS: 'Comision Pago Movil Otros Bancos',
  COMISION_PM_BDV: 'Comision Pago Movil Mismo Banco',
  COMISION_TRANSF: 'Comision Transferencias',
  COMISION_POS: 'Comision Uso / Mantenimiento POS',
  COMISION_OTRA: 'Otras Comisiones Bancarias',
  MTO_CTA: 'Mantenimiento de Cuenta',
  IGTF_IMPUESTO: 'IGTF (Impuesto Grandes Transacciones 3%)',
  RET_ISLR: 'Retencion ISLR POS',
  OTROS_EGRESOS: 'Otros Egresos',
};

export interface SudebanBank {
  code: string;
  sudebanCode: string;
  name: string;
}

export const SUDEBAN_BANKS: ReadonlyArray<SudebanBank> = [
  { code: 'BDV', sudebanCode: '0102', name: 'Banco de Venezuela' },
  { code: 'BDT', sudebanCode: '0175', name: 'Banco Digital de los Trabajadores' },
  { code: 'BANESCO', sudebanCode: '0134', name: 'Banesco Banco Universal' },
  { code: 'MERCANTIL', sudebanCode: '0105', name: 'Banco Mercantil' },
  { code: 'PROVINCIAL', sudebanCode: '0108', name: 'BBVA Provincial' },
  { code: 'BNC', sudebanCode: '0191', name: 'Banco Nacional de Credito' },
  { code: 'BANCAMIGA', sudebanCode: '0172', name: 'Bancamiga Banco Universal' },
  { code: 'BANCARIBE', sudebanCode: '0114', name: 'Bancaribe' },
  { code: 'TESORO', sudebanCode: '0163', name: 'Banco del Tesoro' },
  { code: 'EXTERIOR', sudebanCode: '0115', name: 'Banco Exterior' },
  { code: 'BFC', sudebanCode: '0151', name: 'BFC Banco Fondo Comun' },
  { code: 'VENEZOLANO', sudebanCode: '0104', name: 'Venezolano de Credito' },
] as const;

export interface ParsedTransaction {
  row_index: number;
  excel_row: number;
  tx_date: string;
  reference: string;
  description: string;
  movement_type: 'ND' | 'NC';
  debit: number;
  credit: number;
  category_code: CategoryCode;
  needs_review: boolean;
  review_reason: string | null;
}

export interface ReviewAlertItem {
  excel_row: number;
  tx_date: string;
  reference: string;
  description: string;
  movement_type: 'ND' | 'NC';
  amount: number;
  assigned_category: CategoryCode;
  review_reason: string;
}

export interface StatementTotalsSummary {
  total_credits: number;
  total_debits: number;
  credits_count: number;
  debits_count: number;
  by_category: Record<string, number>;
  comision_pm_otros: number;
  comision_pm_bdv: number;
  comision_transf: number;
  comision_pos: number;
  comision_otra: number;
  subtotal_comisiones_bancarias: number;
  mto_cta: number;
  igtf_impuesto: number;
  ret_islr: number;
  otros_egresos: number;
  total_columna_h: number;
  total_gastos_deducibles: number;
  total_cargos_bancarios_fiscales: number;
}

export interface ParsedStatement {
  bank_code: string;
  bank_name: string;
  sudeban_code: string;
  company_name: string;
  rif: string;
  account_number: string;
  period_label: string;
  reported_total_debits: number | null;
  reported_total_credits: number | null;
  reported_transactions_count: number | null;
  transactions: ParsedTransaction[];
  alerts: ReviewAlertItem[];
  totals: StatementTotalsSummary;
}

export interface FirmCreatePayload {
  name: string;
  rif?: string | null;
  contact_email?: string | null;
  is_active?: boolean;
  admin_full_name?: string;
  admin_email?: string;
  admin_password?: string;
}

export interface FirmUpdatePayload {
  name?: string;
  rif?: string | null;
  contact_email?: string | null;
  is_active?: boolean;
}

export interface FirmResponse {
  id: string;
  name: string;
  rif: string | null;
  contact_email: string | null;
  is_active: boolean;
  created_at: string | null;
}

export interface UserProfileCreatePayload {
  email: string;
  password: string;
  full_name?: string | null;
  role: 'superadmin' | 'accounting_firm';
  firm_id?: string | null;
}

export interface UserProfileUpdatePayload {
  email?: string;
  password?: string;
  full_name?: string | null;
  role?: 'superadmin' | 'accounting_firm';
  firm_id?: string | null;
}

export interface UserProfileResponse {
  id: string;
  email: string | null;
  full_name: string | null;
  role: UserRole;
  firm_id: string | null;
  company_id: string | null;
  created_at: string | null;
}

export interface CompanyCreatePayload {
  business_name: string;
  rif: string;
  default_bank?: string;
  account_mask?: string | null;
  is_active?: boolean;
  firm_id?: string | null;
}

export interface CompanyUpdatePayload {
  business_name?: string;
  rif?: string;
  default_bank?: string;
  account_mask?: string | null;
  is_active?: boolean;
}

export interface CompanyResponse {
  id: string;
  firm_id: string;
  business_name: string;
  rif: string;
  default_bank: string;
  account_mask: string | null;
  is_active: boolean;
  created_at: string | null;
}

export interface GeneratedStatementResponse {
  id: string;
  firm_id: string;
  company_id: string;
  bank_code: string;
  bank_name: string | null;
  sudeban_code: string | null;
  account_number?: string | null;
  period_label: string;
  original_pdf_filename: string;
  pdf_storage_path: string;
  excel_storage_path: string;
  transactions_count: number;
  unclassified_rows_count: number;
  unclassified_rows_detail: ReviewAlertItem[];
  totals_summary: StatementTotalsSummary;
  created_by: string | null;
  created_at: string | null;
  excel_download_url: string | null;
  pdf_download_url: string | null;
}

export interface StatementDownloadResponse {
  statement_id: string;
  file_type: 'xlsx' | 'pdf';
  filename: string;
  storage_path: string;
  signed_url: string;
  expires_in: number;
}

export interface ConciliacionFiscalRowSpec {
  excelRow: number;
  code: string;
  label: string;
  kind: 'detail' | 'subtotal' | 'total';
  getValue: (totals: StatementTotalsSummary) => number;
}

export interface ConciliacionFiscalRow {
  excelRow: number;
  code: string;
  label: string;
  kind: 'detail' | 'subtotal' | 'total';
  amount: number;
}
