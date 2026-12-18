'use client'

import { useEffect, useState } from 'react'
import { Check, Copy, Edit3, Mail, MapPin, Phone, ShieldAlert, UserCheck, X } from 'lucide-react'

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

// Displays and updates patient phone/contact info inside Explain & Call and Patient 360 views.
// Works for both hospital patients (SYN-*) and H3 cohort encounters (IPD-*), and audit-logs every call/copy action.
export function PatientContactCard({
  patientId,
  api,
  onToast,
  sourceModule = 'risk_explainability',
  onContactUpdated,
}: {
  patientId: string
  api: <T>(path: string, init?: RequestInit) => Promise<T>
  onToast: (msg: string) => void
  sourceModule?: string
  onContactUpdated?: () => void
}) {
  const [contact, setContact] = useState<ContactInfo | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [editingPhone, setEditingPhone] = useState(false)
  const [phoneInput, setPhoneInput] = useState('')
  const [altPhoneInput, setAltPhoneInput] = useState('')
  const [savingPhone, setSavingPhone] = useState(false)

  useEffect(() => {
    let active = true
    if (!patientId) {
      setContact(null)
      return
    }
    setLoading(true)
    setError('')
    setEditingPhone(false)
    api<ContactInfo>(`/api/patients/${encodeURIComponent(patientId)}/contact`)
      .then((res) => {
        if (active) {
          setContact(res)
          setPhoneInput(res.primary_phone || '')
          setAltPhoneInput(res.alternate_phone || '')
        }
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

  // Best-effort audit log for clinical outreach actions (never blocks the tel:/mailto: action itself)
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

  // Persist inline phone updates and immediately refresh parent queue/detail if callback is provided
  async function savePhone(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!patientId) return
    setSavingPhone(true)
    try {
      const updated = await api<ContactInfo>(`/api/patients/${encodeURIComponent(patientId)}/contact`, {
        method: 'PATCH',
        body: JSON.stringify({
          primary_phone: phoneInput.trim() || null,
          alternate_phone: altPhoneInput.trim() || null,
        }),
      })
      setContact(updated)
      setPhoneInput(updated.primary_phone || '')
      setAltPhoneInput(updated.alternate_phone || '')
      setEditingPhone(false)
      onToast('Patient phone number updated.')
      onContactUpdated?.()
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Could not update phone number.')
    } finally {
      setSavingPhone(false)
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

      {loading && <p style={{ fontSize: '13px', color: 'var(--muted-foreground, #64748b)' }}>Loading patient contact information…</p>}
      {error && <p style={{ fontSize: '13px', color: '#b91c1c' }}>{error}</p>}

      {contact && (
        <>
          <div className="prediction-fields" style={{ marginTop: '10px' }}>
            <div>
              <small style={{ color: 'var(--muted-foreground, #64748b)', display: 'block' }}>Primary contact number</small>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <b>{contact.primary_phone || 'Not recorded'}</b>
                {!editingPhone && (
                  <button
                    type="button"
                    className="small-action"
                    onClick={() => {
                      setPhoneInput(contact.primary_phone || '')
                      setAltPhoneInput(contact.alternate_phone || '')
                      setEditingPhone(true)
                    }}
                  >
                    <Edit3 size={12} /> {contact.primary_phone ? 'Edit' : 'Add Phone'}
                  </button>
                )}
              </div>
            </div>
            {contact.alternate_phone && (
              <div>
                <small style={{ color: 'var(--muted-foreground, #64748b)', display: 'block' }}>Alternate contact number</small>
                <b>{contact.alternate_phone}</b>
              </div>
            )}
            {contact.email && (
              <div>
                <small style={{ color: 'var(--muted-foreground, #64748b)', display: 'block' }}>Email address</small>
                <b>{contact.email}</b>
              </div>
            )}
            {contact.authorized_for_sensitive && contact.emergency_contact && (
              <div>
                <small style={{ color: 'var(--muted-foreground, #64748b)', display: 'flex', alignItems: 'center', gap: '4px' }}>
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
                <small style={{ color: 'var(--muted-foreground, #64748b)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                  <MapPin size={13} /> Current address
                </small>
                <b>{contact.current_address}</b>
              </div>
            )}
          </div>

          {editingPhone && (
            <form onSubmit={savePhone} className="stack-form" style={{ marginTop: '12px', padding: '12px', background: '#f8fafc', borderRadius: '10px', border: '1px solid #e2e8f0' }}>
              <div className="prediction-fields">
                <label>
                  Primary phone number
                  <input
                    type="tel"
                    maxLength={32}
                    placeholder="e.g. +91-9876543210"
                    value={phoneInput}
                    onChange={(e) => setPhoneInput(e.target.value)}
                    required
                  />
                </label>
                <label>
                  Alternate phone (optional)
                  <input
                    type="tel"
                    maxLength={32}
                    placeholder="Optional"
                    value={altPhoneInput}
                    onChange={(e) => setAltPhoneInput(e.target.value)}
                  />
                </label>
              </div>
              <div style={{ display: 'flex', gap: '8px', marginTop: '8px' }}>
                <button type="submit" className="primary-button" disabled={savingPhone}>
                  <Check size={14} /> {savingPhone ? 'Saving…' : 'Save Phone'}
                </button>
                <button type="button" className="secondary-button" onClick={() => setEditingPhone(false)} disabled={savingPhone}>
                  <X size={14} /> Cancel
                </button>
              </div>
            </form>
          )}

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
          </div>
        </>
      )}
    </section>
  )
}
