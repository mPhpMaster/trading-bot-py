import React, { useState } from 'react'
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  KeyRound,
  Plug,
  PlugZap,
  ShieldCheck,
  Stethoscope,
  X,
  XCircle,
} from 'lucide-react'
import { BrokerInfo, BrokerVerifyReport, api } from '../api/client'
import { formatUserError } from '../utils/errors'
import { DeskTheme } from './CommandCenter'

interface Props {
  brokers: BrokerInfo[]
  configExport: Record<string, unknown>
  onRefresh: () => Promise<void>
  lang: 'ar' | 'en'
  theme: DeskTheme
}

export const BrokerCards: React.FC<Props> = ({ brokers, configExport, onRefresh, lang, theme }) => {
  const isTerminal = theme === 'terminal'
  const cardCls = isTerminal
    ? 'rounded border border-[#2f3337] bg-[#141719]'
    : 'rounded-xl border border-[#232b3e] bg-[#111622]'
  const [busyId, setBusyId] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [editing, setEditing] = useState<BrokerInfo | null>(null)
  const [form, setForm] = useState<Record<string, string>>({})
  const [feedback, setFeedback] = useState<string | null>(null)
  const [reports, setReports] = useState<Record<string, BrokerVerifyReport>>({})
  const [verifyingId, setVerifyingId] = useState<string | null>(null)

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)

  const handleVerify = async (broker: BrokerInfo) => {
    setVerifyingId(broker.id)
    setFeedback(null)
    try {
      const defaultSym = broker.id === 'exness' ? 'XAUUSD' : broker.id === 'capital' ? 'EURUSD' : 'BTCUSDT'
      const res = await api.verifyBroker(broker.id, defaultSym)
      setReports((prev) => ({ ...prev, [broker.id]: res.report }))
      await onRefresh()
    } catch (err) {
      setFeedback(formatUserError(err, lang))
    } finally {
      setVerifyingId(null)
    }
  }

  const handleModeSwitch = async (broker: BrokerInfo, mode: string) => {
    setBusyId(broker.id)
    setFeedback(null)
    try {
      await api.configureBroker(broker.id, { mode })
      await onRefresh()
    } catch (err) {
      setFeedback(formatUserError(err, lang))
    } finally {
      setBusyId(null)
    }
  }

  const handleToggleConnect = async (broker: BrokerInfo) => {
    setBusyId(broker.id)
    setFeedback(null)
    try {
      if (broker.connected) {
        await api.disconnectBroker(broker.id)
      } else {
        const res = await api.connectBroker(broker.id)
        if (!res.connected && res.broker.last_error) {
          setFeedback(formatUserError(res.broker.last_error, lang))
        }
      }
      await onRefresh()
    } catch (err) {
      setFeedback(formatUserError(err, lang))
    } finally {
      setBusyId(null)
    }
  }

  const openModal = (broker: BrokerInfo) => {
    setEditing(broker)
    setForm({ mode: broker.active_mode })
  }

  const saveCredentials = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!editing) return
    setBusyId(editing.id)
    try {
      await api.configureBroker(editing.id, form)
      await onRefresh()
      setEditing(null)
    } catch (err) {
      setFeedback(formatUserError(err, lang))
    } finally {
      setBusyId(null)
    }
  }

  const copyConfig = async () => {
    await navigator.clipboard.writeText(JSON.stringify(configExport, null, 2))
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const visibleBrokers = brokers.filter((b) =>
    ['binance', 'binance_futures', 'exness', 'capital', 'paper'].includes(b.id)
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#232b3e] pb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h2 className="text-xl font-semibold text-white">
              {t('إدارة المنصات والوسطاء', 'Broker Management')}
            </h2>
            <span className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-300">
              <ShieldCheck className="h-3.5 w-3.5" />
              Sandbox
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            {t(
              'نفس واجهة BaseBroker الموحدة تعمل على Binance و Exness و Capital.com بالإضافة إلى محرك Paper Trading.',
              'Unified BaseBroker interface powering Binance, Exness, Capital.com, and local Paper Trading.'
            )}
          </p>
        </div>

        <button
          onClick={copyConfig}
          className="inline-flex items-center gap-2 rounded-lg border border-[#2a344d] bg-[#151b29] px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-emerald-500/50 hover:text-white"
        >
          {copied ? <Check className="h-4 w-4 text-emerald-400" /> : <Copy className="h-4 w-4" />}
          {copied ? t('تم النسخ', 'Copied JSON') : t('نسخ الإعدادات', 'Copy configuration')}
        </button>
      </div>

      {feedback && (
        <div className="flex items-start justify-between gap-3 rounded-lg border border-rose-500/35 bg-rose-500/10 px-4 py-3 text-xs leading-relaxed text-rose-100">
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            <span>{feedback}</span>
          </div>
          <button
            onClick={() => setFeedback(null)}
            className="rounded p-0.5 text-rose-300 hover:bg-rose-500/20 hover:text-white"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {visibleBrokers.map((broker) => {
          const isBusy = busyId === broker.id
          return (
            <div
              key={broker.id}
              className={`flex flex-col justify-between p-5 transition hover:border-[#3c4559] ${cardCls}`}
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-semibold text-white">{broker.name}</h3>
                      {broker.id === 'binance' && (
                        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                          96/100
                        </span>
                      )}
                      {broker.id === 'exness' && (
                        <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-medium text-sky-300">
                          88/100
                        </span>
                      )}
                      {broker.id === 'capital' && (
                        <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 text-[10px] font-medium text-indigo-300">
                          85/100
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-400">{broker.category}</p>
                  </div>

                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
                      broker.connected
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        broker.connected ? 'bg-emerald-400' : 'bg-slate-500'
                      }`}
                    />
                    {broker.connected ? t('متصل', 'Connected') : t('غير متصل', 'Not connected')}
                  </span>
                </div>

                {/* Mode Switcher */}
                <div className="mt-4 flex flex-wrap items-center gap-1.5">
                  {broker.supported_modes.map((m) => (
                    <button
                      key={m}
                      disabled={isBusy}
                      onClick={() => handleModeSwitch(broker, m)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium uppercase tracking-wide transition ${
                        broker.active_mode === m
                          ? 'bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40'
                          : 'bg-[#171d2c] text-slate-400 hover:text-slate-200'
                      }`}
                    >
                      {m}
                    </button>
                  ))}
                </div>

                {/* Specs */}
                <div className="mt-4 grid grid-cols-3 gap-2 rounded-lg bg-[#0d111b] p-3 text-xs tabular-nums">
                  <div>
                    <div className="text-slate-500">{t('العمولة', 'Taker Fee')}</div>
                    <div className="mt-0.5 font-mono text-slate-200">
                      {((broker.fee_profile.taker_fee ?? 0) * 100).toFixed(3)}%
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">{t('السبريد', 'Spread')}</div>
                    <div className="mt-0.5 font-mono text-slate-200">
                      {(broker.fee_profile.spread_bps ?? 0).toFixed(1)} bps
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-500">{t('البيع المكشوف', 'Shorting')}</div>
                    <div className="mt-0.5 font-medium text-slate-200">
                      {broker.supports_short ? t('مدعوم', 'Yes') : t('Spot فقط', 'Spot only')}
                    </div>
                  </div>
                </div>

                {broker.last_error && (
                  <p className="mt-3 text-xs leading-relaxed text-rose-400">
                    {formatUserError(broker.last_error, lang)}
                  </p>
                )}

                {reports[broker.id] && (
                  <div className="mt-3 rounded-lg border border-white/10 bg-[#0b0e14] p-3 text-[11px]">
                    <div className="flex items-center justify-between border-b border-white/5 pb-1.5">
                      <span className="font-semibold text-slate-200">
                        {t('تقرير الفحص الحي', 'Live Diagnostic Report')} ({reports[broker.id].mode.toUpperCase()})
                      </span>
                      <button
                        onClick={() =>
                          setReports((prev) => {
                            const next = { ...prev }
                            delete next[broker.id]
                            return next
                          })
                        }
                        className="text-slate-500 hover:text-white"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                    <div className="mt-2 space-y-1.5">
                      {reports[broker.id].checks.map((chk) => (
                        <div key={chk.id} className="flex items-start gap-2">
                          {chk.ok ? (
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                          ) : (
                            <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                          )}
                          <div className="min-w-0 flex-1">
                            <span className="font-mono text-[10px] uppercase text-slate-400">{chk.id}: </span>
                            <span className={chk.ok ? 'text-slate-200' : 'text-rose-300'}>{chk.detail}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[#1e2538] pt-4">
                <button
                  disabled={isBusy}
                  onClick={() => handleToggleConnect(broker)}
                  className={`flex flex-1 items-center justify-center gap-2 rounded-lg px-3 py-2 text-xs font-semibold transition ${
                    broker.connected
                      ? 'border border-rose-500/30 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20'
                      : isTerminal
                      ? 'bg-[#ffbd59] font-bold text-[#151515] hover:bg-[#ffca75]'
                      : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
                  }`}
                >
                  {broker.connected ? <Plug className="h-3.5 w-3.5" /> : <PlugZap className="h-3.5 w-3.5" />}
                  {isBusy
                    ? '...'
                    : broker.connected
                    ? t('قطع الاتصال', 'Disconnect')
                    : t('اتصال', 'Connect')}
                </button>

                <button
                  disabled={verifyingId === broker.id}
                  onClick={() => void handleVerify(broker)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/35 bg-sky-500/10 px-3 py-2 text-xs font-medium text-sky-300 hover:bg-sky-500/20"
                  title={t(
                    'اختبار الاتصال، الرصيد، الشموع، الفلاتر، وDry-Run بدون أموال حقيقية',
                    'Test ping, account, candles, LOT_SIZE filters & signed dry-run without spending funds'
                  )}
                >
                  <Stethoscope className="h-3.5 w-3.5" />
                  {verifyingId === broker.id ? '...' : t('فحص تجريبي', 'Verify')}
                </button>

                {broker.id !== 'paper' && (
                  <button
                    onClick={() => openModal(broker)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a344d] bg-[#171d2c] px-3 py-2 text-xs font-medium text-slate-300 hover:border-slate-500 hover:text-white"
                  >
                    <KeyRound className="h-3.5 w-3.5" />
                    {t('مفاتيح API', 'API Keys')}
                  </button>
                )}
              </div>
            </div>
          )
        })}
      </div>

      {/* Credentials Modal */}
      {editing && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-xl border border-[#2a344d] bg-[#111622] p-6">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-white">
                {t('إعداد مفاتيح', 'Configure')} {editing.name}
              </h3>
              <button onClick={() => setEditing(null)} className="text-slate-400 hover:text-white">
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              {t(
                'تُحفظ المفاتيح في ذاكرة الجلسة فقط للتشغيل الآمن. للإنتاج استخدم ملف .env.',
                'Keys are stored in runtime memory only. Use .env for persistent deployments.'
              )}
            </p>

            <form onSubmit={saveCredentials} className="mt-4 space-y-3">
              <div>
                <label className="block text-xs text-slate-400">API Key</label>
                <input
                  type="text"
                  value={form.api_key || ''}
                  onChange={(e) => setForm({ ...form, api_key: e.target.value })}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white focus:border-emerald-500 focus:outline-none"
                  placeholder="Enter API Key..."
                />
              </div>

              {editing.id !== 'capital' && (
                <div>
                  <label className="block text-xs text-slate-400">API Secret</label>
                  <input
                    type="password"
                    value={form.api_secret || ''}
                    onChange={(e) => setForm({ ...form, api_secret: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white focus:border-emerald-500 focus:outline-none"
                    placeholder="Enter API Secret..."
                  />
                </div>
              )}

              {editing.id === 'exness' && (
                <div>
                  <label className="block text-xs text-slate-400">Account ID</label>
                  <input
                    type="text"
                    value={form.account_id || ''}
                    onChange={(e) => setForm({ ...form, account_id: e.target.value })}
                    className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white focus:border-emerald-500 focus:outline-none"
                    placeholder="Exness compatible account ID"
                  />
                </div>
              )}

              {editing.id === 'capital' && (
                <>
                  <div>
                    <label className="block text-xs text-slate-400">Identifier (Email)</label>
                    <input
                      type="email"
                      value={form.identifier || ''}
                      onChange={(e) => setForm({ ...form, identifier: e.target.value })}
                      className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none"
                      placeholder="user@example.com"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-400">API Password</label>
                    <input
                      type="password"
                      value={form.password || ''}
                      onChange={(e) => setForm({ ...form, password: e.target.value })}
                      className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none"
                      placeholder="Custom API password"
                    />
                  </div>
                </>
              )}

              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setEditing(null)}
                  className="rounded-lg border border-[#2a344d] px-4 py-2 text-xs text-slate-300"
                >
                  {t('إلغاء', 'Cancel')}
                </button>
                <button
                  type="submit"
                  className="rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400"
                >
                  {t('حفظ الإعدادات', 'Save')}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
