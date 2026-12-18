'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import {
  Activity,
  AlertCircle,
  CalendarDays,
  Check,
  ChevronRight,
  Clock,
  PhoneCall,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react'
import { PatientContactCard } from './patient-contact-card'
import { BookAppointmentModal } from './appointments-view'

type PriorityCategory = 'CALL_FIRST' | 'CALL_NEXT' | 'CALL_LATER'

type AiPriorityItem = {
  patient_id: string
  patient_name?: string | null
  disease_type?: string | null
  discharge_date: string
  days_since_discharge: number
  probability: number
  risk_category: string
  prediction_date?: string | null
  priority_rank: number
  priority_score: number
  priority_category: PriorityCategory
  recommended_action: string
  priority_reasons: string[]
  contributing_factors: string[]
  last_contact_date?: string | null
  followup_status: string
  unsuccessful_attempts: number
  next_followup_date?: string | null
  scheduled_call_date?: string | null
  call_schedule_label?: string | null
  call_window?: string
  assigned_staff?: string | null
  primary_phone?: string | null
  alternate_phone?: string | null
  email?: string | null
  clinical_urgency_note: string
}

type QueueResponse = {
  total_eligible: number
  call_first_count: number
  call_next_count: number
  call_later_count: number
  overdue_count: number
  week1_count?: number
  week2_count?: number
  week3_plus_count?: number
  weekly_capacity?: number
  items: AiPriorityItem[]
  policy_notice: string
  clinical_safety_notice: string
}

type DetailResponse = {
  item: AiPriorityItem
  shap_factors: any[]
  contact_details: Record<string, any>
  intervention_history: any[]
  followup_tasks: any[]
  model_vs_clinical_notice: string
}

function RiskBadgeAndBar({ value }: { value: number }) {
  const pct = Math.round(value * (value <= 1 ? 100 : 1))
  const tone = pct >= 80 ? 'risk-critical' : pct >= 60 ? 'risk-high' : pct >= 30 ? 'risk-moderate' : 'risk-low'
  const label = pct >= 80 ? 'Critical' : pct >= 60 ? 'High' : pct >= 30 ? 'Moderate' : 'Low'
  return (
    <div className="risk-meter">
      <div className="risk-track">
        <span className={tone} style={{ width: `${Math.max(pct, 3)}%` }} />
      </div>
      <b className={`tabular ${tone}`}>{pct}%</b>
      <span className={`risk-band-label ${tone}`}>{label}</span>
    </div>
  )
}

function PriorityPill({ category, action }: { category: PriorityCategory; action: string }) {
  const styleMap: Record<PriorityCategory, { bg: string; color: string; border: string }> = {
    CALL_FIRST: { bg: '#fee2e2', color: '#b91c1c', border: '#fecaca' },
    CALL_NEXT: { bg: '#fef3c7', color: '#b45309', border: '#fde68a' },
    CALL_LATER: { bg: '#dcfce7', color: '#15803d', border: '#bbf7d0' },
  }
  const s = styleMap[category]
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '5px',
        padding: '3px 9px',
        borderRadius: '9999px',
        fontSize: '11px',
        fontWeight: 700,
        background: s.bg,
        color: s.color,
        border: `1px solid ${s.border}`,
        whiteSpace: 'nowrap',
      }}
    >
      {category.replace('_', ' ')} · {action}
    </span>
  )
}

