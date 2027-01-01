import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Play,
  Radio,
  RefreshCw,
  RotateCcw,
  Square,
  StepForward,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react'
import { Balance, BotStatus, Candle, OrderRecord, Position, StrategyInfo, api } from '../api/client'
import { CurrencyCode, formatMoney, formatPrice } from '../utils/currency'
import { formatUserError } from '../utils/errors'
import { usePersistedState } from '../utils/usePersistedState'
import { DeskTheme } from './CommandCenter'

interface Props {
  brokerId: string
  onBrokerChange: (id: string) => void
  strategies: StrategyInfo[]
  lang: 'ar' | 'en'
  theme: DeskTheme
  currency: CurrencyCode
}

export const TradingTerminal: React.FC<Props> = ({
  brokerId,
  onBrokerChange,
  strategies,
  lang,
  theme,
  currency,
}) => {
  const [symbol, setSymbol] = usePersistedState('mbtb_term_symbol', 'BTCUSDT')
  const [interval, setInterval] = usePersistedState('mbtb_term_interval', '1h')
  const [candles, setCandles] = useState<Candle[]>([])
  const [balances, setBalances] = useState<Balance[]>([])
  const [positions, setPositions] = useState<Position[]>([])
  const [recentOrders, setRecentOrders] = useState<OrderRecord[]>([])

  const [orderType, setOrderType] = usePersistedState<'MARKET' | 'LIMIT'>('mbtb_term_ordtype', 'MARKET')
  const [qty, setQty] = usePersistedState('mbtb_term_qty', '0.05')
  const [limitPrice, setLimitPrice] = usePersistedState('mbtb_term_limit', '')
  const [postOnly, setPostOnly] = usePersistedState('mbtb_term_postonly', false)
  const [sl, setSl] = usePersistedState('mbtb_term_sl', '')
  const [tp, setTp] = usePersistedState('mbtb_term_tp', '')
  const [trailingPct, setTrailingPct] = usePersistedState('mbtb_term_trail', '')

  const [strategyId, setStrategyId] = usePersistedState('mbtb_term_strategy', 'ema_crossover')
  const [cooldownSec, setCooldownSec] = usePersistedState('mbtb_term_cooldown', 30)
  const [botStatus, setBotStatus] = useState<BotStatus>({ running: false, config: {}, sleeves: [], logs: [] })

  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [closingId, setClosingId] = useState<string | null>(null)
  const [confirmReset, setConfirmReset] = useState(false)
  const [autoRefresh, setAutoRefresh] = usePersistedState('mbtb_term_autorefresh', true)
  const [wsLive, setWsLive] = useState(false)
  const [lastUpdated, setLastUpdated] = useState<string>('')
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)
  const inFlightRef = useRef(false)

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)
  const isTerminal = theme === 'terminal'
  const cardCls = isTerminal
    ? 'rounded border border-[#2f3337] bg-[#141719]'
    : 'rounded-xl border border-[#232b3e] bg-[#111622]'

  const loadData = useCallback(
    async (silent = false) => {
      if (inFlightRef.current) return
      inFlightRef.current = true
      if (!silent) setLoading(true)
      try {
        const [acct, cRes, bot, ordRes] = await Promise.all([
          api.getAccount(brokerId),
          api.getCandles(brokerId, symbol, interval, 90),
          api.getBotStatus(),
          api.getOrders(brokerId, 40),
        ])
        setBalances(acct.balances)
        setPositions(acct.positions)
        setCandles(cRes.candles)
        setBotStatus(bot)
        setRecentOrders(ordRes.orders)
        setLastUpdated(new Date().toLocaleTimeString([], { hour12: false }))
      } catch (err) {
        if (!silent) setNotice(formatUserError(err, lang))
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

  useEffect(() => {
    if (!autoRefresh) return
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void loadData(true)
    }, 3000)
    return () => window.clearInterval(timer)
  }, [autoRefresh, loadData])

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
          // ignore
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
      if (ws && ws.readyState < WebSocket.CLOSING) ws.close()
    }
  }, [autoRefresh, brokerId, symbol])

  const submitOrder = async (side: 'BUY' | 'SELL') => {
    setNotice(null)
    const parsedQty = Number(qty)
    if (!Number.isFinite(parsedQty) || parsedQty <= 0) {
      setNotice(
        t('الكمية غير صالحة — يرجى إدخال رقم أكبر من صفر.', 'Invalid quantity — enter a number > 0.')
      )
      return
    }
    const parsedLimit = limitPrice ? Number(limitPrice) : null
    if (orderType === 'LIMIT' && (!parsedLimit || parsedLimit <= 0)) {
      setNotice(
        t('أمر LIMIT يتطلب إدخال سعر محدد أكبر من صفر.', 'LIMIT orders require a valid price > 0.')
      )
      return
    }
    try {
      const res = await api.placeOrder(brokerId, {
        symbol,
        side,
        order_type: orderType,
        quantity: parsedQty,
        price: orderType === 'LIMIT' ? parsedLimit : null,
        stop_loss: sl ? Number(sl) : null,
        take_profit: tp ? Number(tp) : null,
        trailing_stop_pct: trailingPct ? Number(trailingPct) : null,
        post_only: orderType === 'LIMIT' ? postOnly : false,
      })
      const raw = (res.order?.raw as Record<string, unknown> | undefined) || {}
      if (raw.oco_warning) {
        setNotice(
          t(
            `تم تنفيذ الصفقة، لكن تعذر إرفاق أمر OCO على السيرفر: ${String(raw.oco_warning)}`,
            `Order filled, but server-side OCO failed: ${String(raw.oco_warning)}`
          )
        )
      }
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
      await loadData()
    } finally {
      setClosingId(null)
    }
  }

  const handleResetPaper = async () => {
    setNotice(null)
    try {
      await api.resetPaper(brokerId, 10000)
      setConfirmReset(false)
      await loadData()
    } catch (err) {
      setNotice(formatUserError(err, lang))
      setConfirmReset(false)
    }
  }

  const currentSleeveId = `${brokerId}:${symbol.toUpperCase()}`
  const activeSleeves = (botStatus.sleeves || []).filter((s) => s.running)
  const isCurrentSleeveRunning = activeSleeves.some((s) => s.sleeve_id === currentSleeveId)

  const toggleCurrentSleeve = async () => {
    setNotice(null)
    try {
      const status = isCurrentSleeveRunning
        ? await api.stopBot(currentSleeveId)
        : await api.startBot({
            broker_id: brokerId,
            strategy_id: strategyId,
            symbol,
            interval,
            poll_seconds: 15,
            cooldown_seconds: cooldownSec,
            trailing_stop_pct: trailingPct ? Number(trailingPct) : null,
            order_type: orderType,
            post_only: postOnly,
          })
      setBotStatus(status)
    } catch (err) {
      setNotice(formatUserError(err, lang))
    }
  }

  const stopSpecificSleeve = async (sleeveId: string) => {
    setNotice(null)
    try {
      const status = await api.stopBot(sleeveId)
      setBotStatus(status)
    } catch (err) {
      setNotice(formatUserError(err, lang))
    }
  }

  const stepBotOnce = async () => {
    setNotice(null)
    try {
      const res = await api.stepBot({
        broker_id: brokerId,
        strategy_id: strategyId,
        symbol,
        interval,
        cooldown_seconds: cooldownSec,
        trailing_stop_pct: trailingPct ? Number(trailingPct) : null,
      })
      if (res.warning) setNotice(formatUserError(res.warning, lang))
      await loadData()
    } catch (err) {
      setNotice(formatUserError(err, lang))
      await loadData()
    }
  }

  // Interactive SVG Chart + Open Position Entry/SL/TP Lines + Trade Fill Markers
  const lastPrice = candles.length ? candles[candles.length - 1].close : 0
  const firstPrice = candles.length ? candles[0].open : 0
  const pctChange = firstPrice > 0 ? ((lastPrice - firstPrice) / firstPrice) * 100 : 0

  const symPositions = positions.filter((p) => p.symbol.toUpperCase() === symbol.toUpperCase())
  const primaryPos = symPositions[0] || null

  const svgW = 640
  const svgH = 225
  const padL = 12
  const padR = 96
  const padT = 18
  const padB = 26
  const plotW = svgW - padL - padR
  const plotH = svgH - padT - padB

  const closes = candles.map((c) => c.close)
  const levelVals: number[] = [...closes]
  if (primaryPos) {
    levelVals.push(primaryPos.entry_price)
    if (primaryPos.stop_loss) levelVals.push(primaryPos.stop_loss)
    if (primaryPos.take_profit) levelVals.push(primaryPos.take_profit)
  }

  const rawMin = levelVals.length ? Math.min(...levelVals) : 0
  const rawMax = levelVals.length ? Math.max(...levelVals) : 100
  const padVal = Math.max((rawMax - rawMin) * 0.1, rawMax * 0.001 || 1)
  const minP = rawMin - padVal
  const maxP = rawMax + padVal
  const spanP = maxP - minP || 1

  const yForPrice = (price: number) => padT + plotH - ((price - minP) / spanP) * plotH

  const chartPoints = candles.map((c, idx) => {
    const x = padL + (candles.length > 1 ? (idx / (candles.length - 1)) * plotW : plotW / 2)
    const y = yForPrice(c.close)
    const dt = new Date(c.timestamp)
    const label = dt.toLocaleString('en-US', {
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: true,
    })
    return { x, y, ts: c.timestamp, price: c.close, label }
  })

  // Map recent executed fills for this symbol onto nearest candle on chart
  const fillMarkers = (() => {
    if (chartPoints.length < 2) return []
    const firstTs = chartPoints[0].ts
    const lastTs = chartPoints[chartPoints.length - 1].ts + 3_600_000
    return recentOrders
      .filter((o) => o.symbol.toUpperCase() === symbol.toUpperCase())
      .map((o) => {
        const ts = Date.parse(o.created_at)
        if (!Number.isFinite(ts) || ts < firstTs || ts > lastTs) return null
        let best = chartPoints[chartPoints.length - 1]
        let bestDiff = Math.abs(best.ts - ts)
        for (const pt of chartPoints) {
          const d = Math.abs(pt.ts - ts)
          if (d < bestDiff) {
            bestDiff = d
            best = pt
          }
        }
        return {
          id: o.id,
          x: best.x,
          y: yForPrice(o.price),
          side: o.side,
          price: o.price,
          qty: o.quantity,
        }
      })
      .filter((m): m is NonNullable<typeof m> => m !== null)
      .slice(0, 12)
  })()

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
  const fmtPrice = (p: number) => formatPrice(p, currency)
  const fmtMoney = (v: number, signed = false) => formatMoney(v, currency, { signed })
  const isUsdAsset = (asset: string) => ['USD', 'USDT', 'USDC', 'BUSD'].includes(asset.toUpperCase())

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
    <div className="space-y-4">
      {/* Top Toolbar */}
      <div className={`flex flex-wrap items-center justify-between gap-3 p-4 ${cardCls}`}>
        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={brokerId}
            onChange={(e) => onBrokerChange(e.target.value)}
            className="rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 text-xs font-medium text-white"
          >
            <option value="paper">Paper Trading Engine</option>
            <option value="binance">Binance (Spot / Testnet)</option>
            <option value="binance_futures">Binance Futures (USDT-M)</option>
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
            <option value="BNBUSDT">BNBUSDT</option>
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
                {t('الرصيد المتاح', 'Available')} ({isUsdAsset(b.asset) ? currency : b.asset})
              </div>
              <div dir="ltr" className="font-mono text-sm font-semibold text-emerald-400">
                {isUsdAsset(b.asset)
                  ? fmtMoney(b.free)
                  : b.free.toLocaleString(undefined, { maximumFractionDigits: 4 })}
              </div>
            </div>
          ))}

          <button
            onClick={() => setConfirmReset(true)}
            className="inline-flex items-center gap-1 rounded-lg border border-amber-500/35 bg-amber-500/10 px-2.5 py-1.5 text-[11px] font-medium text-amber-300 transition hover:bg-amber-500/20"
            title={t(
              `إعادة تصفير حساب Paper إلى ${formatMoney(10000, currency, { decimals: 0 })}`,
              `Reset Paper Account to ${formatMoney(10000, currency, { decimals: 0 })}`
            )}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {t('تصفير Paper', 'Reset Paper')}
          </button>

          <button
            onClick={() => setAutoRefresh((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${
              autoRefresh
                ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                : 'border-[#2a344d] bg-[#171d2c] text-slate-400'
            }`}
          >
            <Radio className={`h-3.5 w-3.5 ${autoRefresh ? 'animate-pulse text-emerald-400' : ''}`} />
            {autoRefresh ? t('تحديث تلقائي', 'Live Auto') : t('يدوي', 'Manual')}
            {lastUpdated && <span className="font-mono text-[10px] text-slate-400">{lastUpdated}</span>}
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
          <button onClick={() => setNotice(null)} className="rounded p-0.5 text-rose-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Price Chart with Entry / SL / TP Lines & Fill Markers */}
        <div className={`p-5 lg:col-span-2 ${cardCls}`}>
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-mono text-lg font-bold text-white">{symbol}</span>
              <span className="text-xs text-slate-400">{interval}</span>
              {wsLive && (
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
                  LIVE
                </span>
              )}
              {primaryPos && (
                <span className="rounded bg-sky-500/15 px-2 py-0.5 font-mono text-[10px] text-sky-300">
                  ENTRY {fmtPrice(primaryPos.entry_price)}
                </span>
              )}
            </div>
            <div dir="ltr" className="flex flex-wrap items-baseline gap-2 tabular-nums">
              <span className="font-mono text-xl font-semibold text-white">{fmtPrice(displayPrice)}</span>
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
              className="h-56 w-full cursor-crosshair select-none"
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
                    <line x1={padL} x2={padL + plotW} y1={y} y2={y} stroke="#1c2436" strokeDasharray="3 3" />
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

              {/* Open Position Overlay Lines: Entry / Stop Loss / Take Profit */}
              {primaryPos && (
                <g>
                  {/* Entry line */}
                  <line
                    x1={padL}
                    x2={padL + plotW}
                    y1={yForPrice(primaryPos.entry_price)}
                    y2={yForPrice(primaryPos.entry_price)}
                    stroke="#38bdf8"
                    strokeWidth="1.3"
                    strokeDasharray="5 3"
                  />
                  <text
                    x={padL + 6}
                    y={yForPrice(primaryPos.entry_price) - 4}
                    fill="#38bdf8"
                    fontSize="9"
                    fontFamily="JetBrains Mono, monospace"
                  >
                    ENTRY {fmtPrice(primaryPos.entry_price)}
                  </text>

                  {/* Stop Loss line */}
                  {primaryPos.stop_loss && (
                    <>
                      <line
                        x1={padL}
                        x2={padL + plotW}
                        y1={yForPrice(primaryPos.stop_loss)}
                        y2={yForPrice(primaryPos.stop_loss)}
                        stroke="#f43f5e"
                        strokeWidth="1.2"
                        strokeDasharray="3 3"
                      />
                      <text
                        x={padL + 6}
                        y={yForPrice(primaryPos.stop_loss) - 4}
                        fill="#fb7185"
                        fontSize="9"
                        fontFamily="JetBrains Mono, monospace"
                      >
                        SL {fmtPrice(primaryPos.stop_loss)}
                      </text>
                    </>
                  )}

                  {/* Take Profit line */}
                  {primaryPos.take_profit && (
                    <>
                      <line
                        x1={padL}
                        x2={padL + plotW}
                        y1={yForPrice(primaryPos.take_profit)}
                        y2={yForPrice(primaryPos.take_profit)}
                        stroke="#10b981"
                        strokeWidth="1.2"
                        strokeDasharray="3 3"
                      />
                      <text
                        x={padL + 6}
                        y={yForPrice(primaryPos.take_profit) - 4}
                        fill="#34d399"
                        fontSize="9"
                        fontFamily="JetBrains Mono, monospace"
                      >
                        TP {fmtPrice(primaryPos.take_profit)}
                      </text>
                    </>
                  )}
                </g>
              )}

              {/* Executed Trade Fill Markers (Green ▲ for BUY, Red ▼ for SELL) */}
              {fillMarkers.map((m) => (
                <g key={m.id}>
                  {m.side === 'BUY' ? (
                    <polygon
                      points={`${m.x},${m.y - 6} ${m.x - 5},${m.y + 4} ${m.x + 5},${m.y + 4}`}
                      fill="#10b981"
                      stroke="#052e16"
                      strokeWidth="1"
                    >
                      <title>{`BUY ${m.qty} @ ${fmtPrice(m.price)}`}</title>
                    </polygon>
                  ) : (
                    <polygon
                      points={`${m.x},${m.y + 6} ${m.x - 5},${m.y - 4} ${m.x + 5},${m.y - 4}`}
                      fill="#f43f5e"
                      stroke="#4c0519"
                      strokeWidth="1"
                    >
                      <title>{`SELL ${m.qty} @ ${fmtPrice(m.price)}`}</title>
                    </polygon>
                  )}
                </g>
              ))}

              {/* Crosshair */}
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
                  <circle cx={hoveredPoint.x} cy={hoveredPoint.y} r="4" fill="#111622" stroke={strokeColor} strokeWidth="2.2" />
                  <rect x={padL + plotW + 4} y={hoveredPoint.y - 9} width="88" height="18" rx="4" fill={strokeColor} />
                  <text
                    x={padL + plotW + 48}
                    y={hoveredPoint.y + 3.5}
                    textAnchor="middle"
                    fill="#090d16"
                    fontSize="9"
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

        {/* Manual Order Entry (MARKET / LIMIT + Trailing Stop) */}
        <div className={`p-5 ${cardCls}`}>
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">{t('تنفيذ صفقة يدوية', 'Order Entry')}</h3>
            <div className="flex rounded bg-[#0b0e14] p-0.5 text-[10px]">
              {(['MARKET', 'LIMIT'] as const).map((ot) => (
                <button
                  key={ot}
                  onClick={() => setOrderType(ot)}
                  className={`rounded px-2 py-0.5 font-mono transition ${
                    orderType === ot
                      ? isTerminal
                        ? 'bg-[#ffbd59] font-bold text-[#151515]'
                        : 'bg-emerald-500/20 font-semibold text-emerald-300'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {ot}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-3.5 space-y-2.5">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-xs text-slate-400">{t('الكمية', 'Quantity')}</label>
                <input
                  type="number"
                  step="0.001"
                  value={qty}
                  onChange={(e) => setQty(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-1.5 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">
                  {orderType === 'LIMIT' ? t('سعر Limit', 'Limit Price') : t('Trailing Stop %', 'Trailing %')}
                </label>
                {orderType === 'LIMIT' ? (
                  <input
                    type="number"
                    placeholder={lastPrice ? String(lastPrice) : 'Price'}
                    value={limitPrice}
                    onChange={(e) => setLimitPrice(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-1.5 font-mono text-xs text-white"
                  />
                ) : (
                  <input
                    type="number"
                    step="0.2"
                    placeholder="e.g. 1.5"
                    value={trailingPct}
                    onChange={(e) => setTrailingPct(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-1.5 font-mono text-xs text-white"
                  />
                )}
              </div>
            </div>

            {orderType === 'LIMIT' && (
              <label className="flex items-center gap-2 text-[11px] text-slate-300">
                <input
                  type="checkbox"
                  checked={postOnly}
                  onChange={(e) => setPostOnly(e.target.checked)}
                  className="accent-emerald-500"
                />
                {t('Post-Only (Maker لتقليل العمولة)', 'Post-Only (Maker fee)')}
              </label>
            )}

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-xs text-slate-400">Stop Loss</label>
                <input
                  type="number"
                  placeholder="Optional"
                  value={sl}
                  onChange={(e) => setSl(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-1.5 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">Take Profit</label>
                <input
                  type="number"
                  placeholder="Optional"
                  value={tp}
                  onChange={(e) => setTp(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-1.5 font-mono text-xs text-white"
                />
              </div>
            </div>

            {brokerId === 'binance' && sl && tp && (
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] text-emerald-300">
                {t(
                  'حماية OCO تلقائية: عند الشراء على Binance Testnet/Live سيتم إرسال أمر OCO مباشر على السيرفر للـ SL و TP.',
                  'Auto Server OCO: BUY orders on Binance Testnet/Live automatically submit a server-side OCO (SL + TP).'
                )}
              </div>
            )}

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

      {/* Multi-Symbol Sleeves Runner + Open Positions */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className={`p-5 ${cardCls}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-white">
                {t('تشغيل البوت متعدد الأزواج (Multi-Symbol Sleeves)', 'Multi-Symbol Strategy Sleeves')}
              </h3>
              <p className="text-xs text-slate-400">
                {t(
                  'يدعم تشغيل عدة أزواج بالتوازي مع حماية ضد التكرار، فترة تهدئة Cooldown، وإغلاق تلقائي للـ SL/TP.',
                  'Runs multiple symbols in parallel with 1-signal/candle dedupe, Cooldown, and auto SL/TP.'
                )}
              </p>
            </div>
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                activeSleeves.length > 0
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'bg-slate-800 text-slate-400'
              }`}
            >
              {activeSleeves.length} {t('نشط', 'Active')}
            </span>
          </div>

          <div className="mt-3.5 flex flex-wrap items-center gap-2">
            <select
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value)}
              className="flex-1 min-w-[160px] rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 text-xs text-white"
            >
              {strategies.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>

            <div className="flex items-center gap-1 rounded-lg border border-[#2a344d] bg-[#0b0e14] px-2 py-1.5 text-[11px]">
              <span className="text-slate-400">CD:</span>
              <input
                type="number"
                min={0}
                max={3600}
                value={cooldownSec}
                onChange={(e) => setCooldownSec(Number(e.target.value))}
                className="w-12 bg-transparent font-mono text-white focus:outline-none"
                title={t('فترة التهدئة بالثواني', 'Cooldown seconds')}
              />
              <span className="text-slate-500">s</span>
            </div>

            <button
              onClick={() => void toggleCurrentSleeve()}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold ${
                isCurrentSleeveRunning
                  ? 'bg-rose-500 text-white hover:bg-rose-400'
                  : isTerminal
                  ? 'bg-[#ffbd59] font-bold text-[#151515] hover:bg-[#ffca75]'
                  : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
              }`}
            >
              {isCurrentSleeveRunning ? <Square className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
              {isCurrentSleeveRunning ? t('إيقاف هذا الزوج', 'Stop Sleeve') : t('تشغيل الزوج', 'Start Sleeve')}
            </button>

            <button
              onClick={() => void stepBotOnce()}
              className="inline-flex items-center gap-1 rounded-lg border border-[#2a344d] bg-[#171d2c] px-3 py-2 text-xs text-slate-200 hover:text-white"
            >
              <StepForward className="h-3.5 w-3.5" />
              {t('فحص إشارة', 'Step')}
            </button>
          </div>

          {/* Active Sleeves Chips */}
          {activeSleeves.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {activeSleeves.map((slv) => (
                <span
                  key={slv.sleeve_id}
                  className="inline-flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-mono text-[11px] text-emerald-200"
                >
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400" />
                  {slv.sleeve_id} ({slv.strategy_id})
                  <button
                    onClick={() => void stopSpecificSleeve(slv.sleeve_id)}
                    className="rounded p-0.5 text-rose-300 hover:bg-rose-500/20"
                    title={t('إيقاف', 'Stop')}
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          )}

          <div className="mt-3 max-h-40 space-y-1.5 overflow-y-auto rounded-lg bg-[#0b0e14] p-3 font-mono text-[11px]">
            {botStatus.logs.length === 0 ? (
              <div className="text-slate-500">
                {t('لا توجد سجلات بعد — اضغط "فحص إشارة" أو "تشغيل الزوج".', 'No logs yet — press Step or Start Sleeve.')}
              </div>
            ) : (
              botStatus.logs.map((log, i) => (
                <div key={i} className="flex gap-2 text-slate-300">
                  <span
                    className={
                      log.level === 'ERROR'
                        ? 'text-rose-400'
                        : log.level === 'WARN'
                        ? 'text-amber-300'
                        : 'text-emerald-400'
                    }
                  >
                    [{log.level}]
                  </span>
                  <span className="truncate">{log.message}</span>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Open Positions */}
        <div className={`p-5 ${cardCls}`}>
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
                    <th className="py-2 text-end">SL / TP</th>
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
                      <td className="py-2.5 text-end text-slate-300">{fmtPrice(p.entry_price)}</td>
                      <td className="py-2.5 text-end text-[10px] text-slate-400">
                        {p.stop_loss ? `SL:${fmtPrice(p.stop_loss)}` : '—'} /{' '}
                        {p.take_profit ? `TP:${fmtPrice(p.take_profit)}` : '—'}
                      </td>
                      <td
                        dir="ltr"
                        className={`py-2.5 text-end font-semibold ${
                          p.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        {fmtMoney(p.unrealized_pnl, true)}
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

      {/* Confirm Paper Reset Modal */}
      {confirmReset && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
          <div className="w-full max-w-sm rounded-xl border border-amber-500/35 bg-[#121621] p-5 shadow-2xl">
            <h3 className="text-sm font-bold text-white">
              {t('إعادة ضبط حساب Paper؟', 'Reset Paper Account?')}
            </h3>
            <p className="mt-2 text-xs leading-relaxed text-slate-300">
              {t(
                `سيتم إغلاق ومسح جميع صفقات وسجل أوامر Paper للوسيط الحالي وإعادة الرصيد إلى ${formatMoney(10000, currency, { decimals: 0 })}.`,
                `This clears all open paper positions and order history for this broker and resets balance to ${formatMoney(10000, currency, { decimals: 0 })}.`
              )}
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                onClick={() => setConfirmReset(false)}
                className="rounded-lg border border-[#2a344d] px-3.5 py-1.5 text-xs text-slate-300"
              >
                {t('إلغاء', 'Cancel')}
              </button>
              <button
                onClick={() => void handleResetPaper()}
                className="rounded-lg bg-amber-500 px-4 py-1.5 text-xs font-bold text-slate-950 hover:bg-amber-400"
              >
                {t(
                  `تصفير وإعادة إلى ${formatMoney(10000, currency, { decimals: 0 })}`,
                  `Reset to ${formatMoney(10000, currency, { decimals: 0 })}`
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
