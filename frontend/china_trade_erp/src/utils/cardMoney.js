export function formatCardMoney(value, currency = 'CNY', locale = 'ru') {
  if (value === null || value === undefined || value === '') return '—';
  const amount = Number(value);
  if (!Number.isFinite(amount)) return '—';
  return new Intl.NumberFormat(locale || 'ru', {style:'currency',currency,currencyDisplay:'narrowSymbol',maximumFractionDigits:2}).format(amount);
}