export function AiPrioritizationView({
  api,
  onToast,
}: {
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  onToast: (msg: string) => void
}) {
  const [section, setSection] = useState<'overview' | 'analysis' | 'priority' | 'history' | 'tracking'>('priority')
  const [priorityFilter, setPriorityFilter] = useState('')
  const [riskFilter, setRiskFilter] = useState('')
  const [windowFilter, setWindowFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [dischargeFrom, setDischargeFrom] = useState('')
  const [dischargeTo, setDischargeTo] = useState('')
  const [search, setSearch] = useState('')
  const [data, setData] = useState<QueueResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [selectedPid, setSelectedPid] = useState<string | null>(null)
  const [detail, setDetail] = useState<DetailResponse | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [contactBusy, setContactBusy] = useState(false)
  const [bookPid, setBookPid] = useState<string | null>(null)

  const loadQueue = useCallback(async () => {
    setLoading(true)
    setError('')
    const params = new URLSearchParams()
    if (priorityFilter) params.set('priority_category', priorityFilter)
    if (riskFilter) params.set('risk_category', riskFilter)
    if (windowFilter) params.set('call_window', windowFilter)
    if (statusFilter) params.set('followup_status', statusFilter)
    if (dischargeFrom) params.set('discharge_from', dischargeFrom)
    if (dischargeTo) params.set('discharge_to', dischargeTo)
    if (search.trim()) params.set('search', search.trim())
    const qs = params.toString()
    try {
      const res = await api<QueueResponse>(`/api/prioritization/ai-queue${qs ? `?${qs}` : ''}`)
      setData(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load AI prioritization queue.')
    } finally {
      setLoading(false)
    }
  }, [api, priorityFilter, riskFilter, windowFilter, statusFilter, dischargeFrom, dischargeTo, search])

  useEffect(() => {
    void loadQueue()
  }, [loadQueue])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const pid = new URLSearchParams(window.location.search).get('patient')
    if (pid) {
      void openPatientDetail(pid)
    }
  }, [])

  async function openPatientDetail(pid: string) {
    setSelectedPid(pid)
    setDetail(null)
    setDetailLoading(true)
    try {
      const res = await api<DetailResponse>(`/api/prioritization/ai-queue/${encodeURIComponent(pid)}`)
      setDetail(res)
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not load priority explanation.')
    } finally {
      setDetailLoading(false)
    }
  }

  async function submitContactAttempt(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!selectedPid) return
    setContactBusy(true)
    const f = new FormData(e.currentTarget)
    const outcome = String(f.get('outcome') || 'reached')
    const notes = String(f.get('notes') || '').trim()
    const nextDate = String(f.get('next_followup_date') || '').trim()
    try {
      await api(`/api/prioritization/ai-queue/${encodeURIComponent(selectedPid)}/contact`, {
        method: 'POST',
        body: JSON.stringify({
          outcome,
          ...(notes ? { notes } : {}),
          ...(nextDate ? { next_followup_date: nextDate } : {}),
        }),
      })
      onToast('Contact attempt recorded and queue updated.')
      e.currentTarget.reset()
      await Promise.all([loadQueue(), openPatientDetail(selectedPid)])
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to record contact attempt.')
    } finally {
      setContactBusy(false)
    }
  }

  const items = data?.items || []
  const trackingItems = items.filter((i) => i.followup_status !== 'pending' || i.last_contact_date || i.next_followup_date)

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">AI CARE ORCHESTRATION</div>
          <h1>AI Patient Risk Prediction &amp; Prioritization</h1>
          <p>
            Decide whom to call FIRST, NEXT, or LATER using calibrated 30-day readmission risk,
            discharge recency, overdue follow-ups, and prior contact attempts.
          </p>
        </div>
        <div className="heading-action">
          <button type="button" className="secondary-button" onClick={() => void loadQueue()} disabled={loading}>
            <RefreshCw size={15} /> Refresh queue
          </button>
        </div>
      </div>

      <div className="notice-callout">
        <ShieldCheck />
        <span>
          <b>Clinical safety:</b> {data?.clinical_safety_notice || 'Model predictions support care-team outreach prioritization only. Acute emergencies must follow clinical escalation protocols.'}
        </span>
      </div>

      {error && (
        <div className="error-banner" role="alert">
          <AlertCircle />
          <span>{error}</span>
          <button type="button" onClick={() => void loadQueue()}>Try again</button>
        </div>
      )}

      <div className="tab-list" role="tablist">
        {[
          ['overview', '1. Overview'],
          ['analysis', '2. Patient Risk Analysis'],
          ['priority', '3. Smart Call Priority'],
          ['history', '4. Patient History'],
          ['tracking', '5. Follow-up Tracking'],
        ].map(([k, label]) => (
          <button
            key={k}
            role="tab"
            aria-selected={section === k}
            className={section === k ? 'tab-active' : ''}
            onClick={() => setSection(k as any)}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="metric-grid four-metrics" style={{ marginBottom: '18px' }}>
        <article className="metric-card">
          <div className="metric-top"><span>Week 1 (Within 1 wk)</span><span className="metric-icon" style={{ background: '#fee2e2', color: '#dc2626', borderColor: '#fecaca' }}><PhoneCall /></span></div>
          <div className="metric-value tabular">{data?.week1_count ?? '—'} / {data?.weekly_capacity ?? 50}</div>
          <div className="metric-bottom"><span>2 Nurses + 1 Pharmacist cap ({data?.call_first_count ?? 0} Call First)</span></div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Week 2 (Within 2 wks)</span><span className="metric-icon amber"><Clock /></span></div>
          <div className="metric-value tabular">{data?.week2_count ?? '—'} / {data?.weekly_capacity ?? 50}</div>
          <div className="metric-bottom"><span>Next 50 outreach capacity ({data?.call_next_count ?? 0} Call Next)</span></div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Week 3+ / Routine</span><span className="metric-icon green"><Check /></span></div>
          <div className="metric-value tabular">{data?.week3_plus_count ?? '—'}</div>
          <div className="metric-bottom"><span>{data?.call_later_count ?? 0} Call Later · {data?.overdue_count ?? 0} overdue</span></div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Total Eligible Cohort</span><span className="metric-icon blue"><Sparkles /></span></div>
          <div className="metric-value tabular">{data?.total_eligible ?? '—'}</div>
          <div className="metric-bottom"><span>Hospital + H3 patients ranked by risk</span></div>
        </article>
      </div>

      {(section === 'overview' || section === 'priority' || section === 'analysis') && (
        <section className="surface-card full-card">
          <div className="list-toolbar">
            <div>
              <h2>
                {section === 'analysis' ? 'Patient Risk Analysis' : 'Smart Call Priority Queue'}{' '}
                <span className="count-badge">{items.length}</span>
              </h2>
              <p>{data?.policy_notice || 'Click any patient to inspect SHAP explanations, contact details, and log a call.'}</p>
            </div>
            <div className="filter-controls">
              <label className="search-box">
                <Search />
                <input
                  placeholder="Search patient name, ID, condition…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </label>
              <select className="filter-select" value={priorityFilter} onChange={(e) => setPriorityFilter(e.target.value)}>
                <option value="">All priorities</option>
                <option value="CALL_FIRST">CALL FIRST</option>
                <option value="CALL_NEXT">CALL NEXT</option>
                <option value="CALL_LATER">CALL LATER</option>
              </select>
              <select className="filter-select" value={windowFilter} onChange={(e) => setWindowFilter(e.target.value)}>
                <option value="">All call windows</option>
                <option value="Week 1">Week 1 (Within 1 week · Max 50)</option>
                <option value="Week 2">Week 2 (Within 2 weeks · Max 50)</option>
                <option value="Week 3+">Week 3+ / Scheduled</option>
                <option value="Routine">Routine / Completed</option>
              </select>
              <select className="filter-select" value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)}>
                <option value="">All risk bands</option>
                <option value="critical">Critical (≥ 80%)</option>
                <option value="high">High (60–79%)</option>
                <option value="moderate">Moderate (30–59%)</option>
                <option value="low">Low (&lt; 30%)</option>
              </select>
              <select className="filter-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="">All follow-up statuses</option>
                <option value="pending">Pending</option>
                <option value="overdue">Overdue</option>
                <option value="no_answer">No answer</option>
                <option value="voicemail">Voicemail</option>
                <option value="callback_requested">Callback requested</option>
                <option value="completed">Completed</option>
              </select>
              <input
                type="date"
                aria-label="Discharge from"
                className="filter-select"
                value={dischargeFrom}
                onChange={(e) => setDischargeFrom(e.target.value)}
              />
              <input
                type="date"
                aria-label="Discharge to"
                className="filter-select"
                value={dischargeTo}
                onChange={(e) => setDischargeTo(e.target.value)}
              />
            </div>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Priority</th>
                  <th>Patient</th>
                  <th>30-day Risk</th>
                  <th>Recommended Action</th>
                  <th>Key Contributing Factors</th>
                  <th>Discharged</th>
                  <th>Call Window &amp; Staff</th>
                  <th>Scheduled Date</th>
                  <th>Follow-up Status</th>
                  <th>Quick Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <tr key={row.patient_id} className="clickable-row" onClick={() => void openPatientDetail(row.patient_id)}>
                    <td><span className="rank-pill">{row.priority_rank}</span></td>
                    <td>
                      <Link
                        className="patient-link"
                        href={`/patients/${encodeURIComponent(row.patient_id)}`}
                        onClick={(e) => e.stopPropagation()}
                      >
                        {row.patient_name || row.patient_id}
                      </Link>
                      <small className="table-sub">
                        {row.patient_id}{row.disease_type ? ` · ${row.disease_type}` : ''}
                      </small>
                    </td>
                    <td><RiskBadgeAndBar value={row.probability} /></td>
                    <td><PriorityPill category={row.priority_category} action={row.recommended_action} /></td>
                    <td style={{ maxWidth: '240px', whiteSpace: 'normal', fontSize: '12px' }}>
                      {row.contributing_factors.slice(0, 2).join(' · ') || row.priority_reasons[0] || '—'}
                    </td>
                    <td>
                      {row.discharge_date || '—'}
                      <small className="table-sub">{row.days_since_discharge}d ago</small>
                    </td>
                    <td>
                      <b>{row.call_window || 'Week 1 (Within 1 week)'}</b>
                      {row.assigned_staff && <small className="table-sub">{row.assigned_staff}</small>}
                    </td>
                    <td>
                      <b>{row.scheduled_call_date || row.next_followup_date || '—'}</b>
                      {row.call_schedule_label && <small className="table-sub">{row.call_schedule_label}</small>}
                    </td>
                    <td>
                      <span className={`status-pill status-${row.followup_status === 'completed' ? 'completed' : row.followup_status === 'overdue' ? 'high' : 'pending'}`}>
                        {row.followup_status.replace('_', ' ')}
                      </span>
                      {row.last_contact_date && <small className="table-sub">Last: {row.last_contact_date}</small>}
                    </td>
                    <td>
                      <div className="admin-row-actions" onClick={(e) => e.stopPropagation()}>
                        <button type="button" className="small-action" onClick={() => void openPatientDetail(row.patient_id)}>
                          Explain &amp; Call <ChevronRight size={13} />
                        </button>
                        <button type="button" className="small-action" onClick={() => setBookPid(row.patient_id)}>
                          <CalendarDays size={13} /> Book
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!loading && !items.length && (
              <div className="empty-state">
                <b>No patients match the selected filters</b>
                <p>Adjust priority, risk band, discharge date, or follow-up status filters.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {section === 'history' && (
        <section className="surface-card full-card">
          <div className="list-toolbar">
            <div>
              <h2>Patient History Directory <span className="count-badge">{items.length}</span></h2>
              <p>Open any patient&apos;s full Patient 360° profile for complete visit statistics, medical history, and chronological timeline.</p>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Patient</th>
                  <th>Condition</th>
                  <th>Latest Risk</th>
                  <th>Priority</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => (
                  <tr key={row.patient_id}>
                    <td>
                      <b>{row.patient_name || row.patient_id}</b>
                      <small className="table-sub">{row.patient_id}</small>
                    </td>
                    <td>{row.disease_type || '—'}</td>
                    <td><RiskBadgeAndBar value={row.probability} /></td>
                    <td><PriorityPill category={row.priority_category} action={row.recommended_action} /></td>
                    <td>
                      <Link className="small-action" href={`/patients/${encodeURIComponent(row.patient_id)}`}>
                        Open Patient 360° &amp; History
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {section === 'tracking' && (
        <section className="surface-card full-card">
          <div className="list-toolbar">
            <div>
              <h2>Follow-up Tracking <span className="count-badge">{trackingItems.length}</span></h2>
              <p>Patients with recorded outreach attempts, callbacks, or scheduled next follow-up dates.</p>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Patient</th>
                  <th>Follow-up Status</th>
                  <th>Unsuccessful Attempts</th>
                  <th>Last Contact</th>
                  <th>Next Follow-up</th>
                  <th>Priority</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {trackingItems.map((row) => (
                  <tr key={row.patient_id}>
                    <td><b>{row.patient_name || row.patient_id}</b><small className="table-sub">{row.patient_id}</small></td>
                    <td><span className="status-pill status-pending">{row.followup_status.replace('_', ' ')}</span></td>
                    <td>{row.unsuccessful_attempts}</td>
                    <td>{row.last_contact_date || '—'}</td>
                    <td>{row.next_followup_date || '—'}</td>
                    <td><PriorityPill category={row.priority_category} action={row.recommended_action} /></td>
                    <td>
                      <button type="button" className="small-action" onClick={() => void openPatientDetail(row.patient_id)}>
                        Update Call
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!trackingItems.length && (
              <div className="empty-state">
                <b>No follow-up tracking entries yet</b>
                <p>Record a contact attempt from Smart Call Priority to track outcomes here.</p>
              </div>
            )}
          </div>
        </section>
      )}

      {selectedPid && (
        <div className="drawer-overlay" onClick={() => setSelectedPid(null)}>
          <aside className="patient-drawer" onClick={(e) => e.stopPropagation()} style={{ maxWidth: '640px' }}>
            <div className="drawer-head">
              <div>
                <div className="eyebrow">WHY THIS PATIENT IS PRIORITIZED</div>
                <h2>{detail?.item.patient_name || selectedPid}</h2>
                <p>Patient ID: <code>{selectedPid}</code></p>
              </div>
              <button type="button" className="icon-button" aria-label="Close" onClick={() => setSelectedPid(null)}>
                <X />
              </button>
            </div>

            {detailLoading && <p style={{ color: 'var(--muted)' }}>Loading SHAP explanations and contact history…</p>}

            {detail && (
              <>
                <div className="drawer-risk">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                    <RiskBadgeAndBar value={detail.item.probability} />
                    <PriorityPill category={detail.item.priority_category} action={detail.item.recommended_action} />
                  </div>
                  <p style={{ marginTop: '8px', fontSize: '12px' }}>{detail.model_vs_clinical_notice}</p>
                </div>

                <div className="drawer-section">
                  <h3>Operational &amp; Clinical Policy Reasons</h3>
                  <ul style={{ margin: '6px 0 0', paddingLeft: '18px', fontSize: '13px', lineHeight: 1.7 }}>
                    {detail.item.priority_reasons.map((r, i) => <li key={i}>{r}</li>)}
                  </ul>
                </div>

                <div className="drawer-section">
                  <h3>SHAP Model Contributing Factors</h3>
                  {detail.shap_factors.length ? (
                    detail.shap_factors.slice(0, 6).map((f: any, idx: number) => {
                      const val = Number(f.average_log_odds_contribution ?? f.contribution ?? f.value ?? 0)
                      return (
                        <div className="feature-row" key={f.feature || idx}>
                          <span>{String(f.feature || f.name || 'Feature').replaceAll('_', ' ')}</span>
                          <div className="feature-track">
                            <i className={val < 0 ? 'negative' : ''} style={{ width: `${Math.min(Math.abs(val) * 100, 100)}%` }} />
                          </div>
                          <b>{val > 0 ? '+' : ''}{val.toFixed(2)}</b>
                        </div>
                      )
                    })
                  ) : (
                    <p className="inline-empty">No SHAP feature breakdown returned for this profile.</p>
                  )}
                </div>

                <PatientContactCard
                  patientId={selectedPid}
                  api={api}
                  onToast={onToast}
                  sourceModule="ai_prioritization"
                />

                <div className="drawer-section" style={{ marginTop: '16px' }}>
                  <h3>Record Contact Attempt &amp; Update Queue</h3>
                  <form className="stack-form" onSubmit={submitContactAttempt}>
                    <label>
                      Call Outcome
                      <select name="outcome" required defaultValue="reached">
                        <option value="reached">Reached — spoke with patient/caregiver</option>
                        <option value="appointment_booked">Appointment booked</option>
                        <option value="callback_requested">Callback requested</option>
                        <option value="no_answer">No answer (keeps in queue)</option>
                        <option value="voicemail">Voicemail left (keeps in queue)</option>
                        <option value="escalated">Escalated to clinician</option>
                        <option value="declined">Patient declined follow-up</option>
                      </select>
                    </label>
                    <label>
                      Next Follow-up Date (optional)
                      <input name="next_followup_date" type="date" />
                    </label>
                    <label>
                      Notes
                      <textarea name="notes" rows={2} maxLength={500} placeholder="Record brief outreach outcome…" />
                    </label>
                    <button type="submit" className="primary-button" disabled={contactBusy}>
                      <Activity size={15} /> {contactBusy ? 'Saving…' : 'Save Contact Attempt'}
                    </button>
                  </form>
                </div>

                <div className="drawer-section">
                  <h3>Previous Contact &amp; Intervention History ({detail.intervention_history.length})</h3>
                  {detail.intervention_history.length ? (
                    detail.intervention_history.slice(0, 8).map((iv: any, idx: number) => (
                      <div className="history-item" key={iv.id || idx}>
                        <span className="history-dot" />
                        <div>
                          <b>{String(iv.intervention_type || 'Outreach').replaceAll('_', ' ')}</b>{' '}
                          <span className="status-pill status-pending">{iv.outcome || iv.status}</span>
                          <p>{iv.notes || 'No notes'}</p>
                          <small>{iv.last_contact_date || String(iv.created_at || '').slice(0, 10)}</small>
                        </div>
                      </div>
                    ))
                  ) : (
                    <p className="inline-empty">No prior contact attempts recorded.</p>
                  )}
                </div>
              </>
            )}
          </aside>
        </div>
      )}

      {bookPid && (
        <BookAppointmentModal
          patientId={bookPid}
          defaultType="follow_up"
          sourceModule="ai_prioritization"
          api={api}
          onClose={() => setBookPid(null)}
          onToast={onToast}
        />
      )}
    </>
  )
}
