import {
  SUDEBAN_BANKS,
  type ConciliacionFiscalRow,
  type ConciliacionFiscalRowSpec,
  type StatementTotalsSummary,
  type SudebanBank,
  type ThemeMode,
} from '../types/domain';

export { SUDEBAN_BANKS };

const THEME_META_COLORS: Record<ThemeMode, string> = {
  light: '#f8f7f4',
  dark: '#111110',
};

function addDotThousands(integerDigits: string): string {
  return integerDigits.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

export function formatBs(amount: number): string {
  if (!Number.isFinite(amount)) {
    return '0,00';
  }
  const roundedAbs = Math.round(Math.abs(amount) * 100) / 100;
  if (roundedAbs === 0) {
    return '0,00';
  }
  const [intPart, decPart] = roundedAbs.toFixed(2).split('.');
  const formatted = `${addDotThousands(intPart)},${decPart}`;
  return amount < 0 ? `-${formatted}` : formatted;
}

export function formatSignedBs(
  amount: number,
  polarity: 'NC' | 'ND' | 'neutral' = 'neutral',
): string {
  const safeAmount = Number.isFinite(amount) ? amount : 0;
  const roundedAbs = Math.round(Math.abs(safeAmount) * 100) / 100;
  if (roundedAbs === 0) {
    return '0,00 Bs';
  }
  const formattedAbs = formatBs(roundedAbs);
  if (polarity === 'NC') {
    return `+${formattedAbs} Bs`;
  }
  if (polarity === 'ND') {
    return `-${formattedAbs} Bs`;
  }
  return safeAmount < 0 ? `-${formattedAbs} Bs` : `${formattedAbs} Bs`;
}

export function formatIntegerVE(count: number): string {
  if (!Number.isFinite(count)) {
    return '0';
  }
  const truncated = Math.trunc(count);
  if (truncated === 0) {
    return '0';
  }
  const sign = truncated < 0 ? '-' : '';
  return `${sign}${addDotThousands(Math.abs(truncated).toString())}`;
}

export function formatDateVE(isoDate: string | null | undefined): string {
  if (!isoDate) {
    return '-';
  }
  const trimmed = isoDate.trim();
  if (!trimmed) {
    return '-';
  }
  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})/.exec(trimmed);
  if (isoMatch) {
    const [, year, month, day] = isoMatch;
    return `${day}/${month}/${year}`;
  }
  return trimmed;
}

export const CONCILIACION_FISCAL_SPECS: readonly ConciliacionFiscalRowSpec[] = [
  {
    excelRow: 41,
    code: 'COMISION_PM_OTROS',
    label: 'Comision Pago Movil Otros Bancos',
    kind: 'detail',
    getValue: (t) => t.comision_pm_otros ?? 0,
  },
  {
    excelRow: 42,
    code: 'COMISION_PM_BDV',
    label: 'Comision Pago Movil Mismo Banco',
    kind: 'detail',
    getValue: (t) => t.comision_pm_bdv ?? 0,
  },
  {
    excelRow: 43,
    code: 'COMISION_TRANSF',
    label: 'Comision Transferencias',
    kind: 'detail',
    getValue: (t) => t.comision_transf ?? 0,
  },
  {
    excelRow: 44,
    code: 'COMISION_POS',
    label: 'Comision Uso / Mantenimiento POS',
    kind: 'detail',
    getValue: (t) => t.comision_pos ?? 0,
  },
  {
    excelRow: 45,
    code: 'COMISION_OTRA',
    label: 'Otras Comisiones Bancarias',
    kind: 'detail',
    getValue: (t) => t.comision_otra ?? 0,
  },
  {
    excelRow: 46,
    code: 'SUBTOTAL_COMISIONES',
    label: 'Subtotal Comisiones Bancarias',
    kind: 'subtotal',
    getValue: (t) => t.subtotal_comisiones_bancarias ?? 0,
  },
  {
    excelRow: 47,
    code: 'MTO_CTA',
    label: 'Mantenimiento de Cuenta',
    kind: 'detail',
    getValue: (t) => t.mto_cta ?? 0,
  },
  {
    excelRow: 48,
    code: 'IGTF_IMPUESTO',
    label: 'IGTF (Impuesto Grandes Transacciones 3%)',
    kind: 'detail',
    getValue: (t) => t.igtf_impuesto ?? 0,
  },
  {
    excelRow: 49,
    code: 'RET_ISLR',
    label: 'Retencion ISLR POS',
    kind: 'detail',
    getValue: (t) => t.ret_islr ?? 0,
  },
  {
    excelRow: 51,
    code: 'TOTAL_GASTOS_DEDUCIBLES',
    label: 'TOTAL COMISIONES Y GASTOS BANCARIOS DEDUCIBLES DEL MES',
    kind: 'total',
    getValue: (t) => t.total_gastos_deducibles ?? 0,
  },
  {
    excelRow: 52,
    code: 'TOTAL_CARGOS_FISCALES',
    label: 'TOTAL CARGOS BANCARIOS Y FISCALES DEL MES',
    kind: 'total',
    getValue: (t) => t.total_cargos_bancarios_fiscales ?? 0,
  },
] as const;

export function buildConciliacionFiscalRows(totals: StatementTotalsSummary): ConciliacionFiscalRow[] {
  return CONCILIACION_FISCAL_SPECS.map((spec) => ({
    excelRow: spec.excelRow,
    code: spec.code,
    label: spec.label,
    kind: spec.kind,
    amount: spec.getValue(totals),
  }));
}

export function findSudebanBank(codeOrSudeban: string | null | undefined): SudebanBank | undefined {
  if (!codeOrSudeban) {
    return undefined;
  }
  const normalized = codeOrSudeban.trim().toUpperCase();
  return SUDEBAN_BANKS.find(
    (bank) => bank.code === normalized || bank.sudebanCode === normalized,
  );
}

export function syncThemeColorMeta(theme: ThemeMode): void {
  if (typeof document === 'undefined') {
    return;
  }
  document.documentElement.setAttribute('data-theme', theme);
  const targetColor = THEME_META_COLORS[theme];
  let meta = document.querySelector<HTMLMetaElement>('meta[name="theme-color"]');
  if (!meta) {
    meta = document.createElement('meta');
    meta.setAttribute('name', 'theme-color');
    document.head.appendChild(meta);
  }
  meta.setAttribute('content', targetColor);
}
