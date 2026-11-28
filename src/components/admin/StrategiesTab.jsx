import React, { useState, useEffect, useCallback } from 'react'
import { Plus, Trash2, Play, Power } from 'lucide-react'
import api from '../../api'
import { useToast } from '../../hooks/useToast'
import { S } from './adminStyles'

export default function StrategiesTab({ headers, onRefreshOverview }) {
  const toast = useToast()
  const [strategies, setStrategies] = useState([])
  const [loading, setLoading] = useState(true)
  const [name, setName] = useState('')
  const [code, setCode] = useState('')
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testPair, setTestPair] = useState('EURUSD')
  const [useLiveCandles, setUseLiveCandles] = useState(false)
  const [testResult, setTestResult] = useState(null)
  const [removing, setRemoving] = useState(null)
  const [toggling, setToggling] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const list = await api.get('/api/admin/strategies', { headers })
      setStrategies(Array.isArray(list) ? list : [])
    } catch (e) {
      toast.error(e.message)
    } finally {
      setLoading(false)
    }
  }, [headers, toast])

  useEffect(() => {
    load()
  }, [load])

  const handleDryRun = async () => {
    if (!code.trim()) {
      toast.error('Paste strategy code first to run sandbox verification')
      return
    }
    setTesting(true)
    setTestResult(null)
    try {
      const res = await api.post(
        '/api/admin/strategies/test',
        { code, pair: testPair, timeframe: 'H1', use_live_candles: useLiveCandles },
        { headers }
      )
      setTestResult(res)
      if (res.valid) toast.success(`Sandbox verification passed in ${res.elapsed_ms}ms`)
      else toast.error(res.error || 'Sandbox verification failed')
    } catch (e) {
      toast.error(e.message)
    } finally {
      setTesting(false)
    }
  }

  const handleAdd = async (e) => {
    e.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) { toast.error('Strategy name is required'); return }
    if (!code.trim()) { toast.error('Paste your strategy code first'); return }
    setSaving(true)
    try {
      await api.post('/api/admin/strategies', { name: trimmed, code }, { headers })
      toast.success(`Strategy "${trimmed}" added`)
      setName('')
      setCode('')
      setTestResult(null)
      await load()
    } catch (err) {
      toast.error(err.message)
    } finally {
      setSaving(false)
    }
  }

  const handleToggle = async (s) => {
    const nextEnabled = Boolean(s.disabled)
    setToggling(s.name)
    try {
      await api.post(
        `/api/admin/strategies/${s.name}/toggle`,
        { enabled: nextEnabled, reason: nextEnabled ? 'Enabled via Ops Console' : 'Disabled via Ops Console' },
        { headers }
      )
      toast.success(`${s.name} ${nextEnabled ? 'enabled' : 'disabled'}`)
      await Promise.all([load(), onRefreshOverview()])
    } catch (e) {
      toast.error(e.message)
    } finally {
      setToggling(null)
    }
  }

  const handleRemove = async (s) => {
    if (!window.confirm(`Remove custom strategy "${s.name}"?`)) return
    setRemoving(s.id)
    try {
      await api.del(`/api/admin/strategies/${s.id}`, { headers })
      toast.success(`Strategy "${s.name}" removed`)
      await load()
    } catch (err) {
      toast.error(err.message)
    } finally {
      setRemoving(null)
    }
  }

  return (
    <div>
      {/* Add & Dry-Run Sandbox Test */}
      <form style={S.card} onSubmit={handleAdd}>
        <h2 style={S.cardTitle}>Deploy & Sandbox-Test Custom Strategy</h2>
        <p style={S.cardHint}>
          Submitted code is AST-validated and runs inside an isolated <code>python -I</code> subprocess with stripped env secrets and a 5s timeout.
        </p>

        <div style={{ marginBottom: 14 }}>
          <label style={S.label}>Strategy Name (snake_case)</label>
          <input
            style={{ ...S.input, maxWidth: 320 }}
            value={name}
            onChange={e => setName(e.target.value)}
            placeholder="mean_reversion"
            spellCheck={false}
          />
        </div>

        <div style={{ marginBottom: 14 }}>
          <label style={S.label}>Strategy Code</label>
          <textarea
            style={S.textarea}
            value={code}
            onChange={e => setCode(e.target.value)}
            placeholder="# Define a class with async def analyze(self, pair, candles, config):"
            spellCheck={false}
          />
        </div>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
          <button type="submit" style={S.primaryBtn} disabled={saving}>
            <Plus size={15} /> {saving ? 'Publishing...' : 'Publish Strategy'}
          </button>
          <button type="button" style={S.secondaryBtn} disabled={testing} onClick={handleDryRun}>
            <Play size={14} /> {testing ? 'Running Sandbox...' : 'Dry-Run Sandbox Test'}
          </button>
          <select style={S.select} value={testPair} onChange={e => setTestPair(e.target.value)}>
            <option value="EURUSD">EURUSD</option>
            <option value="XAUUSD">XAUUSD</option>
            <option value="BTCUSD">BTCUSD</option>
            <option value="USDJPY">USDJPY</option>
          </select>
          <label style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: 12.5, color: '#94a3b8', cursor: 'pointer' }}>
            <input type="checkbox" checked={useLiveCandles} onChange={e => setUseLiveCandles(e.target.checked)} />
            Use live MT5 candles (when synced)
          </label>
        </div>

        {testResult && (
          <pre style={{
            marginTop: '14px',
            padding: '12px',
            borderRadius: '8px',
            background: '#010409',
            border: `1px solid ${testResult.valid ? 'rgba(16, 185, 129, 0.35)' : 'rgba(244, 63, 94, 0.35)'}`,
            color: testResult.valid ? '#a7f3d0' : '#fda4af',
            fontSize: '12px',
            overflowX: 'auto',
          }}>
            {JSON.stringify(testResult, null, 2)}
          </pre>
        )}
      </form>

      {/* Feature Flags & Catalog */}
      <div style={S.card}>
        <h2 style={S.cardTitle}>Strategy Catalog & Feature Flags</h2>
        <p style={S.cardHint}>Disable any strategy platform-wide immediately without code deployment.</p>

        <div style={S.tableWrap}>
          <table style={S.table}>
            <thead>
              <tr>
                <th style={S.th}>Name</th>
                <th style={S.th}>Title</th>
                <th style={S.th}>Source</th>
                <th style={S.th}>State</th>
                <th style={S.th}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={5} style={S.td}>Loading strategies...</td></tr>
              ) : strategies.map(s => (
                <tr key={s.id || s.name}>
                  <td style={S.td}><code style={{ color: '#e2e8f0' }}>{s.name}</code></td>
                  <td style={S.td}>{s.title}</td>
                  <td style={S.td}>
                    <span style={S.tag(s.source === 'builtin' ? '#1e2d3d' : '#00d4ff22', s.source === 'builtin' ? '#94a3b8' : '#00d4ff')}>
                      {s.source === 'builtin' ? 'Built-in' : 'Custom'}
                    </span>
                  </td>
                  <td style={S.td}>
                    <span style={S.tag(
                      s.disabled ? 'rgba(245, 158, 11, 0.16)' : 'rgba(16, 185, 129, 0.16)',
                      s.disabled ? '#fbbf24' : '#34d399'
                    )}>
                      {s.disabled ? 'Disabled' : 'Enabled'}
                    </span>
                  </td>
                  <td style={S.td}>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button
                        type="button"
                        style={s.disabled ? S.successBtn : S.secondaryBtn}
                        disabled={toggling === s.name}
                        onClick={() => handleToggle(s)}
                      >
                        <Power size={12} /> {s.disabled ? 'Enable' : 'Disable'}
                      </button>
                      {s.source === 'custom' && (
                        <button type="button" style={S.dangerBtn} disabled={removing === s.id} onClick={() => handleRemove(s)}>
                          <Trash2 size={12} /> Remove
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
