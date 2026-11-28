import { useState, useCallback } from 'react'
import { WifiOff, ShieldAlert, AlertTriangle, Megaphone } from 'lucide-react'
import api from '../api'
import { useVisibilityPolling } from '../hooks/useVisibilityPolling'

export default function ConnectionBanner() {
  const [status, setStatus] = useState({ ok: true, checking: true })
  const [platform, setPlatform] = useState({
    maintenance_mode: false,
    kill_switch_active: false,
    announcement: { enabled: false, level: 'info', text: '' },
  })
  const [dismissedConn, setDismissedConn] = useState(false)
  const [dismissedAnnouncement, setDismissedAnnouncement] = useState('')

  const checkAll = useCallback(async () => {
    const [health, plat] = await Promise.all([
      api.checkHealth(),
      api.get('/api/platform/status', { timeout: 5000 }).catch(() => null),
    ])
    setStatus({ ...health, checking: false })
    if (plat && typeof plat === 'object') {
      setPlatform({
        maintenance_mode: Boolean(plat.maintenance_mode),
        kill_switch_active: Boolean(plat.kill_switch_active),
        announcement: plat.announcement || { enabled: false, level: 'info', text: '' },
      })
    }
  }, [])

  useVisibilityPolling(checkAll, 30000, true)

  const showOffline = !status.checking && !status.ok && !dismissedConn
  const showKillSwitch = platform.kill_switch_active
  const showMaintenance = !showKillSwitch && platform.maintenance_mode
  const annText = platform.announcement?.enabled ? (platform.announcement.text || '').trim() : ''
  const showAnnouncement = Boolean(annText) && dismissedAnnouncement !== annText

  if (!showOffline && !showKillSwitch && !showMaintenance && !showAnnouncement) {
    return null
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column' }}>
      {showKillSwitch && (
        <div style={{
          background: 'rgba(244, 63, 94, 0.14)',
          borderBottom: '1px solid rgba(244, 63, 94, 0.35)',
          padding: '8px 24px',
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
          fontSize: '12px',
          color: '#fda4af',
          fontWeight: 600,
        }}>
          <ShieldAlert size={15} color="#f43f5e" />
          <span>Emergency Kill Switch Active — All automated and manual trade executions are paused by platform administration.</span>
        </div>
      )}

      {showMaintenance && (
        <div style={{
          background: 'rgba(245, 158, 11, 0.1)',
          borderBottom: '1px solid rgba(245, 158, 11, 0.28)',
          padding: '8px 24px',
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
          fontSize: '12px',
          color: '#fcd34d',
          fontWeight: 600,
        }}>
          <AlertTriangle size={15} color="#f59e0b" />
          <span>Scheduled Maintenance — New bot starts and manual orders are temporarily paused.</span>
        </div>
      )}

      {showAnnouncement && (
        <div style={{
          background: platform.announcement.level === 'critical'
            ? 'rgba(244, 63, 94, 0.1)'
            : platform.announcement.level === 'warn'
            ? 'rgba(245, 158, 11, 0.08)'
            : 'rgba(56, 189, 248, 0.08)',
          borderBottom: '1px solid rgba(148, 163, 184, 0.16)',
          padding: '8px 24px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          fontSize: '12px',
          color: '#e2e8f0',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Megaphone
              size={14}
              color={
                platform.announcement.level === 'critical'
                  ? '#f43f5e'
                  : platform.announcement.level === 'warn'
                  ? '#f59e0b'
                  : '#38bdf8'
              }
            />
            <span>{annText}</span>
          </div>
          <button
            type="button"
            onClick={() => setDismissedAnnouncement(annText)}
            style={{
              background: 'none',
              border: 'none',
              color: '#94a3b8',
              cursor: 'pointer',
              fontSize: '12px',
              padding: '2px 6px',
            }}
          >
            Dismiss
          </button>
        </div>
      )}

      {showOffline && (
        <div style={{
          background: 'rgba(245, 158, 11, 0.06)',
          borderBottom: '1px solid rgba(245, 158, 11, 0.15)',
          padding: '8px 24px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <WifiOff size={15} color="#f59e0b" />
            <span style={{ color: '#fbbf24', fontSize: '12px', fontWeight: '500' }}>
              Trading engine unreachable
            </span>
            <span style={{ color: '#64748b', fontSize: '12px' }}>
              {import.meta.env.DEV ? (
                <>
                  — Start local dev server:{' '}
                  <code style={{
                    background: '#131722',
                    padding: '2px 6px',
                    borderRadius: '4px',
                    fontSize: '11px',
                    color: '#94a3b8',
                  }}>cd backend && uvicorn main:app --port 8002 --reload</code>
                </>
              ) : (
                '— Live broker quotes and bot controls will resume once the backend reconnects.'
              )}
            </span>
          </div>
          <button
            type="button"
            onClick={() => setDismissedConn(true)}
            style={{
              background: 'none',
              border: 'none',
              color: '#64748b',
              cursor: 'pointer',
              fontSize: '12px',
              padding: '2px 6px',
            }}
          >
            Dismiss
          </button>
        </div>
      )}
    </div>
  )
}
