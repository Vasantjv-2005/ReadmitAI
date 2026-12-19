'use client'

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Bell,
  ClipboardList,
  HeartPulse,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Users,
  Volume2,
  VolumeX,
} from 'lucide-react'

const features = [
  {
    index: '01',
    icon: Sparkles,
    title: 'AI Risk & Explainability',
    desc: 'Calibrated 30-day readmission risk estimates with SHAP feature drivers so clinicians see exactly why a patient is prioritized.',
    accent: 'lime',
  },
  {
    index: '02',
    icon: ClipboardList,
    title: 'Smart Weekly Call List',
    desc: 'Refreshes on the latest 7-day discharge cycle. Page 1 prioritizes Critical & High risk only; Page 2 queues secondary follow-ups.',
    accent: 'obsidian',
  },
  {
    index: '03',
    icon: AlertCircle,
    title: 'Emergency Overflow Queue',
    desc: 'Independent from the Weekly Top-50 routine cap so acute cases are registered, assessed, assigned, and escalated without limits.',
    accent: 'blush',
  },
  {
    index: '04',
    icon: Bell,
    title: 'CareGap AI & Diet Plans',
    desc: 'Tracks overdue discharge tasks and auto-generates disease-based post-discharge diet plans for Heart Failure, Diabetes, Renal, COPD, and more.',
    accent: 'lime',
  },
  {
    index: '05',
    icon: Users,
    title: 'Patient 360° & Self-Service',
    desc: 'Unified visits, risk history, notes, inline phone updates for both SYN-* and IPD-* records, plus a secure patient report portal.',
    accent: 'stone',
  },
  {
    index: '06',
    icon: HeartPulse,
    title: 'Pharmacy & Role-Based RBAC',
    desc: 'MongoDB-backed medicine catalog, invoicing, Razorpay test checkout, audit logs, and strict role controls across six clinical roles.',
    accent: 'blush',
  },
]

const workflow = [
  {
    step: '01',
    title: 'Score & Explain Risk',
    desc: 'Every discharged patient receives a calibrated 30-day readmission probability alongside transparent directional drivers.',
  },
  {
    step: '02',
    title: 'Prioritize & Contact',
    desc: 'Care teams work Critical and High risk patients first via the Weekly Call List, AI Priority Queue, or Emergency Overflow Queue.',
  },
  {
    step: '03',
    title: 'Close Gaps & Guide Recovery',
    desc: 'Create follow-up plans, run CareGap scans, deliver condition-specific diet guidance, and track live alert notifications.',
  },
]

const riskBands = [
  { label: 'Critical', range: '≥ 80%', color: '#991b1b', bg: '#fef2f2', border: '#fecaca', note: 'Immediate CALL_FIRST priority' },
  { label: 'High', range: '60 – 79%', color: '#dc2626', bg: '#fef2f2', border: '#fecaca', note: 'Week 1 nurse & pharmacist call' },
  { label: 'Moderate', range: '30 – 59%', color: '#b45309', bg: '#fffbeb', border: '#fde68a', note: 'Secondary follow-up queue' },
  { label: 'Low', range: '< 30%', color: '#15803d', bg: '#f0fdf4', border: '#bbf7d0', note: 'Routine discharge monitoring' },
]

