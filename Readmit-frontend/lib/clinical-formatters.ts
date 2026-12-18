// Shared risk-band thresholds and formatting helpers used across the care-coordination views.
// Thresholds match the backend calibrated risk bands: Critical >= 80%, High 60-79%, Moderate 30-59%, Low < 30%.

export type RiskBandTone = 'risk-critical' | 'risk-high' | 'risk-moderate' | 'risk-low'

export interface RiskBandInfo {
  pct: number
  tone: RiskBandTone
  label: 'Critical' | 'High' | 'Moderate' | 'Low'
}

export function getRiskBand(value: unknown): RiskBandInfo | null {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return null
  }
  const pct = Math.round(value * (value <= 1 ? 100 : 1))
  if (pct >= 80) return { pct, tone: 'risk-critical', label: 'Critical' }
  if (pct >= 60) return { pct, tone: 'risk-high', label: 'High' }
  if (pct >= 30) return { pct, tone: 'risk-moderate', label: 'Moderate' }
  return { pct, tone: 'risk-low', label: 'Low' }
}

export function toList<T = unknown>(value: unknown): T[] {
  if (Array.isArray(value)) return value as T[]
  if (value && typeof value === 'object' && 'items' in value) {
    const items = (value as { items?: unknown }).items
    if (Array.isArray(items)) return items as T[]
  }
  return []
}
