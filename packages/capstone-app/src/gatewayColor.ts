/** Stable, high-contrast color tokens for registered data gateway instances. */

export type GatewayColorToken = {
  dot: string
  bg: string
  border: string
  text: string
}

const KNOWN_GATEWAY_COLORS: Record<string, GatewayColorToken> = {
  // High perceptual separation at 7px on both dark rail and light panels:
  // Emerald green vs vivid orange vs violet.
  'local-integration': { dot: '#10b981', bg: '#e6f7f1', border: '#9fe2ca', text: '#047857' },
  'dky3-trial': { dot: '#f97316', bg: '#fff1e6', border: '#fdba8c', text: '#c2410c' },
  'remote-integration': { dot: '#a855f7', bg: '#f4ebff', border: '#d8b4fe', text: '#7e22ce' },
}

const FALLBACK_PALETTE: readonly GatewayColorToken[] = [
  { dot: '#3b82f6', bg: '#eaf2ff', border: '#b3d1fe', text: '#1d4ed8' },
  { dot: '#ec4899', bg: '#fce8f3', border: '#f7b8da', text: '#be185d' },
  { dot: '#eab308', bg: '#fef9e3', border: '#f9e18b', text: '#a16207' },
  { dot: '#06b6d4', bg: '#e6f9fc', border: '#9ee8f5', text: '#0e7490' },
  { dot: '#ef4444', bg: '#feeceb', border: '#fbb6b2', text: '#b91c1c' },
]

function stableHash(key: string): number {
  let hash = 2166136261
  for (let i = 0; i < key.length; i++) {
    hash ^= key.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return hash >>> 0
}

export function gatewayColorToken(idOrKey?: string | null): GatewayColorToken | undefined {
  const key = idOrKey?.trim()
  if (!key) return undefined
  if (Object.hasOwn(KNOWN_GATEWAY_COLORS, key)) return KNOWN_GATEWAY_COLORS[key]
  return FALLBACK_PALETTE[stableHash(key) % FALLBACK_PALETTE.length]
}