// Public landing page shown before login/register while keeping all authenticated routes untouched.
export function HomeLandingPage() {
  const [soundOn, setSoundOn] = useState(false)
  const audioCtxRef = useRef<AudioContext | null>(null)
  const intervalRef = useRef<number | null>(null)

  // Synthesize an audible stethoscope-style "lub-dub" heartbeat tuned for laptop & phone speakers.
  function playLubDub(ctx: AudioContext) {
    const now = ctx.currentTime
    const triggerThump = (offset: number, startFreq: number, endFreq: number, peakGain: number, duration: number) => {
      // Main warm thump (audible on small speakers via 110-160Hz body)
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'triangle'
      osc.frequency.setValueAtTime(startFreq, now + offset)
      osc.frequency.exponentialRampToValueAtTime(endFreq, now + offset + duration)
      gain.gain.setValueAtTime(0.0001, now + offset)
      gain.gain.exponentialRampToValueAtTime(peakGain, now + offset + 0.015)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + duration)

      const filter = ctx.createBiquadFilter()
      filter.type = 'lowpass'
      filter.frequency.setValueAtTime(340, now + offset)

      osc.connect(filter)
      filter.connect(gain)
      gain.connect(ctx.destination)
      osc.start(now + offset)
      osc.stop(now + offset + duration + 0.02)

      // Subtle deeper sub-pulse for fullness
      const sub = ctx.createOscillator()
      const subGain = ctx.createGain()
      sub.type = 'sine'
      sub.frequency.setValueAtTime(startFreq * 0.65, now + offset)
      sub.frequency.exponentialRampToValueAtTime(36, now + offset + duration)
      subGain.gain.setValueAtTime(0.0001, now + offset)
      subGain.gain.exponentialRampToValueAtTime(peakGain * 0.8, now + offset + 0.018)
      subGain.gain.exponentialRampToValueAtTime(0.0001, now + offset + duration)
      sub.connect(subGain)
      subGain.connect(ctx.destination)
      sub.start(now + offset)
      sub.stop(now + offset + duration + 0.02)
    }

    triggerThump(0, 155, 52, 0.55, 0.17)     // lub
    triggerThump(0.24, 125, 46, 0.38, 0.14)  // dub
  }

  function startHeartbeatLoop(ctx: AudioContext) {
    if (intervalRef.current) window.clearInterval(intervalRef.current)
    playLubDub(ctx)
    intervalRef.current = window.setInterval(() => {
      if (audioCtxRef.current && audioCtxRef.current.state === 'running') {
        playLubDub(audioCtxRef.current)
      }
    }, 1150)
  }

  function toggleSound() {
    if (soundOn) {
      if (intervalRef.current) {
        window.clearInterval(intervalRef.current)
        intervalRef.current = null
      }
      setSoundOn(false)
      return
    }
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    if (!AudioCtx) return
    if (!audioCtxRef.current || audioCtxRef.current.state === 'closed') {
      audioCtxRef.current = new AudioCtx()
    }
    const ctx = audioCtxRef.current
    setSoundOn(true)
    if (ctx.state === 'suspended') {
      void ctx.resume().then(() => startHeartbeatLoop(ctx))
    } else {
      startHeartbeatLoop(ctx)
    }
  }

  useEffect(() => {
    return () => {
      if (intervalRef.current) window.clearInterval(intervalRef.current)
      if (audioCtxRef.current && audioCtxRef.current.state !== 'closed') {
        void audioCtxRef.current.close()
      }
    }
  }, [])

  return (
    <div className="home-landing-shell">
      <header className="home-landing-nav">
        <div className="home-landing-nav-inner">
          <Link href="/" className="brand-lockup">
            <span className="brand-symbol">
              <img src="/logo.png" alt="ReadmitAI logo" className="brand-logo-img" />
            </span>
            <span className="brand-type">
              <span style={{ color: '#dc2626' }}>re</span>admit<span style={{ color: '#18181b' }}>AI</span>
            </span>
          </Link>

          <nav className="home-landing-links" aria-label="Home navigation">
            <a href="#features">Features</a>
            <a href="#workflow">How it works</a>
            <a href="#risk-bands">Risk bands</a>
            <a href="#safety">Clinical safety</a>
          </nav>

          <div className="home-landing-cta">
            <Link href="/login" className="secondary-button">Sign in</Link>
            <Link href="/register" className="primary-button">
              Create account <ArrowRight size={15} />
            </Link>
          </div>
        </div>
      </header>

      <main className="home-landing-main">
        {/* 3D Hero Section */}
        <section className="home-hero-grid">
          <div className="home-hero-copy">
            <span className="helix-pill-badge">
              <Activity size={14} /> Precision Care Intelligence Platform
            </span>
            <h1>
              Predict Readmissions.
              <br />
              <span>Coordinate Smarter</span>
              <br />
              Recovery.
            </h1>
            <p>
              ReadmitAI brings calibrated 30-day readmission predictions, SHAP explainability, weekly
              Top-50 outreach queues, emergency overflow triage, and disease-based post-discharge diet
              plans into one unified 3D clinical workspace.
            </p>
            <div className="helix-hero-cta">
              <Link href="/register" className="primary-button">
                Create account <ArrowRight size={15} />
              </Link>
              <Link href="/login" className="secondary-button">
                Sign in to workspace
              </Link>
            </div>
            <div className="home-hero-stats">
              <div>
                <strong>50 / wk</strong>
                <span>Routine Outreach Cap</span>
              </div>
              <div>
                <strong>6 Roles</strong>
                <span>Enforced RBAC</span>
              </div>
              <div>
                <strong>24 / 7</strong>
                <span>Emergency Overflow</span>
              </div>
            </div>
          </div>

          <div className="home-hero-visual">
            <div className="home-pulse-ring home-pulse-ring-1" aria-hidden="true" />
            <div className="home-pulse-ring home-pulse-ring-2" aria-hidden="true" />
            <div className="home-heart-stage" aria-hidden="true" />
            <button
              type="button"
              className="home-float-pill home-float-top"
              onClick={toggleSound}
              title={soundOn ? 'Mute heartbeat sound' : 'Play heartbeat sound'}
              style={{ cursor: 'pointer', textAlign: 'left' }}
            >
              <span className="home-dot-crimson" />
              <div>
                <b>Live Cardiac Rhythm · 72 BPM</b>
                <small>{soundOn ? 'Sound on · click to mute' : 'Click to hear heartbeat'}</small>
              </div>
              {soundOn ? <Volume2 size={16} style={{ color: '#e11d48', marginLeft: '4px' }} /> : <VolumeX size={16} style={{ color: '#64748b', marginLeft: '4px' }} />}
            </button>
            <div className="home-float-pill home-float-bottom">
              <Stethoscope size={16} />
              <div>
                <b>Post-Discharge Diet &amp; CareGap</b>
                <small>Auto-tailored by patient disease</small>
              </div>
            </div>
          </div>
        </section>

        {/* Core Platform Capabilities */}
        <section id="features" className="home-section">
          <div className="home-section-head">
            <span className="eyebrow">PLATFORM CAPABILITIES</span>
            <h2>Everything your care team needs after discharge</h2>
            <p>Built with Next.js 16, FastAPI, MongoDB, and calibrated machine learning pipelines.</p>
          </div>
          <div className="home-bento-grid">
            {features.map(({ index, icon: Icon, title, desc, accent }) => (
              <article key={index} className={`home-feature-card home-accent-${accent}`}>
                <div className="home-feature-top">
                  <span className="home-feature-icon"><Icon size={18} /></span>
                  <span className="home-feature-index">{index}</span>
                </div>
                <h3>{title}</h3>
                <p>{desc}</p>
              </article>
            ))}
          </div>
        </section>

        {/* Risk Bands */}
        <section id="risk-bands" className="home-section">
          <div className="home-section-head">
            <span className="eyebrow">CALIBRATED RISK STRATIFICATION</span>
            <h2>Clear, consistent risk bands everywhere</h2>
            <p>Every patient directory row, weekly call list entry, and AI priority item shares the same thresholds.</p>
          </div>
          <div className="home-risk-grid">
            {riskBands.map((band) => (
              <div key={band.label} className="home-risk-card">
                <span
                  className="home-risk-pill"
                  style={{ background: band.bg, color: band.color, border: `1px solid ${band.border}` }}
                >
                  {band.label}
                </span>
                <strong style={{ color: band.color }}>{band.range}</strong>
                <p>{band.note}</p>
              </div>
            ))}
          </div>
        </section>

        {/* 3-Step Clinical Workflow */}
        <section id="workflow" className="home-section">
          <div className="home-section-head">
            <span className="eyebrow">HOW IT WORKS</span>
            <h2>From hospital discharge to closed care gaps</h2>
          </div>
          <div className="home-workflow-grid">
            {workflow.map((item) => (
              <div key={item.step} className="home-step-card">
                <span className="home-step-num">{item.step}</span>
                <h3>{item.title}</h3>
                <p>{item.desc}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Clinical Safety & CTA Banner */}
        <section id="safety" className="home-cta-banner">
          <div>
            <span className="helix-pill-badge" style={{ marginBottom: '12px' }}>
              <ShieldCheck size={14} /> Synthetic Prototype · Audit Logged
            </span>
            <h2>Ready to explore ReadmitAI?</h2>
            <p>
              Create a clinician, care-team, or patient account to test risk scoring, weekly outreach
              prioritization, CareGap scans, and post-discharge diet plans. Model scores are statistical
              estimates using synthetic data and are not for clinical use.
            </p>
          </div>
          <div className="helix-hero-cta" style={{ marginBottom: 0 }}>
            <Link href="/register" className="primary-button">
              Create account <ArrowRight size={15} />
            </Link>
            <Link href="/login" className="secondary-button">
              Sign in
            </Link>
          </div>
        </section>
      </main>
    </div>
  )
}
