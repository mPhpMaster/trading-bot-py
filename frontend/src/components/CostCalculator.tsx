import React, { useMemo } from 'react'
import { Calculator } from 'lucide-react'
import { CurrencyCode, formatMoney } from '../utils/currency'
import { usePersistedState } from '../utils/usePersistedState'
import { DeskTheme } from './CommandCenter'

interface Props {
  lang: 'ar' | 'en'
  theme: DeskTheme
  currency: CurrencyCode
}

export const CostCalculator: React.FC<Props> = ({ lang, theme, currency }) => {
  const isTerminal = theme === 'terminal'
  const cardCls = isTerminal
    ? 'rounded border border-[#2f3337] bg-[#141719]'
    : 'rounded-xl border border-[#232b3e] bg-[#111622]'
  const [tradeValue, setTradeValue] = usePersistedState('mbtb_calc_value', 1000)
  const [commissionPct, setCommissionPct] = usePersistedState('mbtb_calc_comm', 0.1)
  const [tradesPerDay, setTradesPerDay] = usePersistedState('mbtb_calc_trades', 5)
  const [spreadBps, setSpreadBps] = usePersistedState('mbtb_calc_spread', 1.5)
  const [days, setDays] = usePersistedState('mbtb_calc_days', 30)

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)

  const calc = (comm: number, spread: number) => {
    const perTradeComm = tradeValue * (comm / 100) * 2
    const perTradeSpread = tradeValue * (spread / 10000)
    const daily = (perTradeComm + perTradeSpread) * tradesPerDay
    return {
      daily,
      period: daily * days,
      perTrade: perTradeComm + perTradeSpread,
    }
  }

  const custom = useMemo(() => calc(commissionPct, spreadBps), [tradeValue, commissionPct, tradesPerDay, spreadBps, days])
  const binance = useMemo(() => calc(0.1, 1.5), [tradeValue, tradesPerDay, days])
  const exness = useMemo(() => calc(0.035, 3.0), [tradeValue, tradesPerDay, days])
  const capital = useMemo(() => calc(0.0, 4.5), [tradeValue, tradesPerDay, days])

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className={`p-5 ${cardCls}`}>
          <div className="flex items-center gap-2">
            <Calculator className="h-4 w-4 text-emerald-400" />
            <h3 className="text-base font-semibold text-white">
              {t('حاسبة تكاليف التداول المتكرر', 'Trading Cost Calculator')}
            </h3>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            {t(
              'حساب تقديري لعمولة الدخول والخروج + السبريد على استراتيجية التداول المتكرر (ليس تسعيراً رسمياً).',
              'Estimated round-trip commission + spread impact for active strategies (illustrative).'
            )}
          </p>

          <div className="mt-5 space-y-4">
            <div>
              <div className="flex justify-between text-xs">
                <span className="text-slate-300">{t(`قيمة الصفقة (${currency})`, `Trade Size (${currency})`)}</span>
                <span dir="ltr" className="font-mono font-semibold text-white">
                  {formatMoney(tradeValue, currency, { decimals: 0 })}
                </span>
              </div>
              <input
                type="range"
                min={100}
                max={20000}
                step={100}
                value={tradeValue}
                onChange={(e) => setTradeValue(Number(e.target.value))}
                className="mt-1.5 w-full accent-emerald-500"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <span className="text-slate-300">{t('العمولة لكل عملية (%)', 'Commission per side (%)')}</span>
                <span className="font-mono font-semibold text-white">{commissionPct.toFixed(2)}%</span>
              </div>
              <input
                type="range"
                min={0}
                max={0.25}
                step={0.01}
                value={commissionPct}
                onChange={(e) => setCommissionPct(Number(e.target.value))}
                className="mt-1.5 w-full accent-emerald-500"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <span className="text-slate-300">{t('السبريد التقديري (bps)', 'Estimated Spread (bps)')}</span>
                <span className="font-mono font-semibold text-white">{spreadBps.toFixed(1)} bps</span>
              </div>
              <input
                type="range"
                min={0}
                max={15}
                step={0.5}
                value={spreadBps}
                onChange={(e) => setSpreadBps(Number(e.target.value))}
                className="mt-1.5 w-full accent-emerald-500"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-slate-400">{t('الصفقات المكتملة يومياً', 'Completed Trades / Day')}</label>
                <input
                  type="number"
                  min={1}
                  max={200}
                  value={tradesPerDay}
                  onChange={(e) => setTradesPerDay(Math.max(1, Number(e.target.value)))}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">{t('عدد الأيام', 'Days')}</label>
                <input
                  type="number"
                  min={1}
                  max={365}
                  value={days}
                  onChange={(e) => setDays(Math.max(1, Number(e.target.value)))}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
            </div>
          </div>
        </div>

        <div className="flex flex-col justify-between space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div className={`p-5 tabular-nums ${cardCls}`}>
              <div className="text-xs text-slate-400">{t('تكلفة يومية تقديرية', 'Estimated Daily Cost')}</div>
              <div dir="ltr" className="mt-2 font-mono text-2xl font-bold text-amber-300">
                {formatMoney(custom.daily, currency)}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {formatMoney(custom.perTrade, currency)} / {t('صفقة', 'round-trip')}
              </div>
            </div>
            <div className={`p-5 tabular-nums ${cardCls}`}>
              <div className="text-xs text-slate-400">
                {t(`تكلفة خلال ${days} يوم`, `Estimated ${days}-Day Cost`)}
              </div>
              <div dir="ltr" className="mt-2 font-mono text-2xl font-bold text-rose-400">
                {formatMoney(custom.period, currency)}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                {tradesPerDay * days} {t('صفقة إجمالاً', 'total trades')}
              </div>
            </div>
          </div>

          <div className={`p-5 ${cardCls}`}>
            <h4 className="text-sm font-semibold text-white">
              {t('مقارنة فورية لتكلفة المنصات الثلاث', 'Instant 3-Broker Cost Comparison')}
            </h4>
            <div className="mt-3 space-y-2.5 text-xs tabular-nums">
              {[
                { name: 'Binance Spot (0.10% + 1.5 bps)', res: binance },
                { name: 'Exness Raw (0.035% + 3.0 bps)', res: exness },
                { name: 'Capital.com CFD (0% + 4.5 bps)', res: capital },
              ].map((item) => (
                <div
                  key={item.name}
                  className="flex items-center justify-between rounded-lg bg-[#0d111b] px-3.5 py-2.5"
                >
                  <span className="text-slate-300">{item.name}</span>
                  <div dir="ltr" className="font-mono">
                    <span className="text-slate-400">{formatMoney(item.res.daily, currency)}/d</span>
                    <span className="mx-2 text-slate-600">·</span>
                    <span className="font-semibold text-white">{formatMoney(item.res.period, currency)}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
