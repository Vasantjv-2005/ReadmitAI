'use client'

import { useEffect, useState } from 'react'
import { CalendarDays, Copy, Mail, MapPin, Phone, ShieldAlert, UserCheck } from 'lucide-react'
import { BookAppointmentModal } from './appointments-view'

type ContactInfo = {
  patient_id: string
  patient_name?: string | null
  primary_phone?: string | null
  alternate_phone?: string | null
  email?: string | null
  emergency_contact?: {
    name?: string | null
    phone?: string | null
    relation?: string | null
  } | null
  current_address?: string | null
  authorized_for_sensitive: boolean
}

export function PatientContactCard({
  patientId,
  api,
  onToast,
  sourceModule = 'risk_explainability',
}: {
  patientId: string
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  onToast: (msg: string) => void
  sourceModule?: string
}) {
  const [contact, setContact] = useState<ContactInfo | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [bookOpen, setBookOpen] = useState(false)

  useEffect(() => {
    let active = true
    if (!patientId) {
      setContact(null)
      return
    }
    setLoading(true)
    setError('')
    api<ContactInfo>(`/api/patients/${encodeURIComponent(patientId)}/contact`)
      .then((res) => {
        if (active) setContact(res)
      })
      .catch((err) => {
        if (active) {
          setContact(null)
          setError(err instanceof Error ? err.message : 'Unable to load contact details.')
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [patientId, api])

  async function logAction(action: 'call_initiated' | 'phone_copied' | 'email_initiated' | 'appointment_shortcut', channel?: string) {
    try {
      await api(`/api/patients/${encodeURIComponent(patientId)}/contact-actions`, {
        method: 'POST',
        body: JSON.stringify({ action, channel, source_module: sourceModule }),
      })
    } catch {
      // Audit logging best-effort without blocking UX
    }
  }

  async function copyPhone() {
    if (!contact?.primary_phone) return
    try {
      await navigator.clipboard.writeText(contact.primary_phone)
      onToast(`Copied ${contact.primary_phone}`)
      void logAction('phone_copied', 'phone')
    } catch {
      onToast('Could not copy phone number.')
    }
  }

  if (!patientId) return null

  return (
    <section className="surface-card" style={{ marginTop: '16px', padding: '18px 20px' }}>
      <div className="section-heading">
        <div>
          <div className="eyebrow">PATIENT CONTACT DETAILS</div>
          <h3>{contact?.patient_name || patientId}</h3>
          <p>
            Patient ID: <code>{patientId}</code>
            {contact?.authorized_for_sensitive ? ' · Authorized clinical access (audit logged)' : ''}
          </p>
        </div>
        <span className="section-icon"><UserCheck /></span>
      </div>

      {loading && <p style={{ fontSize: '13px', color: 'var(--muted)' }}>Loading patient contact information…</p>}
      {error && <p style={{ fontSize: '13px', color: '#b91c1c' }}>{error}</p>}

      {contact && (
        <>
          <div className="prediction-fields" style={{ marginTop: '10px' }}>
            <div>
              <small style={{ color: 'var(--muted)', display: 'block' }}>Primary contact number</small>
              <b>{contact.primary_phone || 'Not recorded'}</b>
            </div>
            {contact.alternate_phone && (
              <div>
                <small style={{ color: 'var(--muted)', display: 'block' }}>Alternate contact number</small>
                <b>{contact.alternate_phone}</b>
              </div>
            )}
            {contact.email && (
              <div>
                <small style={{ color: 'var(--muted)', display: 'block' }}>Email address</small>
                <b>{contact.email}</b>
              </div>
            )}
            {contact.authorized_for_sensitive && contact.emergency_contact && (
              <div>
                <small style={{ color: 'var(--muted)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <ShieldAlert size={13} /> Emergency contact
                </small>
                <b>
                  {contact.emergency_contact.name || 'Contact'}
                  {contact.emergency_contact.relation ? ` (${contact.emergency_contact.relation})` : ''}
                  {contact.emergency_contact.phone ? ` · ${contact.emergency_contact.phone}` : ''}
                </b>
              </div>
            )}
            {contact.authorized_for_sensitive && contact.current_address && (
              <div style={{ gridColumn: '1 / -1' }}>
                <small style={{ color: 'var(--muted)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <MapPin size={13} /> Current address
                </small>
                <b>{contact.current_address}</b>
              </div>
            )}
          </div>

          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '14px' }}>
            {contact.primary_phone ? (
              <a
                className="primary-button"
                href={`tel:${contact.primary_phone}`}
                onClick={() => void logAction('call_initiated', 'phone')}
              >
                <Phone size={15} /> Call Patient
              </a>
            ) : (
              <button type="button" className="primary-button" disabled>
                <Phone size={15} /> Call Patient
              </button>
            )}

            <button
              type="button"
              className="secondary-button"
              disabled={!contact.primary_phone}
              onClick={() => void copyPhone()}
            >
              <Copy size={15} /> Copy Phone Number
            </button>

            {contact.email && (
              <a
                className="secondary-button"
                href={`mailto:${contact.email}`}
                onClick={() => void logAction('email_initiated', 'email')}
              >
                <Mail size={15} /> Email Patient
              </a>
            )}

            <button
              type="button"
              className="secondary-button"
              onClick={() => {
                void logAction('appointment_shortcut', 'calcom')
                setBookOpen(true)
              }}
            >
              <CalendarDays size={15} /> Book Follow-up Appointment
            </button>
          </div>
        </>
      )}

      {bookOpen && (
        <BookAppointmentModal
          patientId={patientId}
          defaultType="follow_up"
          sourceModule={sourceModule}
          api={api}
          onClose={() => setBookOpen(false)}
          onToast={onToast}
        />
      )}
    </section>
  )
}
