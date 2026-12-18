'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { AlertCircle, CalendarDays, Check, ExternalLink, RefreshCw, ShieldCheck, X } from 'lucide-react'

const APPOINTMENT_TYPES = [
  { value: 'follow_up', label: 'Post-discharge follow-up' },
  { value: 'medication_review', label: 'Medication review' },
  { value: 'post_discharge_call', label: 'Post-discharge call' },
  { value: 'specialist_consultation', label: 'Specialist consultation' },
]

function formatDateTime(val?: string | null) {
  if (!val) return 'Awaiting Cal.com confirmation'
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return String(val)
  return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function BookAppointmentModal({
  patientId,
  defaultType = 'follow_up',
  sourceModule,
  api,
  onClose,
  onCreated,
  onToast,
}: {
  patientId: string
  defaultType?: string
  sourceModule: string
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  onClose: () => void
  onCreated?: () => void
  onToast: (msg: string) => void
}) {
  const [appointmentType, setAppointmentType] = useState(defaultType)
  const [notes, setNotes] = useState('')
  const [session, setSession] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const initiate = useCallback(async (typeVal: string, noteVal: string) => {
    setBusy(true)
    setError('')
    try {
      const res = await api<any>('/api/appointments/initiate', {
        method: 'POST',
        body: JSON.stringify({
          patient_id: patientId,
          appointment_type: typeVal,
          source_module: sourceModule,
          notes: noteVal.trim() || null,
        }),
      })
      setSession(res)
      onCreated?.()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to start Cal.com booking.')
    } finally {
      setBusy(false)
    }
  }, [api, patientId, sourceModule, onCreated])

  useEffect(() => {
    void initiate(defaultType, '')
  }, [defaultType, initiate])

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <section
        className="edit-modal"
        style={{ maxWidth: '880px', width: '95vw', maxHeight: '92vh', overflowY: 'auto' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="drawer-head">
          <div>
            <div className="eyebrow">CAL.COM SCHEDULING</div>
            <h2>Book Appointment · <code>{patientId}</code></h2>
          </div>
          <button className="icon-button" aria-label="Close" onClick={onClose}><X /></button>
        </div>

        <div className="notice-banner" style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
          <ShieldCheck style={{ flexShrink: 0 }} />
          <span>
            Privacy protection: patient names, diagnoses, and risk scores are <b>never</b> sent in the Cal.com URL.
            Appointment stays <b>pending_booking</b> until confirmed via Cal.com webhook or API sync.
          </span>
        </div>

        {error && <div className="error-banner" style={{ marginBottom: '12px' }}><AlertCircle /><span>{error}</span></div>}

        {session && (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap', marginBottom: '12px', padding: '10px 12px', borderRadius: '10px', background: '#eff6ff', border: '1px solid #bfdbfe' }}>
              <div style={{ fontSize: '13px' }}>
                Ref: <code>{session.appointment_id}</code> · Token: <code>{session.booking_token}</code> · Status: <b>{session.status}</b>
              </div>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <a className="secondary-button" href={session.fallback_url} target="_blank" rel="noopener noreferrer">
                  <ExternalLink /> Open Cal.com in New Tab
                </a>
                <button className="primary-button" type="button" onClick={() => { onToast('Booking session saved as pending_booking.'); onClose() }}>
                  Done
                </button>
              </div>
            </div>

            <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginBottom: '12px', alignItems: 'flex-end' }}>
              <label style={{ flex: '1 1 200px', fontSize: '12px' }}>
                Appointment type
                <select value={appointmentType} onChange={(e) => setAppointmentType(e.target.value)} style={{ width: '100%', marginTop: '4px' }}>
                  {APPOINTMENT_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </label>
              <label style={{ flex: '2 1 240px', fontSize: '12px' }}>
                Operational note (no PHI)
                <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Optional non-PHI note" style={{ width: '100%', marginTop: '4px' }} />
              </label>
              <button
                className="secondary-button"
                type="button"
                disabled={busy}
                onClick={async () => {
                  await api(`/api/appointments/${encodeURIComponent(session.appointment_id)}`, {
                    method: 'PATCH',
                    body: JSON.stringify({ appointment_type: appointmentType, notes: notes.trim() || null }),
                  })
                  onToast('Appointment type & note updated.')
                  onCreated?.()
                }}
              >
                Update Details
              </button>
            </div>

            <div style={{ borderRadius: '12px', overflow: 'hidden', border: '1px solid #cbd5e1', background: '#ffffff' }}>
              <iframe
                title="Cal.com Appointment Scheduler"
                src={session.embed_url}
                style={{ width: '100%', height: '580px', border: '0' }}
                allow="payment"
              />
            </div>
          </>
        )}
      </section>
    </div>
  )
}

export function AppointmentsPage({
  api,
  role,
  onToast,
}: {
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  role: 'admin' | 'clinician' | 'care_team' | 'pharmacist'
  onToast: (msg: string) => void
}) {
  const [items, setItems] = useState<any[]>([])
  const [patients, setPatients] = useState<any[]>([])
  const [statusFilter, setStatusFilter] = useState('')
  const [patientFilter, setPatientFilter] = useState('')
  const [selectedPid, setSelectedPid] = useState('')
  const [bookPid, setBookPid] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const canSync = role === 'admin' || role === 'clinician'

  const load = useCallback(async () => {
    setError('')
    try {
      const qs = new URLSearchParams()
      if (statusFilter) qs.set('status', statusFilter)
      if (patientFilter.trim()) qs.set('patient_id', patientFilter.trim())
      const [apts, pts] = await Promise.all([
        api<any[]>(`/api/appointments${qs.toString() ? `?${qs.toString()}` : ''}`),
        api<any>('/api/patients?limit=50').catch(() => ({ items: [] })),
      ])
      setItems(Array.isArray(apts) ? apts : [])
      const ptList = Array.isArray(pts) ? pts : (pts?.items || [])
      setPatients(ptList)
      if (!selectedPid && ptList.length > 0) setSelectedPid(ptList[0].patient_id)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load appointments.')
    }
  }, [api, statusFilter, patientFilter, selectedPid])

  useEffect(() => {
    void load()
  }, [load])

  async function updateStatus(aptId: string, newStatus: string) {
    setBusy(true)
    try {
      await api(`/api/appointments/${encodeURIComponent(aptId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: newStatus }),
      })
      onToast(`Appointment marked ${newStatus}.`)
      await load()
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Update failed.')
    } finally {
      setBusy(false)
    }
  }

  async function syncCalcom() {
    setBusy(true)
    try {
      const res = await api<any>('/api/appointments/sync', { method: 'POST' })
      onToast(`Synced ${res.updated} of ${res.fetched} Cal.com bookings.`)
      await load()
    } catch (e) {
      onToast(e instanceof Error ? e.message : 'Cal.com API sync unavailable.')
    } finally {
      setBusy(false)
    }
  }

  const pendingCount = items.filter((i) => i.status === 'pending_booking').length
  const scheduledCount = items.filter((i) => i.status === 'scheduled' || i.status === 'rescheduled').length
  const completedCount = items.filter((i) => i.status === 'completed').length
  const cancelledCount = items.filter((i) => i.status === 'cancelled').length

  return (
    <div className="dashboard-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">CAL.COM SCHEDULING</div>
          <h1>Appointments</h1>
          <p>Book and track post-discharge appointments via Cal.com while keeping patient identifiers private inside ReadmitAI.</p>
        </div>
        <div className="heading-action" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
          <select className="filter-select" value={selectedPid} onChange={(e) => setSelectedPid(e.target.value)}>
            <option value="">Select patient…</option>
            {patients.map((p: any) => (
              <option key={p.patient_id} value={p.patient_id}>{p.patient_name || p.patient_id} ({p.patient_id})</option>
            ))}
          </select>
          <button
            className="primary-button"
            disabled={!selectedPid}
            onClick={() => { if (selectedPid) setBookPid(selectedPid) }}
          >
            <CalendarDays /> Book Appointment
          </button>
          {canSync && (
            <button className="secondary-button" disabled={busy} onClick={() => void syncCalcom()}>
              <RefreshCw /> Sync Cal.com
            </button>
          )}
        </div>
      </div>

      {error && <div className="error-banner"><AlertCircle /><span>{error}</span></div>}

      <div className="clinic-bento-grid">
        <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>PENDING</span></div><h3>{pendingCount}</h3><p>Awaiting Cal.com confirmation</p></div>
        <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>SCHEDULED</span></div><h3>{scheduledCount}</h3><p>Confirmed or rescheduled</p></div>
        <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>COMPLETED</span></div><h3>{completedCount}</h3><p>Completed visits</p></div>
        <div className="clinic-num-card"><div className="clinic-num-top"><span className="clinic-num-index" style={{ fontSize: '12px' }}>CANCELLED</span></div><h3>{cancelledCount}</h3><p>Cancelled bookings</p></div>
      </div>

      <section className="surface-card full-card">
        <div className="list-toolbar">
          <div><h2>Appointment Records <span className="count-badge">{items.length}</span></h2><p>Bookings remain <code>pending_booking</code> until confirmed via Cal.com webhook or API sync.</p></div>
          <div className="filter-controls">
            <input className="filter-select" placeholder="Filter by Patient ID…" value={patientFilter} onChange={(e) => setPatientFilter(e.target.value)} />
            <select className="filter-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All statuses</option>
              {['pending_booking', 'scheduled', 'rescheduled', 'completed', 'cancelled'].map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr><th>Appointment</th><th>Patient</th><th>Type</th><th>Scheduled Date &amp; Time</th><th>Status</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {items.map((apt: any) => (
                <tr key={apt.appointment_id}>
                  <td><code>{apt.appointment_id}</code><div><small>{apt.source_module}</small></div></td>
                  <td><Link className="patient-link" href={`/patients/${encodeURIComponent(apt.patient_id)}`}>{apt.patient_display || apt.patient_id}</Link></td>
                  <td>{String(apt.appointment_type || '').replaceAll('_', ' ')}</td>
                  <td>{formatDateTime(apt.scheduled_start)}</td>
                  <td>
                    <span className={`status-pill status-${apt.status === 'completed' || apt.status === 'scheduled' ? 'completed' : apt.status === 'cancelled' ? 'cancelled' : 'pending'}`}>
                      {apt.status}
                    </span>
                  </td>
                  <td>
                    <div className="admin-row-actions">
                      {apt.status !== 'completed' && apt.status !== 'cancelled' && (
                        <button className="small-action" disabled={busy} onClick={() => void updateStatus(apt.appointment_id, 'completed')}><Check />Complete</button>
                      )}
                      {apt.status === 'scheduled' && (
                        <button className="small-action" disabled={busy} onClick={() => void updateStatus(apt.appointment_id, 'rescheduled')}>Reschedule</button>
                      )}
                      {apt.status !== 'cancelled' && apt.status !== 'completed' && (
                        <button className="small-action" disabled={busy} onClick={() => void updateStatus(apt.appointment_id, 'cancelled')}>Cancel</button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!items.length && (
            <div className="empty-state">
              <CalendarDays />
              <b>No appointments yet</b>
              <p>Select a patient above or click Book Appointment from Patient 360°, Weekly Top-50, or Interventions.</p>
            </div>
          )}
        </div>
      </section>

      {bookPid && (
        <BookAppointmentModal
          patientId={bookPid}
          sourceModule="appointments_page"
          api={api}
          onClose={() => setBookPid(null)}
          onCreated={() => void load()}
          onToast={onToast}
        />
      )}
    </div>
  )
}
