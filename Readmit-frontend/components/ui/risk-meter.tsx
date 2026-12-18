'use client'

import { getRiskBand } from '../../lib/clinical-formatters'

// Reusable 30-day readmission risk bar + percentage + tier badge.
// Keeps risk-band colors and thresholds consistent between Patient Directory, Weekly Call List, and AI Priority Queue.
export function RiskMeterBar({ value }: { value: unknown }) {
  const band = getRiskBand(value)
  if (!band) {
    return (
      <div className="risk-meter">
        <div className="risk-track">
          <span style={{ width: '3%' }} />
        </div>
        <b className="tabular">—</b>
      </div>
    )
  }

  return (
    <div className="risk-meter">
      <div className="risk-track">
        <span className={band.tone} style={{ width: `${Math.max(band.pct, 3)}%` }} />
      </div>
      <b className={`tabular ${band.tone}`}>{band.pct}%</b>
      <span className={`risk-band-label ${band.tone}`}>{band.label}</span>
    </div>
  )
}
