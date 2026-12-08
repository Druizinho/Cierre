import { CATEGORY_LABELS, type ReviewAlertItem } from '../types/domain';
import { formatBs, formatDateVE, formatSignedBs } from './formatters';

export type AlertMovementFilter = 'ALL' | 'ND' | 'NC';

const AMOUNT_TOKEN_REGEX = /^(?:([+-])(?:bs\.?)?|(?:bs\.?)([+-])?)?(?=.*\d)([\d.,]+)(?:bs\.?)?$/i;
const VE_DOT_DECIMAL_REGEX = /^\d{1,3}(?:\.\d{3})+\.\d{0,2}$/;
const US_GROUPED_AMOUNT_REGEX = /^\d{1,3}(?:,\d{3})+(?:\.\d{0,2})?$/;

export function normalizeSearchText(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function buildAlertCorpus(item: ReviewAlertItem): string {
  const categoryLabel = CATEGORY_LABELS[item.assigned_category] ?? '';
  return normalizeSearchText(
    [
      String(item.excel_row),
      item.tx_date,
      formatDateVE(item.tx_date),
      item.reference || '-',
      item.description,
      item.review_reason || '',
      item.assigned_category,
      item.assigned_category.replace(/_/g, ' '),
      categoryLabel,
      item.movement_type,
      formatSignedBs(item.amount, item.movement_type),
      'bs.',
    ].join(' '),
  );
}

function matchesAmountNumericPart(amount: number, rawNumPart: string): boolean {
  const numPart = rawNumPart.trim();
  if (!numPart) {
    return false;
  }

  const absAmount = Number.isFinite(amount) ? Math.abs(amount) : 0;
  const veFull = formatBs(absAmount);
  const plainComma = absAmount.toFixed(2).replace('.', ',');
  const plainDot = absAmount.toFixed(2);

  if (veFull.includes(numPart) || plainComma.includes(numPart) || plainDot.includes(numPart)) {
    return true;
  }

  if (VE_DOT_DECIMAL_REGEX.test(numPart)) {
    const lastDotIndex = numPart.lastIndexOf('.');
    const asCommaDecimal = `${numPart.slice(0, lastDotIndex)},${numPart.slice(lastDotIndex + 1)}`;
    if (veFull.includes(asCommaDecimal)) {
      return true;
    }
  }

  if (US_GROUPED_AMOUNT_REGEX.test(numPart)) {
    const withoutGroupingCommas = numPart.replace(/,/g, '');
    if (plainDot.includes(withoutGroupingCommas)) {
      return true;
    }
  }

  return false;
}

function matchesAlertToken(
  item: ReviewAlertItem,
  normalizedCorpus: string,
  rawToken: string,
): boolean {
  const amountMatch = AMOUNT_TOKEN_REGEX.exec(rawToken.trim());
  if (amountMatch) {
    const sign = (amountMatch[1] ?? amountMatch[2]) as '+' | '-' | undefined;
    const numPart = amountMatch[3];

    if (sign === '+' && item.movement_type !== 'NC') {
      return false;
    }
    if (sign === '-' && item.movement_type !== 'ND') {
      return false;
    }

    const amountMatches = matchesAmountNumericPart(item.amount, numPart);
    if (sign !== undefined) {
      return amountMatches;
    }

    if (amountMatches) {
      return true;
    }
  }

  const normalizedToken = normalizeSearchText(rawToken);
  return normalizedToken.length > 0 && normalizedCorpus.includes(normalizedToken);
}

export function filterReviewAlerts(
  items: readonly ReviewAlertItem[],
  query: string,
  movementFilter: AlertMovementFilter = 'ALL',
): ReviewAlertItem[] {
  const byMovement =
    movementFilter === 'ALL'
      ? items.slice()
      : items.filter((item) => item.movement_type === movementFilter);

  const trimmedQuery = query.trim();
  if (!trimmedQuery) {
    return byMovement;
  }

  const tokens = trimmedQuery.split(/\s+/);
  return byMovement.filter((item) => {
    const corpus = buildAlertCorpus(item);
    return tokens.every((token) => matchesAlertToken(item, corpus, token));
  });
}
