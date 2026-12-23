/** Stable, high-contrast color tokens for registered data gateway instances. */

export type GatewayColorToken = {
  dot: string
  bg: string
  border: string
  text: string
}

const KNOWN_GATEWAY_COLORS: Record<string, GatewayColorToken> = {
  'local-integration': { dot: '#0f766e', bg: '#e6f4f1', border: '#b2ddd4', text: '#0f5e58' },
  'dky3-trial': { dot: '#2563eb', bg: '#eaf1ff', border: '#bfd5fe', text: '#1d4ed8' },
  'remote-integration': { dot: '#d97706', bg: '#fef3e2', border: '#f7d6a1', text: '#a15407' },
}

const FALLBACK_PALETTE: readonly GatewayColorToken[] = [
  { dot: '#7c3aed', bg: '#f1ebfe', border: '#d6c4fb', text: '#5b21b6' },
  { dot: '#db2777', bg: '#fce8f3', border: '#f7bddc', text: '#9d174d' },
  { dot: '#0284c7', bg: '#e6f4fc', border: '#b3ddf5', text: '#075985' },
  { dot: '#c2410c', bg: '#fdeee7', border: '#f6c7b2', text: '#9a3412' },
  { dot: '#4f46e5', bg: '#ecebfe', border: '#c7c4fb', text: '#3730a3' },
  { dot: '#059669', bg: '#e6f6ef', border: '#b0e3cd', text: '#065f46' },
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
