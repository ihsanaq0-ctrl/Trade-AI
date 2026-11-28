const CRYPTO_PREFIXES = [
  'BTC', 'ETH', 'SOL', 'XRP', 'LTC', 'BNB', 'DOGE', 'ADA',
  'AVAX', 'DOT', 'MATIC', 'LINK', 'XLM', 'XMR', 'XTZ', 'UNI', 'SHIB', 'TON',
]

const COMMODITY_PREFIXES = [
  'XAU', 'XAG', 'XPT', 'XPD', 'GOLD', 'SILVER', 'USOIL', 'UKOIL', 'WTI', 'BRENT',
]

export function categorizeSymbol(rawSymbol) {
  const clean = (rawSymbol || '').replace(/[^a-zA-Z0-9]/g, '').toUpperCase()
  if (CRYPTO_PREFIXES.some(p => clean.startsWith(p))) return 'Crypto'
  if (COMMODITY_PREFIXES.some(p => clean.startsWith(p))) return 'Commodities'
  return 'Forex'
}

export function formatDisplaySymbol(rawSymbol) {
  const clean = (rawSymbol || '').toUpperCase()
  if (clean.includes('/')) return clean
  const match = clean.match(/^([A-Z]{2,6})(USDT|USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD)$/)
  if (match) return `${match[1]}/${match[2]}`
  return clean.replace(/(.{3})/, '$1/')
}
