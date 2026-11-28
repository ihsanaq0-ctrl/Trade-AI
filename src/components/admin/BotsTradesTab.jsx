import React, { useState, useEffect, useCallback } from 'react'
import { Square, RefreshCw } from 'lucide-react'
import api from '../../api'
import { useToast } from '../../hooks/useToast'
import { S } from './adminStyles'

export default function BotsTradesTab({ headers, onRefreshOverview }) {
  const toast = useToast()

  // Bots
  const [bots, setBots] = useState([])
  const [botsTotal, setBotsTotal] = useState(0)
  const [botPage, setBotPage] = useState(1)
  const [botStatusFilter, setBotStatusFilter] = useState('')
  const [stoppingId, setStoppingId] = useState(null)

  // Trades
  const [trades, setTrades] = useState([])
  const [tradesTotal, setTradesTotal] = useState(0)
  const [tradePage, setTradePage] = useState(1)
  const [tradeStatusFilter, setTradeStatusFilter] = useState('')
  const [tradeSymbolFilter, setTradeSymbolFilter] = useState('')

  const loadBots = useCallback(async () => {
    try {
      const qs = new URLSearchParams({
        page: String(botPage),
        page_size: '20',
        status: botStatusFilter,
      })
      const res = await api.get(`/api/admin/bots?${qs.toString()}`, { headers })
      setBots(Array.isArray(res?.items) ? res.items : [])
      setBotsTotal(Number(res?.total || 0))
    } catch (e) {
      toast.error(`Failed loading bots: ${e.message}`)
    }
  }, [headers, botPage, botStatusFilter, toast])

  const loadTrades = useCallback(async () => {
    try {
      const qs = new URLSearchParams({
        page: String(tradePage),
        page_size: '20',
        status: tradeStatusFilter,
        symbol: tradeSymbolFilter.trim(),
      })
      const res = await api.get(`/api/admin/trades?${qs.toString()}`, { headers })
      setTrades(Array.isArray(res?.items) ? res.items : [])
      setTradesTotal(Number(res?.total || 0))
    } catch (e) {
      toast.error(`Failed loading trades: ${e.message}`)
    }
  }, [headers, tradePage, tradeStatusFilter, tradeSymbolFilter, toast])

  useEffect(() => {
    loadBots()
  }, [loadBots])

  useEffect(() => {
    loadTrades()
  }, [loadTrades])

  const handleForceStop = async (bot) => {
    if (!window.confirm(`Force-stop bot ${bot.strategy} (${bot.pair}) owned by ${bot.owner_email}?`)) return
    setStoppingId(bot.id)
    try {
      await api.post(`/api/admin/bots/${bot.id}/stop`, { reason: 'Force stopped via Ops Console' }, { headers })
      toast.success('Bot force-stopped')
      await Promise.all([loadBots(), onRefreshOverview()])
    } catch (e) {
      toast.error(e.message)
    } finally {
      setStoppingId(null)
    }
  }

  const botPages = Math.max(1, Math.ceil(botsTotal / 20))
  const tradePages = Math.max(1, Math.ceil(tradesTotal / 20))

  return (
    <div>
      {/* Bots Table */}
      <div style={S.card}>
        <div style={S.headerRow}>
          <div>
            <h2 style={S.cardTitle}>Cross-Account Bot Fleet</h2>
            <p style={{ ...S.cardHint, marginBottom: 0 }}>Monitor active workers across users and force-stop any rogue instance immediately.</p>
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <select style={S.select} value={botStatusFilter} onChange={e => { setBotStatusFilter(e.target.value); setBotPage(1) }}>
              <option value="">All Statuses</option>
              <option value="running">Running</option>
              <option value="stopped">Stopped</option>
              <option value="error">Error</option>
            </select>
            <button type="button" style={S.secondaryBtn} onClick={loadBots}><RefreshCw size={13} /> Refresh</button>
          </div>
        </div>

        <div style={S.tableWrap}>
          <table style={S.table}>
            <thead>
              <tr>
                <th style={S.th}>Owner</th>
                <th style={S.th}>Strategy</th>
                <th style={S.th}>Pair / TF</th>
                <th style={S.th}>Lot</th>
                <th style={S.th}>Status / Runtime</th>
                <th style={S.th}>Action</th>
              </tr>
            </thead>
            <tbody>
              {bots.length === 0 ? (
                <tr><td colSpan={6} style={S.td}>No bots match the current filter.</td></tr>
              ) : bots.map(b => (
                <tr key={b.id}>
                  <td style={S.td}>
                    <div>{b.owner_email}</div>
                    <div style={{ fontSize: 11, color: '#6b7a8d' }}>{String(b.owner_plan || 'free').toUpperCase()}</div>
                  </td>
                  <td style={S.td}><code style={{ color: '#38bdf8' }}>{b.strategy}</code></td>
                  <td style={S.td}>{b.pair} · {b.timeframe}</td>
                  <td style={S.td}>{b.lot_size}</td>
                  <td style={S.td}>
                    <span style={S.tag(
                      b.status === 'running' ? 'rgba(16, 185, 129, 0.16)' : b.status === 'error' ? 'rgba(244, 63, 94, 0.16)' : '#1e2d3d',
                      b.status === 'running' ? '#34d399' : b.status === 'error' ? '#fda4af' : '#94a3b8'
                    )}>
                      {b.status}
                    </span>
                    {b.runtime?.last_message && (
                      <div style={{ fontSize: 11, color: '#94a3b8', marginTop: 4 }}>{b.runtime.last_message}</div>
                    )}
                  </td>
                  <td style={S.td}>
                    {b.status === 'running' ? (
                      <button type="button" style={S.dangerBtn} disabled={stoppingId === b.id} onClick={() => handleForceStop(b)}>
                        <Square size={12} /> {stoppingId === b.id ? 'Stopping...' : 'Force Stop'}
                      </button>
                    ) : <span style={{ color: '#475569' }}>—</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={S.paginationRow}>
          <span>{botsTotal.toLocaleString()} total bots (Page {botPage} / {botPages})</span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button type="button" style={S.secondaryBtn} disabled={botPage <= 1} onClick={() => setBotPage(p => Math.max(1, p - 1))}>Prev</button>
            <button type="button" style={S.secondaryBtn} disabled={botPage >= botPages} onClick={() => setBotPage(p => Math.min(botPages, p + 1))}>Next</button>
          </div>
        </div>
      </div>

      {/* Global Trades Feed */}
      <div style={S.card}>
        <div style={S.headerRow}>
          <div>
            <h2 style={S.cardTitle}>Platform Trades Explorer</h2>
            <p style={{ ...S.cardHint, marginBottom: 0 }}>Indexed trade stream across all customer accounts.</p>
          </div>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            <input
              style={{ ...S.input, width: '130px' }}
              placeholder="Symbol (EURUSD)"
              value={tradeSymbolFilter}
              onChange={e => { setTradeSymbolFilter(e.target.value); setTradePage(1) }}
            />
            <select style={S.select} value={tradeStatusFilter} onChange={e => { setTradeStatusFilter(e.target.value); setTradePage(1) }}>
              <option value="">All Trades</option>
              <option value="open">Open</option>
              <option value="closed">Closed</option>
            </select>
            <button type="button" style={S.secondaryBtn} onClick={loadTrades}><RefreshCw size={13} /> Refresh</button>
          </div>
        </div>

        <div style={S.tableWrap}>
          <table style={S.table}>
            <thead>
              <tr>
                <th style={S.th}>User</th>
                <th style={S.th}>Symbol</th>
                <th style={S.th}>Side / Lot</th>
                <th style={S.th}>Strategy</th>
                <th style={S.th}>Profit</th>
                <th style={S.th}>Status / Time</th>
              </tr>
            </thead>
            <tbody>
              {trades.length === 0 ? (
                <tr><td colSpan={6} style={S.td}>No trades found.</td></tr>
              ) : trades.map(t => {
                const pnl = Number(t.profit || 0)
                return (
                  <tr key={t.id}>
                    <td style={S.td}>{t.owner_email}</td>
                    <td style={S.td}><strong>{t.symbol}</strong></td>
                    <td style={S.td}>{String(t.direction || '').toUpperCase()} · {t.volume}</td>
                    <td style={S.td}><code>{t.strategy || 'manual'}</code></td>
                    <td style={{ ...S.td, color: pnl >= 0 ? '#34d399' : '#fda4af', fontWeight: 600 }}>
                      {t.profit !== null && t.profit !== undefined ? `${pnl >= 0 ? '+' : ''}$${pnl.toFixed(2)}` : '—'}
                    </td>
                    <td style={S.td}>
                      <span style={S.tag('#1e2d3d', '#cbd5e1')}>{t.status}</span>
                      <div style={{ fontSize: 11, color: '#6b7a8d', marginTop: 2 }}>
                        {t.opened_at ? new Date(t.opened_at).toLocaleString() : '—'}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>

        <div style={S.paginationRow}>
          <span>{tradesTotal.toLocaleString()} total executions (Page {tradePage} / {tradePages})</span>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button type="button" style={S.secondaryBtn} disabled={tradePage <= 1} onClick={() => setTradePage(p => Math.max(1, p - 1))}>Prev</button>
            <button type="button" style={S.secondaryBtn} disabled={tradePage >= tradePages} onClick={() => setTradePage(p => Math.min(tradePages, p + 1))}>Next</button>
          </div>
        </div>
      </div>
    </div>
  )
}
