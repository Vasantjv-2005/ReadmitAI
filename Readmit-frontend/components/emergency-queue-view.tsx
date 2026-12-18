'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import {
  Activity,
  AlertCircle,
  Check,
  ChevronRight,
  Clock,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  UserPlus,
  X,
} from 'lucide-react'

type Role = 'admin' | 'clinician' | 'care_team' | 'nurse' | 'pharmacist' | 'patient'

type EmergencyCase = {
  case_id: string
  patient_id: string
  patient_name?: string | null
  reported_reason: string
  reported_at: string
  reported_by: string
  reporter_name?: string | null
  reporter_phone?: string | null
  reporter_relation?: string | null
  triage_status: string
  clinical_priority?: 'critical' | 'urgent' | 'priority' | 'routine_assessment' | null
  assessment_notes?: string | null
  required_action?: string | null
  assessed_by_name?: string | null
  assessed_at?: string | null
  assigned_to?: string | null
  assigned_to_name?: string | null
  assigned_to_role?: string | null
  assigned_department?: string | null
  assigned_at?: string | null
  status: string
  status_history: any[]
  escalation_history: any[]
  actions_taken: any[]
  resolution?: any | null
  created_at: string
}

type DashboardStats = {
  total_emergency_cases: number
  awaiting_clinical_assessment: number
  critical_cases: number
  urgent_cases: number
  in_progress_cases: number
  resolved_cases: number
  weekly_routine_selected: number
  weekly_routine_capacity: number
  weekly_routine_full: boolean
  emergency_queue_active: number
}

type StaffWorkload = {
  staff_id: string
  name: string
  role: string
  email: string
  active_emergency_cases: number
}

function PriorityBadge({ priority }: { priority?: string | null }) {
  if (!priority) {
    return <span className="status-pill status-pending">Unassessed</span>
  }
  const map: Record<string, { bg: string; color: string; border: string; label: string }> = {
    critical: { bg: '#991b1b', color: '#ffffff', border: '#7f1d1d', label: 'Critical' },
    urgent: { bg: '#fee2e2', color: '#b91c1c', border: '#fecaca', label: 'Urgent' },
    priority: { bg: '#fef3c7', color: '#b45309', border: '#fde68a', label: 'Priority' },
    routine_assessment: { bg: '#dcfce7', color: '#15803d', border: '#bbf7d0', label: 'Routine Assessment' },
  }
  const s = map[priority] || map.priority
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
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
      {s.label}
    </span>
  )
}

