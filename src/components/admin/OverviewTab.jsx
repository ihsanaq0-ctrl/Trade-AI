import React, { useState, useEffect, useMemo } from 'react'
import { ShieldAlert, Power, Save, Megaphone, Sliders, Server, Users, Bot, Activity } from 'lucide-react'
import api from '../../api'
import { useToast } from '../../hooks/useToast'
import { S } from './adminStyles'

export default function OverviewTab({ overview, headers, onRefresh }) {
  const toast = useToast()
  const cfg = useMemo(() => overview?.platform_settings || {}, [overview?.platform_settings])
  const metrics = useMemo(() => overview?.metrics || {}, [overview?.metrics])
  const terminal = useMemo(() => overview?.terminal || {}, [overview?.terminal])

  const [confirmStopText, setConfirmStopText] = useState('')
  const [killReason, setKillReason] = useState('')
  const [togglingKill, setTogglingKill] = useState(false)

  const [maintenance, setMaintenance] = useState(Boolean(cfg.maintenance_mode))
  const [maxLot, setMaxLot] = useState(String(cfg.global_max_lot ?? 10.0))
  const [freeLimit, setFreeLimit] = useState(String(cfg.plan_limits?.free ?? 1))
  const [proLimit, setProLimit] = useState(String(cfg.plan_limits?.pro ?? 3))
  const [eliteLimit, setEliteLimit] = useState(String(cfg.plan_limits?.elite ?? 99))
  const [annEnabled, setAnnEnabled] = useState(Boolean(cfg.announcement_enabled))
  const [annLevel, setAnnLevel] = useState(cfg.announcement_level || 'info')
  const [annText, setAnnText] = useState(cfg.announcement_text || '')
  const [configReason, setConfigReason] = useState('')
  const [savingCfg, setSavingCfg] = useState(false)

  useEffect(() => {
    setMaintenance(Boolean(cfg.maintenance_mode))
    setMaxLot(String(cfg.global_max_lot ?? 10.0))
    setFreeLimit(String(cfg.plan_limits?.free ?? 1))
    setProLimit(String(cfg.plan_limits?.pro ?? 3))
    setEliteLimit(String(cfg.plan_limits?.elite ?? 99))
    setAnnEnabled(Boolean(cfg.announcement_enabled))
    setAnnLevel(cfg.announcement_level || 'info')
    setAnnText(cfg.announcement_text || '')
  }, [cfg])

  const killActive = Boolean(cfg.kill_switch_active)

  const handleKillSwitch = async (enable) => {
    if (enable && confirmStopText.trim().toUpperCase() !== 'STOP ALL') {
      toast.error('Type STOP ALL in the confirmation field first')
      return
    }
    setTogglingKill(true)
    try {
      const res = await api.post(
        '/api/admin/kill-switch',
        {
          active: enable,
          confirm_text: enable ? confirmStopText : '',
          reason: killReason.trim() || (enable ? 'Emergency manual kill switch' : 'Operations resumed'),
        },
        { headers }
      )
      toast.success(
        enable
          ? `Kill Switch Activated — stopped ${res.stopped_db_rows || 0} running bot(s)`
          : 'Kill Switch Disabled — trading resumed'
      )
      setConfirmStopText('')
      setKillReason('')
      await onRefresh()
    } catch (e) {
      toast.error(e.message)
    } finally {
      setTogglingKill(false)
    }
  }

  const handleSaveSettings = async (e) => {
    e.preventDefault()
    setSavingCfg(true)
    try {
      await api.fetch('/api/admin/platform-settings', {
        method: 'PATCH',
        headers,
        body: JSON.stringify({
          maintenance_mode: maintenance,
          global_max_lot: Math.max(0.01, Number(maxLot) || 10.0),
          plan_limits: {
            free: Math.max(0, parseInt(freeLimit, 10) || 1),
            pro: Math.max(1, parseInt(proLimit, 10) || 3),
            elite: Math.max(1, parseInt(eliteLimit, 10) || 99),
          },
          announcement_enabled: annEnabled,
          announcement_level: annLevel,
          announcement_text: annText.trim(),
          reason: configReason.trim() || 'Updated platform settings from Ops Console',
        }),
      })
      toast.success('Platform settings saved & broadcast to active workers')
      setConfigReason('')
      await onRefresh()
    } catch (e) {
      toast.error(e.message)
    } finally {
      setSavingCfg(false)
    }
  }

  return (
    <div>
      {/* O(1) Global KPI Grid */}
      <div style={S.grid4}>
        <div style={S.statCard}>
          <div style={S.statLabel}><Users size={12} style={{ verticalAlign: 'middle' }} /> Total Users</div>
          <div style={S.statValue}>{metrics.total_users ?? 0}</div>
          <div style={S.statSub}>
            Pro: {metrics.pro_users ?? 0} · Elite: {metrics.elite_users ?? 0} · Suspended: {metrics.suspended_users ?? 0}
          </div>
        </div>
        <div style={S.statCard}>
          <div style={S.statLabel}><Bot size={12} style={{ verticalAlign: 'middle' }} /> Active Bots</div>
          <div style={{ ...S.statValue, color: '#00ff88' }}>
            {metrics.running_bots_memory ?? 0} <span style={{ fontSize: 13, color: '#6b7a8d' }}>/ {metrics.running_bots_db ?? 0} DB</span>
          </div>
          <div style={S.statSub}>Total configured: {metrics.total_bots ?? 0} · Accounts linked: {metrics.connected_accounts ?? 0}</div>
        </div>
        <div style={S.statCard}>
          <div style={S.statLabel}><Activity size={12} style={{ verticalAlign: 'middle' }} /> Trade Volume</div>
          <div style={S.statValue}>{metrics.trades_24h ?? 0} <span style={{ fontSize: 13, color: '#6b7a8d' }}>/ 24h</span></div>
          <div style={S.statSub}>Open positions: {metrics.open_trades ?? 0} · Active subs: {metrics.active_subscriptions ?? 0}</div>
        </div>
        <div style={S.statCard}>
          <div style={S.statLabel}><Server size={12} style={{ verticalAlign: 'middle' }} /> MT5 Terminal Host</div>
          <div style={{ ...S.statValue, fontSize: 18, color: terminal.connected ? '#34d399' : '#f59e0b' }}>
            {terminal.connected ? `#${terminal.login}` : 'Offline / Disconnected'}
          </div>
          <div style={S.statSub}>
            {terminal.connected
              ? `${terminal.server || 'Broker'} · $${Number(terminal.balance || 0).toLocaleString()} · Algo ${terminal.trade_allowed ? 'ON' : 'OFF'}`
              : 'Waiting for MT5 Desktop terminal sync'}
          </div>
        </div>
      </div>

      {/* Emergency Kill Switch Card */}
      <div style={{
        ...S.card,
        borderColor: killActive ? 'rgba(244, 63, 94, 0.6)' : 'rgba(244, 63, 94, 0.22)',
        background: killActive ? 'rgba(244, 63, 94, 0.08)' : '#0d1117',
      }}>
        <h2 style={{ ...S.cardTitle, color: '#fda4af' }}>
          <ShieldAlert size={18} color="#f43f5e" />
          Global Emergency Kill Switch ({killActive ? 'ACTIVE — TRADING HALTED' : 'Armed / Ready'})
        </h2>
        <p style={S.cardHint}>
          Immediately halts every running bot in memory and PostgreSQL, and blocks all automated and manual order execution across all customers.
        </p>
        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            style={{ ...S.input, maxWidth: '280px' }}
            placeholder="Audit reason (e.g., Broker outage / CPI spike)"
            value={killReason}
            onChange={e => setKillReason(e.target.value)}
          />
          {!killActive && (
            <input
              style={{ ...S.input, maxWidth: '200px', borderColor: 'rgba(244, 63, 94, 0.4)' }}
              placeholder="Type STOP ALL to confirm"
              value={confirmStopText}
              onChange={e => setConfirmStopText(e.target.value)}
            />
          )}
          {killActive ? (
            <button
              type="button"
              style={S.successBtn}
              disabled={togglingKill}
              onClick={() => handleKillSwitch(false)}
            >
              <Power size={14} />
              {togglingKill ? 'Resuming...' : 'Disable Kill Switch & Resume Platform'}
            </button>
          ) : (
            <button
              type="button"
              style={{ ...S.dangerBtn, background: '#e11d48', color: '#fff', borderColor: '#f43f5e' }}
              disabled={togglingKill}
              onClick={() => handleKillSwitch(true)}
            >
              <ShieldAlert size={14} />
              {togglingKill ? 'Stopping All Bots...' : 'TRIGGER EMERGENCY STOP ALL'}
            </button>
          )}
        </div>
      </div>

      {/* Platform Guardrails & Global Announcement */}
      <form style={S.card} onSubmit={handleSaveSettings}>
        <h2 style={S.cardTitle}><Sliders size={17} color="#00d4ff" /> Platform Guardrails, Limits & Banner</h2>
        <p style={S.cardHint}>
          Stored in PostgreSQL (`platform_settings`) and shared across backend workers with sub-5s cache synchronization.
        </p>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '14px', marginBottom: '18px' }}>
          <div>
            <label style={S.label}>Maintenance Mode</label>
            <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', cursor: 'pointer', color: '#e2e8f0' }}>
              <input type="checkbox" checked={maintenance} onChange={e => setMaintenance(e.target.checked)} />
              Pause new bot starts & manual orders
            </label>
          </div>
          <div>
            <label style={S.label}>Global Max Lot Cap (per order)</label>
            <input type="number" step="0.01" min="0.01" max="100" style={S.input} value={maxLot} onChange={e => setMaxLot(e.target.value)} />
          </div>
          <div>
            <label style={S.label}>Free / Pro / Elite Max Bots</label>
            <div style={{ display: 'flex', gap: '6px' }}>
              <input type="number" min="0" style={S.input} title="Free" value={freeLimit} onChange={e => setFreeLimit(e.target.value)} />
              <input type="number" min="1" style={S.input} title="Pro" value={proLimit} onChange={e => setProLimit(e.target.value)} />
              <input type="number" min="1" style={S.input} title="Elite" value={eliteLimit} onChange={e => setEliteLimit(e.target.value)} />
            </div>
          </div>
        </div>

        <div style={{ borderTop: '1px solid #161f2e', paddingTop: '16px', marginBottom: '16px' }}>
          <h3 style={{ ...S.cardTitle, fontSize: '14px', marginBottom: '10px' }}>
            <Megaphone size={15} color="#38bdf8" /> Global Announcement Banner
          </h3>
          <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', cursor: 'pointer' }}>
              <input type="checkbox" checked={annEnabled} onChange={e => setAnnEnabled(e.target.checked)} />
              Visible to all users
            </label>
            <select style={S.select} value={annLevel} onChange={e => setAnnLevel(e.target.value)}>
              <option value="info">Info (Blue)</option>
              <option value="warn">Warning (Amber)</option>
              <option value="critical">Critical (Red)</option>
            </select>
            <input
              style={{ ...S.input, flex: 1, minWidth: '240px' }}
              placeholder="e.g., Scheduled MT5 server restart Sunday at 01:00 UTC"
              value={annText}
              onChange={e => setAnnText(e.target.value)}
            />
          </div>
        </div>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
          <input
            style={{ ...S.input, maxWidth: '320px' }}
            placeholder="Audit reason (optional)"
            value={configReason}
            onChange={e => setConfigReason(e.target.value)}
          />
          <button type="submit" style={S.primaryBtn} disabled={savingCfg}>
            <Save size={15} />
            {savingCfg ? 'Saving...' : 'Save Platform Settings'}
          </button>
        </div>
      </form>
    </div>
  )
}
