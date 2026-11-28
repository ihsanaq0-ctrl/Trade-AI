import React, { useState, useEffect, useCallback, useMemo } from 'react'
import { ShieldCheck, Users, Bot, Code2, Clock, Activity, RefreshCw, AlertCircle } from 'lucide-react'
import api from '../api'
import { S } from '../components/admin/adminStyles'
import OverviewTab from '../components/admin/OverviewTab'
import UsersLicensesTab from '../components/admin/UsersLicensesTab'
import BotsTradesTab from '../components/admin/BotsTradesTab'
import StrategiesTab from '../components/admin/StrategiesTab'
import AuditLogTab from '../components/admin/AuditLogTab'

const TABS = [
  { id: 'overview', label: 'Overview & Safety', icon: Activity },
  { id: 'users', label: 'Users & Licenses', icon: Users },
  { id: 'bots', label: 'Bots & Trades', icon: Bot },
  { id: 'strategies', label: 'Strategies & Sandbox', icon: Code2 },
  { id: 'audit', label: 'Audit Log', icon: Clock },
]

export default function Admin({ session }) {
  const [activeTab, setActiveTab] = useState('overview')
  const [overview, setOverview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const headers = useMemo(
    () => (session?.access_token ? { Authorization: `Bearer ${session.access_token}` } : {}),
    [session?.access_token]
  )

  const loadOverview = useCallback(async () => {
    if (!session?.access_token) return
    try {
      const data = await api.get('/api/admin/overview', { headers })
      setOverview(data)
      setError(null)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }, [session?.access_token, headers])

  useEffect(() => {
    loadOverview()
  }, [loadOverview])

  return (
    <div style={S.container}>
      <div style={S.headerRow}>
        <div>
          <h1 style={S.title}>
            <ShieldCheck size={24} color="#38bdf8" /> Operations Console
          </h1>
          <p style={S.subtitle}>
            Zero-trust platform control plane — kill switch, guardrails, RBAC users, licenses, fleet monitor, and audit logs.
          </p>
        </div>
        <button type="button" style={S.secondaryBtn} onClick={loadOverview}>
          <RefreshCw size={14} /> Refresh Metrics
        </button>
      </div>

      {error && (
        <div style={{
          ...S.card,
          borderColor: 'rgba(244, 63, 94, 0.35)',
          background: 'rgba(244, 63, 94, 0.08)',
          display: 'flex',
          alignItems: 'center',
          gap: '12px',
        }}>
          <AlertCircle size={18} color="#f43f5e" />
          <div>
            <div style={{ color: '#fda4af', fontWeight: 600, fontSize: 13 }}>Operations Console Error</div>
            <div style={{ color: '#94a3b8', fontSize: 12 }}>{error}</div>
          </div>
        </div>
      )}

      <div style={S.tabBar}>
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            style={S.tabBtn(activeTab === id)}
            onClick={() => setActiveTab(id)}
          >
            <Icon size={15} />
            {label}
          </button>
        ))}
      </div>

      {loading && !overview ? (
        <p style={{ color: '#94a3b8', fontSize: 13 }}>Loading operations telemetry...</p>
      ) : (
        <>
          {activeTab === 'overview' && (
            <OverviewTab overview={overview} headers={headers} onRefresh={loadOverview} />
          )}
          {activeTab === 'users' && (
            <UsersLicensesTab
              headers={headers}
              currentUserId={session?.user?.id}
              onRefreshOverview={loadOverview}
            />
          )}
          {activeTab === 'bots' && (
            <BotsTradesTab headers={headers} onRefreshOverview={loadOverview} />
          )}
          {activeTab === 'strategies' && (
            <StrategiesTab headers={headers} onRefreshOverview={loadOverview} />
          )}
          {activeTab === 'audit' && (
            <AuditLogTab headers={headers} />
          )}
        </>
      )}
    </div>
  )
}