// Emergency overflow queue: intentionally independent from the Weekly Top-50 routine cap
// so acute cases are never rejected due to weekly outreach capacity.
export function EmergencyQueueView({
  api,
  role,
  onToast,
  onNotificationsChanged,
}: {
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  role: Role
  onToast: (msg: string) => void
  onNotificationsChanged?: () => void
}) {
  const [section, setSection] = useState<'all' | 'critical' | 'awaiting' | 'assigned' | 'in_progress' | 'resolved'>('all')
  const [cases, setCases] = useState<EmergencyCase[]>([])
  const [stats, setStats] = useState<DashboardStats | null>(null)
  const [workload, setWorkload] = useState<StaffWorkload[]>([])
  const [patients, setPatients] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const [search, setSearch] = useState('')
  const [priorityFilter, setPriorityFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [deptFilter, setDeptFilter] = useState('')
  const [staffFilter, setStaffFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const [showRegister, setShowRegister] = useState(false)
  const [regMode, setRegMode] = useState<'existing' | 'new'>('existing')
  const [regIdemKey, setRegIdemKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [selectedCase, setSelectedCase] = useState<EmergencyCase | null>(null)

  const canAssess = ['admin', 'clinician', 'nurse'].includes(role)
  const canAssign = ['admin', 'clinician'].includes(role)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError('')
    const params = new URLSearchParams()
    if (search.trim()) params.set('search', search.trim())
    if (priorityFilter) params.set('priority', priorityFilter)
    if (statusFilter) params.set('status', statusFilter)
    if (deptFilter) params.set('department', deptFilter)
    if (staffFilter) params.set('assigned_to', staffFilter)
    if (dateFrom) params.set('date_from', dateFrom)
    if (dateTo) params.set('date_to', dateTo)
    const qs = params.toString() ? `?${params.toString()}` : ''
    try {
      const [listRes, dashRes, ptRes] = await Promise.all([
        api<EmergencyCase[]>(`/api/v1/emergencies${qs}`),
        api<DashboardStats>('/api/v1/emergencies/dashboard'),
        api<any>('/api/patients?limit=200').catch(() => ({ items: [] })),
      ])
      setCases(Array.isArray(listRes) ? listRes : [])
      setStats(dashRes)
      setPatients(Array.isArray(ptRes?.items) ? ptRes.items : [])
      if (canAssign) {
        const wl = await api<StaffWorkload[]>('/api/v1/emergencies/staff-workload').catch(() => [])
        setWorkload(Array.isArray(wl) ? wl : [])
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load emergency queue.')
    } finally {
      setLoading(false)
    }
  }, [api, search, priorityFilter, statusFilter, deptFilter, staffFilter, dateFrom, dateTo, canAssign])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  // Generate a fresh idempotency key each time the modal opens to prevent duplicate submissions on double-click
  function openRegisterModal() {
    const key = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `emg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
    setRegIdemKey(key)
    setShowRegister(true)
  }

  async function refreshSelected(caseId: string) {
    try {
      const detail = await api<EmergencyCase>(`/api/v1/emergencies/${encodeURIComponent(caseId)}`)
      setSelectedCase(detail)
    } catch {
      // ignore
    }
  }

  async function submitRegister(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setBusy(true)
    const f = new FormData(e.currentTarget)
    const allergiesRaw = String(f.get('allergies') || '').trim()
    const payload: Record<string, any> = {
      reported_reason: String(f.get('reported_reason') || '').trim(),
      reporter_name: String(f.get('reporter_name') || '').trim() || null,
      reporter_relation: String(f.get('reporter_relation') || '').trim() || null,
      idempotency_key: regIdemKey,
    }
    if (regMode === 'new') {
      payload.new_patient = {
        patient_name: String(f.get('patient_name') || '').trim(),
        disease_type: String(f.get('disease_type') || '').trim() || null,
        status: 'active',
        discharge_date: String(f.get('discharge_date') || new Date().toISOString().slice(0, 10)),
        age: Number(f.get('age') || 45),
        sex: f.get('sex') || 'female',
        payer: f.get('payer') || 'Self-pay',
        prior_admissions_12m: Number(f.get('prior_admissions_12m') || 0),
        ed_visits_12m: Number(f.get('ed_visits_12m') || 1),
        chronic_condition_count: Number(f.get('chronic_condition_count') || 0),
        length_of_stay_days: Number(f.get('length_of_stay_days') || 1),
        medication_count: Number(f.get('medication_count') || 0),
        discharge_disposition: f.get('discharge_disposition') || 'home',
        follow_up_scheduled: 0,
        primary_phone: String(f.get('primary_phone') || '').trim() || null,
        alternate_phone: String(f.get('alternate_phone') || '').trim() || null,
        email: String(f.get('email') || '').trim() || null,
        emergency_contact_name: String(f.get('emergency_contact_name') || '').trim() || null,
        emergency_contact_phone: String(f.get('emergency_contact_phone') || '').trim() || null,
        current_address: String(f.get('current_address') || '').trim() || null,
        allergies: allergiesRaw ? allergiesRaw.split(',').map((s) => s.trim()).filter(Boolean) : [],
      }
    } else {
      payload.patient_id = String(f.get('patient_id') || '').trim()
    }
    try {
      const created = await api<EmergencyCase>('/api/v1/emergencies', {
        method: 'POST',
        headers: { 'Idempotency-Key': regIdemKey },
        body: JSON.stringify(payload),
      })
      setShowRegister(false)
      onToast(
        regMode === 'new'
          ? `New patient ${created.patient_id} & emergency case ${created.case_id} saved to MongoDB.`
          : `Emergency case ${created.case_id} registered (overflow queue).`,
      )
      await loadAll()
      setSelectedCase(created)
      onNotificationsChanged?.()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Failed to register emergency case.')
    } finally {
      setBusy(false)
    }
  }

  async function submitAssessment(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!selectedCase) return
    setBusy(true)
    const f = new FormData(e.currentTarget)
    try {
      await api(`/api/v1/emergencies/${encodeURIComponent(selectedCase.case_id)}/assessment`, {
        method: 'PATCH',
        body: JSON.stringify({
          clinical_priority: f.get('clinical_priority'),
          assessment_notes: String(f.get('assessment_notes') || '').trim(),
          required_action: String(f.get('required_action') || '').trim(),
          assigned_department: String(f.get('assigned_department') || '').trim() || null,
          escalate_immediately: f.get('escalate_immediately') === '1',
        }),
      })
      onToast('Clinical assessment saved.')
      await Promise.all([loadAll(), refreshSelected(selectedCase.case_id)])
      onNotificationsChanged?.()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Assessment failed.')
    } finally {
      setBusy(false)
    }
  }

  async function submitAssignment(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!selectedCase) return
    setBusy(true)
    const f = new FormData(e.currentTarget)
    try {
      await api(`/api/v1/emergencies/${encodeURIComponent(selectedCase.case_id)}/assign`, {
        method: 'PATCH',
        body: JSON.stringify({
          assigned_to: String(f.get('assigned_to') || '').trim() || null,
          assigned_department: String(f.get('assigned_department') || '').trim() || null,
          notes: String(f.get('notes') || '').trim() || null,
        }),
      })
      onToast('Staff assignment updated.')
      await Promise.all([loadAll(), refreshSelected(selectedCase.case_id)])
      onNotificationsChanged?.()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Assignment failed.')
    } finally {
      setBusy(false)
    }
  }

  async function submitEscalate(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!selectedCase) return
    setBusy(true)
    const f = new FormData(e.currentTarget)
    try {
      await api(`/api/v1/emergencies/${encodeURIComponent(selectedCase.case_id)}/escalate`, {
        method: 'POST',
        body: JSON.stringify({
          reason: String(f.get('reason') || '').trim(),
          escalated_to_department: String(f.get('escalated_to_department') || '').trim() || 'Emergency Medicine',
        }),
      })
      onToast('Case escalated to clinical leadership.')
      await Promise.all([loadAll(), refreshSelected(selectedCase.case_id)])
      onNotificationsChanged?.()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Escalation failed.')
    } finally {
      setBusy(false)
    }
  }

  async function submitResolve(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!selectedCase) return
    setBusy(true)
    const f = new FormData(e.currentTarget)
    try {
      await api(`/api/v1/emergencies/${encodeURIComponent(selectedCase.case_id)}/resolve`, {
        method: 'POST',
        body: JSON.stringify({
          outcome: f.get('outcome') || 'stabilized',
          summary: String(f.get('summary') || '').trim(),
        }),
      })
      onToast('Emergency case marked resolved.')
      await Promise.all([loadAll(), refreshSelected(selectedCase.case_id)])
      onNotificationsChanged?.()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not resolve case.')
    } finally {
      setBusy(false)
    }
  }

  // Client-side tab filtering on top of the server-filtered case list
  const visibleCases = cases.filter((c) => {
    if (section === 'critical') return c.clinical_priority === 'critical' && !['resolved', 'closed'].includes(c.status)
    if (section === 'awaiting') return c.status === 'awaiting_clinical_assessment'
    if (section === 'assigned') return Boolean(c.assigned_to || c.assigned_department) && !['resolved', 'closed'].includes(c.status)
    if (section === 'in_progress') return ['under_assessment', 'escalated', 'assigned', 'in_progress'].includes(c.status)
    if (section === 'resolved') return ['resolved', 'closed'].includes(c.status)
    return true
  })

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">EMERGENCY OVERFLOW &amp; QUEUE MANAGEMENT</div>
          <h1>Emergency Queue &amp; Triage Dashboard</h1>
          <p>
            Independent from the Weekly Top-50 routine calling limit. Every emergency patient is registered,
            clinically assessed, assigned, and tracked without capacity rejection.
          </p>
        </div>
        <div className="heading-action">
          <button type="button" className="secondary-button" onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw size={15} /> Refresh
          </button>
          <button type="button" className="primary-button" onClick={openRegisterModal}>
            <Plus size={15} /> Register Emergency Case
          </button>
        </div>
      </div>

      <div className="notice-callout">
        <ShieldAlert />
        <span>
          <b>Clinical Safety Protocol:</b> The 50-patient limit applies only to routine weekly calls.
          AI readmission scores never diagnose emergencies; authorized clinicians must assess clinical urgency.
          If life-threatening symptoms are reported, contact emergency services immediately.
        </span>
      </div>

      {/* Weekly Routine Capacity vs Emergency Overflow Split */}
      <div className="overview-grid" style={{ marginBottom: '16px' }}>
        <section className="surface-card call-card">
          <div className="eyebrow">WEEKLY ROUTINE FOLLOW-UP</div>
          <h2 style={{ margin: '4px 0' }}>
            {stats?.weekly_routine_selected ?? '—'} / {stats?.weekly_routine_capacity ?? 50} Patients Selected
          </h2>
          <p style={{ margin: 0, color: 'var(--muted)', fontSize: '13px' }}>
            {stats?.weekly_routine_full
              ? 'Routine Weekly Capacity Full (50/50) — Emergency overflow remains open.'
              : 'Routine weekly follow-up queue (strictly capped at 50 patients/week).'}
          </p>
        </section>
        <section className="surface-card actions-card" style={{ borderColor: '#fecaca' }}>
          <div className="eyebrow" style={{ color: '#dc2626' }}>EMERGENCY OVERFLOW QUEUE</div>
          <h2 style={{ margin: '4px 0', color: '#991b1b' }}>
            {stats?.emergency_queue_active ?? '—'} Active Emergency Cases
          </h2>
          <p style={{ margin: 0, color: 'var(--muted)', fontSize: '13px' }}>
            {stats?.awaiting_clinical_assessment ?? 0} awaiting clinical assessment · Unlimited capacity
          </p>
        </section>
      </div>

      {/* 6 Real-Time Emergency KPI Cards */}
      <div className="metric-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))' }}>
        <article className="metric-card">
          <div className="metric-top"><span>Total Emergency Cases</span><span className="metric-icon blue"><ShieldAlert /></span></div>
          <div className="metric-value tabular">{stats?.total_emergency_cases ?? '—'}</div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Awaiting Assessment</span><span className="metric-icon amber"><Clock /></span></div>
          <div className="metric-value tabular">{stats?.awaiting_clinical_assessment ?? '—'}</div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Critical Cases</span><span className="metric-icon" style={{ background: '#fee2e2', color: '#991b1b', borderColor: '#fecaca' }}><AlertCircle /></span></div>
          <div className="metric-value tabular" style={{ color: '#991b1b' }}>{stats?.critical_cases ?? '—'}</div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Urgent Cases</span><span className="metric-icon" style={{ background: '#fff7ed', color: '#c2410c', borderColor: '#fed7aa' }}><Activity /></span></div>
          <div className="metric-value tabular">{stats?.urgent_cases ?? '—'}</div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Cases In Progress</span><span className="metric-icon violet"><UserPlus /></span></div>
          <div className="metric-value tabular">{stats?.in_progress_cases ?? '—'}</div>
        </article>
        <article className="metric-card">
          <div className="metric-top"><span>Resolved Cases</span><span className="metric-icon green"><Check /></span></div>
          <div className="metric-value tabular">{stats?.resolved_cases ?? '—'}</div>
        </article>
      </div>

      {error && (
        <div className="error-banner" role="alert">
          <AlertCircle /><span>{error}</span>
        </div>
      )}

      <div className="tab-list" role="tablist">
        {[
          ['all', `All Cases (${cases.length})`],
          ['critical', `Critical Cases (${stats?.critical_cases ?? 0})`],
          ['awaiting', `Awaiting Assessment (${stats?.awaiting_clinical_assessment ?? 0})`],
          ['assigned', 'Assigned Cases'],
          ['in_progress', `In Progress (${stats?.in_progress_cases ?? 0})`],
          ['resolved', `Resolved Cases (${stats?.resolved_cases ?? 0})`],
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

      <section className="surface-card full-card">
        <div className="list-toolbar">
          <div>
            <h2>Emergency Cases <span className="count-badge">{visibleCases.length}</span></h2>
            <p>Click any case to assess clinical urgency, assign staff, escalate, or record resolution.</p>
          </div>
          <div className="filter-controls">
            <label className="search-box">
              <Search />
              <input
                placeholder="Search Case ID, Patient ID, Name…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <select className="filter-select" value={priorityFilter} onChange={(e) => setPriorityFilter(e.target.value)}>
              <option value="">All priorities</option>
              <option value="critical">Critical</option>
              <option value="urgent">Urgent</option>
              <option value="priority">Priority</option>
              <option value="routine_assessment">Routine Assessment</option>
            </select>
            <select className="filter-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All statuses</option>
              {['open', 'awaiting_clinical_assessment', 'under_assessment', 'escalated', 'assigned', 'in_progress', 'resolved', 'closed'].map((s) => (
                <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>
              ))}
            </select>
            <input className="filter-select" placeholder="Department…" value={deptFilter} onChange={(e) => setDeptFilter(e.target.value)} />
            {canAssign && workload.length > 0 && (
              <select className="filter-select" value={staffFilter} onChange={(e) => setStaffFilter(e.target.value)}>
                <option value="">All staff</option>
                {workload.map((w) => (
                  <option key={w.staff_id} value={w.staff_id}>{w.name} ({w.active_emergency_cases})</option>
                ))}
              </select>
            )}
            <input type="date" aria-label="From date" className="filter-select" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
            <input type="date" aria-label="To date" className="filter-select" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
            {(search || priorityFilter || statusFilter || deptFilter || staffFilter || dateFrom || dateTo) && (
              <button
                type="button"
                className="small-action"
                onClick={() => {
                  setSearch('')
                  setPriorityFilter('')
                  setStatusFilter('')
                  setDeptFilter('')
                  setStaffFilter('')
                  setDateFrom('')
                  setDateTo('')
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Case ID</th>
                <th>Patient</th>
                <th>Reported Reason</th>
                <th>Clinical Priority</th>
                <th>Status</th>
                <th>Assigned Staff / Dept</th>
                <th>Reported At</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {visibleCases.map((c) => (
                <tr key={c.case_id} className="clickable-row" onClick={() => { setSelectedCase(c); void refreshSelected(c.case_id) }}>
                  <td><code>{c.case_id}</code></td>
                  <td>
                    <Link
                      className="patient-link"
                      href={`/patients/${encodeURIComponent(c.patient_id)}`}
                      onClick={(e) => e.stopPropagation()}
                    >
                      {c.patient_name || c.patient_id}
                    </Link>
                    <small className="table-sub">{c.patient_id}</small>
                  </td>
                  <td style={{ maxWidth: '240px', whiteSpace: 'normal' }}>{c.reported_reason}</td>
                  <td><PriorityBadge priority={c.clinical_priority} /></td>
                  <td><span className={`status-pill status-${c.status === 'resolved' || c.status === 'closed' ? 'completed' : c.status === 'escalated' ? 'high' : 'pending'}`}>{c.status.replaceAll('_', ' ')}</span></td>
                  <td>
                    {c.assigned_to_name || 'Unassigned'}
                    {c.assigned_department && <small className="table-sub">{c.assigned_department}</small>}
                  </td>
                  <td>{String(c.reported_at).slice(0, 16).replace('T', ' ')}</td>
                  <td>
                    <button type="button" className="small-action" onClick={(e) => { e.stopPropagation(); setSelectedCase(c) }}>
                      Manage <ChevronRight size={13} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!loading && !visibleCases.length && (
            <div className="empty-state">
              <ShieldCheck />
              <b>No emergency cases in this view</b>
              <p>Click “Register Emergency Case” to log an emergency overflow patient.</p>
            </div>
          )}
        </div>
      </section>

      {showRegister && (
        <div className="modal-backdrop" onClick={() => setShowRegister(false)}>
          <section className="edit-modal" style={{ width: 'min(640px, 100%)' }} onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <div>
                <div className="eyebrow">EMERGENCY OVERFLOW REGISTRATION</div>
                <h2>Register Emergency Case</h2>
              </div>
              <button type="button" className="icon-button" aria-label="Close" onClick={() => setShowRegister(false)}><X /></button>
            </div>
            <div style={{ display: 'flex', gap: '8px', marginBottom: '14px' }}>
              <button type="button" className={regMode === 'existing' ? 'primary-button' : 'secondary-button'} onClick={() => setRegMode('existing')}>
                Existing Patient
              </button>
              <button type="button" className={regMode === 'new' ? 'primary-button' : 'secondary-button'} onClick={() => setRegMode('new')}>
                New External / Walk-in Patient
              </button>
            </div>
            <form className="stack-form" onSubmit={submitRegister}>
              {regMode === 'existing' ? (
                <label>
                  Select Patient (existing Patient ID)
                  <select name="patient_id" required defaultValue="">
                    <option value="" disabled>Select patient…</option>
                    {patients.map((pt: any) => (
                      <option key={pt.patient_id} value={pt.patient_id}>
                        {pt.patient_name || pt.patient_id} ({pt.patient_id})
                      </option>
                    ))}
                  </select>
                </label>
              ) : (
                <>
                  <div className="prediction-fields">
                    <label>Full Patient Name *<input name="patient_name" required minLength={2} maxLength={100} placeholder="e.g. Walk-in Patient 51" /></label>
                    <label>Condition / Chief Complaint<input name="disease_type" maxLength={100} placeholder="e.g. Acute Cardiac / Respiratory" /></label>
                    <label>Age *<input name="age" type="number" required min={0} max={120} defaultValue={45} /></label>
                    <label>Sex *<select name="sex" required defaultValue="female"><option value="female">female</option><option value="male">male</option></select></label>
                    <label>Primary Payer *<select name="payer" required defaultValue="Self-pay">{['Self-pay', 'Private', 'Medicare', 'Medicaid', 'Other'].map((p) => <option key={p} value={p}>{p}</option>)}</select></label>
                    <label>Visit / Arrival Date *<input name="discharge_date" type="date" required defaultValue={new Date().toISOString().slice(0, 10)} /></label>
                    <label>Primary Mobile Number *<input name="primary_phone" type="tel" required maxLength={32} placeholder="+91-9876543210" /></label>
                    <label>Alternate Phone<input name="alternate_phone" type="tel" maxLength={32} placeholder="Optional" /></label>
                    <label>Email Address<input name="email" type="email" maxLength={160} placeholder="patient@example.com" /></label>
                    <label>Allergies (comma-separated)<input name="allergies" maxLength={200} placeholder="e.g. Penicillin, Aspirin" /></label>
                    <label>Emergency Contact Name<input name="emergency_contact_name" maxLength={100} placeholder="Relative / Guardian" /></label>
                    <label>Emergency Contact Phone<input name="emergency_contact_phone" type="tel" maxLength={32} placeholder="+91-..." /></label>
                    <label>Prior Admissions (12m)<input name="prior_admissions_12m" type="number" min={0} defaultValue={0} /></label>
                    <label>ED Visits (12m)<input name="ed_visits_12m" type="number" min={0} defaultValue={1} /></label>
                    <label>Chronic Conditions<input name="chronic_condition_count" type="number" min={0} defaultValue={0} /></label>
                    <label>Current Medications<input name="medication_count" type="number" min={0} defaultValue={0} /></label>
                  </div>
                  <label>Current Address<input name="current_address" maxLength={300} placeholder="Street, City, State" /></label>
                </>
              )}
              <label>
                Reported Emergency Reason / Symptoms *
                <textarea name="reported_reason" required minLength={3} maxLength={1000} rows={3} placeholder="Describe reported symptoms or emergency reason…" />
              </label>
              <div className="prediction-fields">
                <label>Reporter Name<input name="reporter_name" maxLength={120} placeholder="Patient / Family / Staff" /></label>
                <label>Relation to Patient<input name="reporter_relation" maxLength={60} placeholder="e.g. Self, Spouse, Nurse" /></label>
              </div>
              <button type="submit" className="primary-button" disabled={busy}>
                <Plus size={15} /> {busy ? 'Saving to MongoDB…' : (regMode === 'new' ? 'Register New Patient & Emergency Case' : 'Submit Emergency Case')}
              </button>
            </form>
          </section>
        </div>
      )}

      {selectedCase && (
        <div className="drawer-overlay" onClick={() => setSelectedCase(null)}>
          <aside className="patient-drawer" style={{ maxWidth: '640px' }} onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <div>
                <div className="eyebrow">EMERGENCY CASE · {selectedCase.case_id}</div>
                <h2>{selectedCase.patient_name || selectedCase.patient_id}</h2>
                <p>
                  Patient ID: <code>{selectedCase.patient_id}</code> ·{' '}
                  <Link className="text-link" href={`/patients/${encodeURIComponent(selectedCase.patient_id)}`}>Open Patient 360°</Link>
                </p>
              </div>
              <button type="button" className="icon-button" aria-label="Close" onClick={() => setSelectedCase(null)}><X /></button>
            </div>

            <div className="drawer-risk">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <PriorityBadge priority={selectedCase.clinical_priority} />
                <span className="status-pill status-pending">{selectedCase.status.replaceAll('_', ' ')}</span>
              </div>
              <p style={{ marginTop: '8px', fontSize: '13px', color: 'var(--ink)' }}>
                <b>Reported Reason:</b> {selectedCase.reported_reason}
              </p>
              <p style={{ marginTop: '4px', fontSize: '12px' }}>
                Reported by {selectedCase.reporter_name || selectedCase.reported_by}
                {selectedCase.reporter_phone ? ` · ${selectedCase.reporter_phone}` : ''} · {String(selectedCase.reported_at).slice(0, 16).replace('T', ' ')}
              </p>
            </div>

            {canAssess && !['resolved', 'closed'].includes(selectedCase.status) && (
              <div className="drawer-section">
                <h3>Clinical Triage &amp; Assessment</h3>
                <form className="stack-form" onSubmit={submitAssessment}>
                  <div className="prediction-fields">
                    <label>
                      Clinical Priority
                      <select name="clinical_priority" defaultValue={selectedCase.clinical_priority || 'urgent'} required>
                        <option value="critical">Critical (triggers immediate escalation)</option>
                        <option value="urgent">Urgent</option>
                        <option value="priority">Priority</option>
                        <option value="routine_assessment">Routine Assessment</option>
                      </select>
                    </label>
                    <label>
                      Assigned Department
                      <input name="assigned_department" defaultValue={selectedCase.assigned_department || ''} placeholder="e.g. Cardiology / Emergency" />
                    </label>
                  </div>
                  <label>Required Action<input name="required_action" required defaultValue={selectedCase.required_action || ''} placeholder="e.g. Immediate physician callback & ED referral" /></label>
                  <label>Assessment Notes<textarea name="assessment_notes" required rows={2} defaultValue={selectedCase.assessment_notes || ''} placeholder="Clinical triage observations…" /></label>
                  <label>Escalate Immediately?<select name="escalate_immediately" defaultValue="0"><option value="0">No (auto-escalates if Critical)</option><option value="1">Yes — Escalate now</option></select></label>
                  <button type="submit" className="primary-button" disabled={busy}>Save Clinical Assessment</button>
                </form>
              </div>
            )}

            {canAssign && !['resolved', 'closed'].includes(selectedCase.status) && (
              <div className="drawer-section">
                <h3>Assign Clinical Staff (Workload Aware)</h3>
                <form className="stack-form" onSubmit={submitAssignment}>
                  <div className="prediction-fields">
                    <label>
                      Clinical Staff
                      <select name="assigned_to" defaultValue={selectedCase.assigned_to || ''}>
                        <option value="">Select staff…</option>
                        {workload.map((w) => (
                          <option key={w.staff_id} value={w.staff_id}>
                            {w.name} ({w.role} · {w.active_emergency_cases} active)
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>Department<input name="assigned_department" defaultValue={selectedCase.assigned_department || ''} placeholder="Emergency / Cardiology" /></label>
                  </div>
                  <label>Assignment Notes<input name="notes" placeholder="Optional handoff note" /></label>
                  <button type="submit" className="secondary-button" disabled={busy}>Assign Case</button>
                </form>
              </div>
            )}

            {canAssess && !['resolved', 'closed'].includes(selectedCase.status) && (
              <div className="drawer-section">
                <h3>Escalate or Resolve Case</h3>
                <form className="stack-form" onSubmit={submitEscalate} style={{ marginBottom: '12px' }}>
                  <div className="prediction-fields">
                    <label>Escalation Reason<input name="reason" required placeholder="Reason for escalation" /></label>
                    <label>Target Department<input name="escalated_to_department" defaultValue="Emergency Medicine" /></label>
                  </div>
                  <button type="submit" className="secondary-button" disabled={busy}>Escalate Case</button>
                </form>
                <form className="stack-form" onSubmit={submitResolve}>
                  <div className="prediction-fields">
                    <label>
                      Resolution Outcome
                      <select name="outcome" defaultValue="stabilized">
                        <option value="stabilized">Stabilized</option>
                        <option value="admitted_to_hospital">Admitted to hospital</option>
                        <option value="transferred_to_ed">Transferred to ED</option>
                        <option value="outpatient_follow_up">Outpatient follow-up</option>
                        <option value="resolved_remotely">Resolved remotely</option>
                      </select>
                    </label>
                    <label>Resolution Summary<input name="summary" required placeholder="Clinical resolution details" /></label>
                  </div>
                  <button type="submit" className="primary-button" disabled={busy}><Check size={15} /> Mark Resolved</button>
                </form>
              </div>
            )}

            <div className="drawer-section">
              <h3>Case Timeline &amp; Audit History</h3>
              {(selectedCase.status_history || []).map((st: any, i: number) => (
                <div className="history-item" key={i}>
                  <span className="history-dot" />
                  <div>
                    <b>{String(st.new_status || '').replaceAll('_', ' ')}</b>
                    <p>{st.reason || 'Status transition'}</p>
                    <small>{st.changed_by_name || st.changed_by} · {String(st.changed_at || '').slice(0, 16).replace('T', ' ')}</small>
                  </div>
                </div>
              ))}
            </div>
          </aside>
        </div>
      )}
    </>
  )
}
