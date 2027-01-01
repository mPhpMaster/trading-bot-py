export type CurrencyCode = 'USD' | 'SAR' | 'EUR'

export const FX_RATES: Record<CurrencyCode, { rate: number; symbol: string; label: string }> = {
  USD: { rate: 1.0, symbol: '$', label: 'USD ($)' },
  SAR: { rate: 3.75, symbol: 'SAR ', label: 'SAR (ر.س)' },
  EUR: { rate: 0.92, symbol: '€', label: 'EUR (€)' },
}

export function formatMoney(
  usdValue: number,
  currency: CurrencyCode,
  options?: { signed?: boolean; decimals?: number }
): string {
  const signed = options?.signed ?? false
  const decimals = options?.decimals ?? 2
  const cfg = FX_RATES[currency] || FX_RATES.USD
  const converted = usdValue * cfg.rate
  const sign = signed
    ? converted > 0
      ? '+'
      : converted < 0
      ? '-'
      : ''
    : converted < 0
    ? '-'
    : ''
  return `${sign}${cfg.symbol}${Math.abs(converted).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`
}

export function formatPrice(usdPrice: number, currency: CurrencyCode): string {
  const cfg = FX_RATES[currency] || FX_RATES.USD
  const converted = usdPrice * cfg.rate
  const abs = Math.abs(converted)
  if (abs > 0 && abs < 10) {
    return `${cfg.symbol}${converted.toFixed(4)}`
  }
  return `${cfg.symbol}${converted.toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
}

export function formatUsdRaw(usdValue: number, signed = false): string {
  const sign = signed ? (usdValue > 0 ? '+' : usdValue < 0 ? '-' : '') : usdValue < 0 ? '-' : ''
  return `${sign}$${Math.abs(usdValue).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
}
