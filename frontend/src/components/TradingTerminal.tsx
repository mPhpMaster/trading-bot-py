import React, { useCallback, useEffect, useRef, useState } from 'react'
import { AlertCircle, Play, Radio, RefreshCw, Square, StepForward, TrendingDown, TrendingUp, X } from 'lucide-react'
import { Balance, BotStatus, Candle, Position, StrategyInfo, api } from '../api/client'
import { formatUserError } from '../utils/errors'
import { usePersistedState } from '../utils/usePersistedState'

interface Props {
  strategies: StrategyInfo[]
  lang: 'ar' | 'en'
}

export const TradingTerminal: React.FC<Props> = ({ strategies, lang }) => {
  const [brokerId, setBrokerId] = usePersistedState('mbtb_term_broker', 'paper')
  const [symbol, setSymbol] = usePersistedState('mbtb_term_symbol', 'BTCUSDT')
  const [interval, setInterval] = usePersistedState('mbtb_term_interval', '1h')
  const [candles, setCandles] = useState<Candle[]>([])
  const [balances, setBalances] = useState<Balance[]>([])
  const [positions, setPositions] = useState<Position[]>([])
  const [qty, setQty] = usePersistedState('mbtb_term_qty', '0.05')
  const [sl, setSl] = usePersistedState('mbtb_term_sl', '')
  const [tp, setTp] = usePersistedState('mbtb_term_tp', '')
  const [strategyId, setStrategyId] = usePersistedState('mbtb_term_strategy', 'ema_crossover')
  const [botStatus, setBotStatus] = useState<BotStatus>({ running: false, config: {}, logs: [] })
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [closingId, setClosingId] = useState<string | null>(null)
  const [autoRefresh, setAutoRefresh] = usePersistedState('mbtb_term_autorefresh', true)
  const [wsLive, setWsLive] = useState(false)
  const [lastUpdated, setLastUpdated] = useState<string>('')
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)
  const inFlightRef = useRef(false)

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)

  const loadData = useCallback(
    async (silent = false) => {
      if (inFlightRef.current) return
      inFlightRef.current = true
      if (!silent) setLoading(true)
      try {
        const [acct, cRes, bot] = await Promise.all([
          api.getAccount(brokerId),
          api.getCandles(brokerId, symbol, interval, 90),
          api.getBotStatus(),
        ])
        setBalances(acct.balances)
        setPositions(acct.positions)
        setCandles(cRes.candles)
        setBotStatus(bot)
        setLastUpdated(new Date().toLocaleTimeString([], { hour12: false }))
      } catch (err) {
        if (!silent) {
          setNotice(formatUserError(err, lang))
        }
      } finally {
        inFlightRef.current = false
        if (!silent) setLoading(false)
      }
    },
    [brokerId, symbol, interval, lang]
  )

  useEffect(() => {
    void loadData(false)
  }, [loadData])

  // Periodic silent auto-refresh (balances, open positions, PnL, candles & bot logs)
  useEffect(() => {
    if (!autoRefresh) return
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadData(true)
      }
    }, 3000)
    return () => window.clearInterval(timer)
  }, [autoRefresh, loadData])

  // Real-time WebSocket market ticker for instant price & live unrealized PnL updates
  useEffect(() => {
    if (!autoRefresh) {
      setWsLive(false)
      return
    }
    const wsProto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const wsUrl = `${wsProto}://${window.location.host}/api/ws/market/${encodeURIComponent(brokerId)}/${encodeURIComponent(symbol)}`
    let ws: WebSocket | null = null
    let closed = false

    try {
      ws = new WebSocket(wsUrl)
      ws.onopen = () => {
        if (!closed) setWsLive(true)
      }
      ws.onmessage = (event) => {
        try {
          const tick = JSON.parse(event.data) as { symbol?: string; price?: number }
          const tickPrice = Number(tick.price)
          if (!Number.isFinite(tickPrice) || tickPrice <= 0) return

          setCandles((prev) => {
            if (!prev.length) return prev
            const updated = [...prev]
            const last = updated[updated.length - 1]
            updated[updated.length - 1] = {
              ...last,
              close: tickPrice,
              high: Math.max(last.high, tickPrice),
              low: Math.min(last.low, tickPrice),
            }
            return updated
          })

          setPositions((prev) =>
            prev.map((p) => {
              if (p.symbol.toUpperCase() !== symbol.toUpperCase()) return p
              const dir = p.side === 'BUY' ? 1 : -1
              return {
                ...p,
                current_price: tickPrice,
                unrealized_pnl: Number(((tickPrice - p.entry_price) * p.quantity * dir).toFixed(4)),
              }
            })
          )
          setLastUpdated(new Date().toLocaleTimeString([], { hour12: false }))
        } catch {
          // ignore malformed tick
        }
      }
      ws.onclose = () => {
        if (!closed) setWsLive(false)
      }
      ws.onerror = () => {
        if (!closed) setWsLive(false)
      }
    } catch {
      setWsLive(false)
    }

    return () => {
      closed = true
      setWsLive(false)
      if (ws && ws.readyState < WebSocket.CLOSING) {
        ws.close()
      }
    }
  }, [autoRefresh, brokerId, symbol])

  const submitOrder = async (side: 'BUY' | 'SELL') => {
    setNotice(null)
    const parsedQty = Number(qty)
    if (!Number.isFinite(parsedQty) || parsedQty <= 0) {
      setNotice(
        t(
          'الكمية غير صالحة — يرجى إدخال رقم أكبر من صفر.',
          'Invalid quantity — please enter a number greater than zero.'
        )
      )
      return
    }
    try {
      await api.placeOrder(brokerId, {
        symbol,
        side,
        order_type: 'MARKET',
        quantity: parsedQty,
        stop_loss: sl ? Number(sl) : null,
        take_profit: tp ? Number(tp) : null,
      })
      await loadData()
    } catch (err) {
      setNotice(formatUserError(err, lang))
    }
  }

  const closePos = async (posId: string) => {
    if (closingId) return
    setClosingId(posId)
    setNotice(null)
    try {
      await api.closePosition(brokerId, posId)
      await loadData()
    } catch (err) {
      setNotice(formatUserError(err, lang))
      // Always sync list so stale/already-closed positions disappear immediately
      await loadData()
    } finally {
      setClosingId(null)
    }
  }

  const toggleBot = async () => {
    setNotice(null)
    try {
      const status = botStatus.running
        ? await api.stopBot()
        : await api.startBot({
            broker_id: brokerId,
            strategy_id: strategyId,
            symbol,
            interval,
            poll_seconds: 15,
          })
      setBotStatus(status)
    } catch (err) {
      setNotice(formatUserError(err, lang))
    }
  }

  const stepBotOnce = async () => {
    setNotice(null)
    try {
      const res = await api.stepBot({ broker_id: brokerId, strategy_id: strategyId, symbol, interval })
      if (res.warning) {
        setNotice(formatUserError(res.warning, lang))
      }
      await loadData()
    } catch (err) {
      setNotice(formatUserError(err, lang))
      await loadData()
    }
  }

  // Build interactive SVG price chart with axes & hover crosshair
  const lastPrice = candles.length ? candles[candles.length - 1].close : 0
  const firstPrice = candles.length ? candles[0].open : 0
  const pctChange = firstPrice > 0 ? ((lastPrice - firstPrice) / firstPrice) * 100 : 0

  const svgW = 640
  const svgH = 215
  const padL = 12
  const padR = 80
  const padT = 16
  const padB = 26
  const plotW = svgW - padL - padR
  const plotH = svgH - padT - padB

  const closes = candles.map((c) => c.close)
  const rawMin = closes.length ? Math.min(...closes) : 0
  const rawMax = closes.length ? Math.max(...closes) : 100
  const padVal = Math.max((rawMax - rawMin) * 0.1, rawMax * 0.001 || 1)
  const minP = rawMin - padVal
  const maxP = rawMax + padVal
  const spanP = maxP - minP || 1

  const chartPoints = candles.map((c, idx) => {
    const x = padL + (candles.length > 1 ? (idx / (candles.length - 1)) * plotW : plotW / 2)
    const y = padT + plotH - ((c.close - minP) / spanP) * plotH
    const dt = new Date(c.timestamp)
    const label = dt.toLocaleString('en-US', {
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: true,
    })
    return { x, y, price: c.close, label }
  })

  const chartPath = chartPoints
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'}${pt.x.toFixed(1)},${pt.y.toFixed(1)}`)
    .join(' ')
  const chartArea = chartPoints.length
    ? `${chartPath} L${chartPoints[chartPoints.length - 1].x.toFixed(1)},${(padT + plotH).toFixed(1)} L${chartPoints[0].x.toFixed(1)},${(padT + plotH).toFixed(1)} Z`
    : ''

  const hoveredPoint =
    hoverIdx !== null && chartPoints[hoverIdx]
      ? chartPoints[hoverIdx]
      : chartPoints.length
      ? chartPoints[chartPoints.length - 1]
      : null

  const displayPrice = hoveredPoint ? hoveredPoint.price : lastPrice
  const displayPct = firstPrice > 0 ? ((displayPrice - firstPrice) / firstPrice) * 100 : pctChange
  const strokeColor = pctChange >= 0 ? '#10b981' : '#f43f5e'
  const fmtPrice = (p: number) =>
    p < 10
      ? `$${p.toFixed(4)}`
      : `$${p.toLocaleString(undefined, { maximumFractionDigits: 2 })}`

  const onPriceChartMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!chartPoints.length) return
    const svg = e.currentTarget
    const ctm = svg.getScreenCTM()
    if (!ctm) return
    const pt = svg.createSVGPoint()
    pt.x = e.clientX
    pt.y = e.clientY
    const relX = pt.matrixTransform(ctm.inverse()).x
    const clamped = Math.max(padL, Math.min(padL + plotW, relX))
    const idx = Math.round(((clamped - padL) / plotW) * (chartPoints.length - 1))
    setHoverIdx(Math.max(0, Math.min(chartPoints.length - 1, idx)))
  }

  return (
    <div className="space-y-5">
      {/* Top Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#232b3e] bg-[#111622] p-4">
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={brokerId}
            onChange={(e) => setBrokerId(e.target.value)}
            className="rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 text-xs font-medium text-white"
          >
            <option value="paper">Paper Trading Engine</option>
            <option value="binance">Binance (Spot / Testnet)</option>
            <option value="exness">Exness (Forex & CFD)</option>
            <option value="capital">Capital.com (Multi-Asset)</option>
          </select>

          <select
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
          >
            <option value="BTCUSDT">BTCUSDT</option>
            <option value="ETHUSDT">ETHUSDT</option>
            <option value="SOLUSDT">SOLUSDT</option>
            <option value="XAUUSD">XAUUSD</option>
            <option value="EURUSD">EURUSD</option>
          </select>

          <select
            value={interval}
            onChange={(e) => setInterval(e.target.value)}
            className="rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
          >
            <option value="5m">5m</option>
            <option value="15m">15m</option>
            <option value="1h">1h</option>
            <option value="4h">4h</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {balances.slice(0, 2).map((b) => (
            <div key={b.asset} className="text-right tabular-nums">
              <div className="text-[10px] uppercase text-slate-400">
                {t('الرصيد المتاح', 'Available')} ({b.asset})
              </div>
              <div className="font-mono text-sm font-semibold text-emerald-400">
                {b.free.toLocaleString(undefined, { maximumFractionDigits: 2 })}
              </div>
            </div>
          ))}

          <button
            onClick={() => setAutoRefresh((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${
              autoRefresh
                ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                : 'border-[#2a344d] bg-[#171d2c] text-slate-400'
            }`}
            title={t('تفعيل أو إيقاف التحديث التلقائي المباشر', 'Toggle live auto-refresh')}
          >
            <Radio className={`h-3.5 w-3.5 ${autoRefresh ? 'animate-pulse text-emerald-400' : ''}`} />
            {autoRefresh ? t('تحديث تلقائي', 'Live Auto') : t('يدوي', 'Manual')}
            {lastUpdated && (
              <span className="font-mono text-[10px] text-slate-400">{lastUpdated}</span>
            )}
          </button>

          <button
            onClick={() => void loadData(false)}
            className="rounded-lg border border-[#2a344d] bg-[#171d2c] p-2 text-slate-300 hover:text-white"
            title={t('تحديث الآن', 'Refresh now')}
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {notice && (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-rose-500/35 bg-rose-500/10 px-4 py-3 text-xs leading-relaxed text-rose-100">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <span>{notice}</span>
          </div>
          <button
            onClick={() => setNotice(null)}
            className="rounded p-0.5 text-rose-300 hover:bg-rose-500/20 hover:text-white"
            aria-label="Dismiss"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {/* Price Chart */}
        <div className="rounded-xl border border-[#232b3e] bg-[#111622] p-5 lg:col-span-2">
          <div className="flex items-baseline justify-between">
            <div className="flex items-center gap-2">
              <span className="font-mono text-lg font-bold text-white">{symbol}</span>
              <span className="text-xs text-slate-400">{interval}</span>
              {wsLive && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
                  LIVE
                </span>
              )}
            </div>
            <div dir="ltr" className="flex flex-wrap items-baseline gap-2 tabular-nums">
              <span className="font-mono text-xl font-semibold text-white">
                {fmtPrice(displayPrice)}
              </span>
              <span
                className={`font-mono text-xs font-medium ${
                  displayPct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {displayPct >= 0 ? '+' : ''}
                {displayPct.toFixed(2)}%
              </span>
              {hoveredPoint && (
                <span className="font-mono text-[10px] text-slate-500">· {hoveredPoint.label}</span>
              )}
            </div>
          </div>

          <div className="mt-4 w-full" dir="ltr">
            <svg
              direction="ltr"
              viewBox={`0 0 ${svgW} ${svgH}`}
              className="h-52 w-full cursor-crosshair select-none"
              onMouseMove={onPriceChartMove}
              onMouseLeave={() => setHoverIdx(null)}
            >
              <defs>
                <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={strokeColor} stopOpacity="0.25" />
                  <stop offset="100%" stopColor={strokeColor} stopOpacity="0.0" />
                </linearGradient>
              </defs>

              {[0, 0.33, 0.66, 1].map((r) => {
                const y = padT + r * plotH
                const val = maxP - r * spanP
                return (
                  <g key={r}>
                    <line
                      x1={padL}
                      x2={padL + plotW}
                      y1={y}
                      y2={y}
                      stroke="#1c2436"
                      strokeDasharray="3 3"
                    />
                    <text
                      x={padL + plotW + 8}
                      y={y + 3}
                      textAnchor="start"
                      fill="#64748b"
                      fontSize="9.5"
                      fontFamily="JetBrains Mono, monospace"
                    >
                      {fmtPrice(val)}
                    </text>
                  </g>
                )
              })}

              {chartArea && <path d={chartArea} fill="url(#priceFill)" />}
              {chartPath && <path d={chartPath} fill="none" stroke={strokeColor} strokeWidth="2" />}

              {hoveredPoint && (
                <g>
                  <line
                    x1={hoveredPoint.x}
                    x2={hoveredPoint.x}
                    y1={padT}
                    y2={padT + plotH}
                    stroke="#475569"
                    strokeDasharray="3 3"
                  />
                  <line
                    x1={padL}
                    x2={padL + plotW}
                    y1={hoveredPoint.y}
                    y2={hoveredPoint.y}
                    stroke="#475569"
                    strokeDasharray="3 3"
                  />
                  <circle
                    cx={hoveredPoint.x}
                    cy={hoveredPoint.y}
                    r="4"
                    fill="#111622"
                    stroke={strokeColor}
                    strokeWidth="2.2"
                  />
                  <rect
                    x={padL + plotW + 4}
                    y={hoveredPoint.y - 9}
                    width="72"
                    height="18"
                    rx="4"
                    fill={strokeColor}
                  />
                  <text
                    x={padL + plotW + 40}
                    y={hoveredPoint.y + 3.5}
                    textAnchor="middle"
                    fill="#090d16"
                    fontSize="9.5"
                    fontWeight="700"
                    fontFamily="JetBrains Mono, monospace"
                  >
                    {fmtPrice(hoveredPoint.price)}
                  </text>
                </g>
              )}

              {chartPoints.length >= 3 &&
                [0, Math.floor(chartPoints.length / 2), chartPoints.length - 1].map((idx) => (
                  <text
                    key={idx}
                    x={chartPoints[idx].x}
                    y={svgH - 6}
                    textAnchor={idx === 0 ? 'start' : idx === chartPoints.length - 1 ? 'end' : 'middle'}
                    fill="#64748b"
                    fontSize="9.5"
                    fontFamily="JetBrains Mono, monospace"
                  >
                    {chartPoints[idx].label}
                  </text>
                ))}
            </svg>
          </div>
        </div>

        {/* Manual Order Entry */}
        <div className="rounded-xl border border-[#232b3e] bg-[#111622] p-5">
          <h3 className="text-sm font-semibold text-white">
            {t('تنفيذ صفقة سريعة (Market)', 'Quick Market Order')}
          </h3>

          <div className="mt-4 space-y-3">
            <div>
              <label className="text-xs text-slate-400">{t('الكمية', 'Quantity')}</label>
              <input
                type="number"
                step="0.001"
                value={qty}
                onChange={(e) => setQty(e.target.value)}
                className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-xs text-slate-400">Stop Loss</label>
                <input
                  type="number"
                  placeholder="Optional"
                  value={sl}
                  onChange={(e) => setSl(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">Take Profit</label>
                <input
                  type="number"
                  placeholder="Optional"
                  value={tp}
                  onChange={(e) => setTp(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5 pt-2">
              <button
                onClick={() => void submitOrder('BUY')}
                className="flex items-center justify-center gap-1.5 rounded-lg bg-emerald-500 py-2.5 text-xs font-bold text-slate-950 transition hover:bg-emerald-400"
              >
                <TrendingUp className="h-4 w-4" />
                {t('شراء BUY', 'BUY')}
              </button>
              <button
                onClick={() => void submitOrder('SELL')}
                className="flex items-center justify-center gap-1.5 rounded-lg bg-rose-500 py-2.5 text-xs font-bold text-white transition hover:bg-rose-400"
              >
                <TrendingDown className="h-4 w-4" />
                {t('بيع SELL', 'SELL')}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Automated Strategy Bot Runner + Open Positions */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="rounded-xl border border-[#232b3e] bg-[#111622] p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-white">
                {t('تشغيل البوت الآلي (Strategy Runner)', 'Automated Strategy Runner')}
              </h3>
              <p className="text-xs text-slate-400">
                {t('يفحص الشموع ويطبق إدارة المخاطر وينفذ على الوسيط المختار.', 'Evaluates candles, applies RiskManager, executes on active broker.')}
              </p>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                botStatus.running ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'
              }`}
            >
              {botStatus.running ? t('يعمل الآن', 'Running') : t('متوقف', 'Idle')}
            </span>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <select
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value)}
              className="flex-1 rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 text-xs text-white"
            >
              {strategies.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <button
              onClick={() => void toggleBot()}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold ${
                botStatus.running
                  ? 'bg-rose-500 text-white hover:bg-rose-400'
                  : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
              }`}
            >
              {botStatus.running ? <Square className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {botStatus.running ? t('إيقاف', 'Stop') : t('تشغيل', 'Start')}
            </button>
            <button
              onClick={() => void stepBotOnce()}
              className="inline-flex items-center gap-1 rounded-lg border border-[#2a344d] bg-[#171d2c] px-3 py-2 text-xs text-slate-200 hover:text-white"
            >
              <StepForward className="h-3.5 w-3.5" />
              {t('فحص إشارة', 'Step')}
            </button>
          </div>

          <div className="mt-4 max-h-40 space-y-1.5 overflow-y-auto rounded-lg bg-[#0b0e14] p-3 font-mono text-[11px]">
            {botStatus.logs.length === 0 ? (
              <div className="text-slate-500">{t('لا توجد سجلات بعد — اضغط "فحص إشارة" أو "تشغيل".', 'No logs yet — press Step or Start.')}</div>
            ) : (
              botStatus.logs.map((log, i) => (
                <div key={i} className="flex gap-2 text-slate-300">
                  <span className="text-emerald-400">[{log.level}]</span>
                  <span className="truncate">{log.message}</span>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Open Positions */}
        <div className="rounded-xl border border-[#232b3e] bg-[#111622] p-5">
          <h3 className="text-sm font-semibold text-white">
            {t('المراكز المفتوحة', 'Open Positions')} ({positions.length})
          </h3>
          <div className="mt-3 overflow-x-auto">
            {positions.length === 0 ? (
              <p className="py-8 text-center text-xs text-slate-500">
                {t('لا توجد صفقات مفتوحة حالياً على هذا الوسيط.', 'No open positions on this broker.')}
              </p>
            ) : (
              <table className="w-full text-xs tabular-nums">
                <thead className="border-b border-[#232b3e] text-slate-400">
                  <tr>
                    <th className="py-2 text-start">{t('الرمز', 'Symbol')}</th>
                    <th className="py-2 text-start">{t('الاتجاه', 'Side')}</th>
                    <th className="py-2 text-end">{t('الكمية', 'Qty')}</th>
                    <th className="py-2 text-end">{t('الدخول', 'Entry')}</th>
                    <th className="py-2 text-end">PnL</th>
                    <th className="py-2 text-end"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1b2234] font-mono">
                  {positions.map((p) => (
                    <tr key={p.id}>
                      <td className="py-2.5 text-white">{p.symbol}</td>
                      <td className={p.side === 'BUY' ? 'text-emerald-400' : 'text-rose-400'}>{p.side}</td>
                      <td className="py-2.5 text-end text-slate-200">{p.quantity}</td>
                      <td className="py-2.5 text-end text-slate-300">${p.entry_price.toLocaleString()}</td>
                      <td
                        className={`py-2.5 text-end font-semibold ${
                          p.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {p.unrealized_pnl >= 0 ? '+' : ''}${p.unrealized_pnl.toFixed(2)}
                      </td>
                      <td className="py-2.5 text-end">
                        <button
                          disabled={closingId === p.id}
                          onClick={() => void closePos(p.id)}
                          className="rounded bg-rose-500/15 px-2 py-1 font-sans text-[11px] text-rose-300 hover:bg-rose-500/25 disabled:opacity-50"
                        >
                          {closingId === p.id ? '...' : t('إغلاق', 'Close')}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
