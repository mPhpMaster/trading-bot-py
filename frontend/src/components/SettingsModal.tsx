import React, { useEffect, useState } from 'react'
import { AlertCircle, Bell, CheckCircle2, Send, Shield, X } from 'lucide-react'
import { NotificationSettings, RiskSettings, api } from '../api/client'
import { formatUserError } from '../utils/errors'
import { DeskTheme } from './CommandCenter'

interface Props {
  open: boolean
  onClose: () => void
  onSaved: () => Promise<void>
  lang: 'ar' | 'en'
  theme: DeskTheme
}

export const SettingsModal: React.FC<Props> = ({ open, onClose, onSaved, lang, theme }) => {
  const [section, setSection] = useState<'risk' | 'alerts'>('risk')
  const [risk, setRisk] = useState<RiskSettings>({
    risk_per_trade_pct: 1.0,
    max_position_pct: 25.0,
    max_open_positions: 5,
    max_daily_drawdown_pct: 5.0,
  })
  const [notif, setNotif] = useState<NotificationSettings | null>(null)
  const [tgToken, setTgToken] = useState('')
  const [tgChat, setTgChat] = useState('')
  const [discordUrl, setDiscordUrl] = useState('')
  const [enabled, setEnabled] = useState(false)
  const [notifyOrder, setNotifyOrder] = useState(true)
  const [notifySlTp, setNotifySlTp] = useState(true)
  const [notifyLock, setNotifyLock] = useState(true)

  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [statusMsg, setStatusMsg] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null)

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)
  const isTerminal = theme === 'terminal'

  useEffect(() => {
    if (!open) return
    setStatusMsg(null)
    void (async () => {
      try {
        const [rRes, nRes] = await Promise.all([api.getRiskSettings(), api.getNotificationSettings()])
        setRisk(rRes.risk)
        setNotif(nRes.notifications)
        setEnabled(nRes.notifications.enabled)
        setTgChat(nRes.notifications.telegram_chat_id)
        setNotifyOrder(nRes.notifications.notify_on_order)
        setNotifySlTp(nRes.notifications.notify_on_sl_tp)
        setNotifyLock(nRes.notifications.notify_on_risk_lock)
      } catch (err) {
        setStatusMsg({ tone: 'err', text: formatUserError(err, lang) })
      }
    })()
  }, [open, lang])

  if (!open) return null

  const saveRisk = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setStatusMsg(null)
    try {
      const res = await api.updateRiskSettings(risk)
      setRisk(res.risk)
      await onSaved()
      setStatusMsg({
        tone: 'ok',
        text: t('تم حفظ إعدادات إدارة المخاطر في قاعدة البيانات بنجاح.', 'Risk settings saved to SQLite.'),
      })
    } catch (err) {
      setStatusMsg({ tone: 'err', text: formatUserError(err, lang) })
    } finally {
      setSaving(false)
    }
  }

  const saveAlerts = async (e: React.FormEvent) => {
    e.preventDefault()
    setSaving(true)
    setStatusMsg(null)
    try {
      const payload: Record<string, unknown> = {
        enabled,
        telegram_chat_id: tgChat,
        notify_on_order: notifyOrder,
        notify_on_sl_tp: notifySlTp,
        notify_on_risk_lock: notifyLock,
      }
      if (tgToken.trim()) payload.telegram_bot_token = tgToken.trim()
      if (discordUrl.trim()) payload.discord_webhook_url = discordUrl.trim()
      const res = await api.updateNotificationSettings(payload)
      setNotif(res.notifications)
      setTgToken('')
      setDiscordUrl('')
      setStatusMsg({
        tone: 'ok',
        text: t('تم حفظ إعدادات التنبيهات بنجاح.', 'Notification settings saved.'),
      })
    } catch (err) {
      setStatusMsg({ tone: 'err', text: formatUserError(err, lang) })
    } finally {
      setSaving(false)
    }
  }

  const sendTest = async () => {
    setTesting(true)
    setStatusMsg(null)
    try {
      await api.testNotification()
      setStatusMsg({
        tone: 'ok',
        text: t('تم إرسال رسالة الاختبار بنجاح إلى قنواتك المفعّلة.', 'Test alert sent successfully!'),
      })
    } catch (err) {
      setStatusMsg({ tone: 'err', text: formatUserError(err, lang) })
    } finally {
      setTesting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div
        className={`w-full max-w-lg border p-5 shadow-2xl ${
          isTerminal
            ? 'rounded border-[#34383c] bg-[#141719]'
            : 'rounded-2xl border-[#2a344d] bg-[#111622]'
        }`}
      >
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <h3 className="text-sm font-bold text-white">
            {t('إعدادات المخاطر والتنبيهات', 'Risk & Alert Settings')}
          </h3>
          <button onClick={onClose} className="rounded p-1 text-slate-400 hover:bg-white/5 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-3 flex gap-1.5 rounded-lg bg-[#0b0e14] p-1 text-xs">
          <button
            onClick={() => {
              setSection('risk')
              setStatusMsg(null)
            }}
            className={`flex flex-1 items-center justify-center gap-1.5 rounded-md py-1.5 font-medium transition ${
              section === 'risk'
                ? isTerminal
                  ? 'bg-[#ffbd59] font-bold text-[#151515]'
                  : 'bg-emerald-500 font-semibold text-slate-950'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Shield className="h-3.5 w-3.5" />
            {t('إدارة المخاطر (Risk)', 'Risk Manager')}
          </button>
          <button
            onClick={() => {
              setSection('alerts')
              setStatusMsg(null)
            }}
            className={`flex flex-1 items-center justify-center gap-1.5 rounded-md py-1.5 font-medium transition ${
              section === 'alerts'
                ? isTerminal
                  ? 'bg-[#ffbd59] font-bold text-[#151515]'
                  : 'bg-emerald-500 font-semibold text-slate-950'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Bell className="h-3.5 w-3.5" />
            {t('تنبيهات Telegram / Discord', 'Telegram & Discord')}
          </button>
        </div>

        {statusMsg && (
          <div
            className={`mt-3 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs ${
              statusMsg.tone === 'ok'
                ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-200'
                : 'border-rose-500/35 bg-rose-500/10 text-rose-200'
            }`}
          >
            {statusMsg.tone === 'ok' ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
            ) : (
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
            )}
            <span>{statusMsg.text}</span>
          </div>
        )}

        {section === 'risk' ? (
          <form onSubmit={saveRisk} className="mt-4 space-y-3.5">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-slate-400">{t('المخاطرة لكل صفقة (%)', 'Risk per Trade (%)')}</label>
                <input
                  type="number"
                  step="0.1"
                  min={0.1}
                  max={20}
                  value={risk.risk_per_trade_pct}
                  onChange={(e) => setRisk({ ...risk, risk_per_trade_pct: Number(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">{t('أقصى حجم صفقة (% من الرصيد)', 'Max Position Size (%)')}</label>
                <input
                  type="number"
                  step="1"
                  min={2}
                  max={100}
                  value={risk.max_position_pct}
                  onChange={(e) => setRisk({ ...risk, max_position_pct: Number(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">{t('أقصى عدد مراكز مفتوحة', 'Max Open Positions')}</label>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={risk.max_open_positions}
                  onChange={(e) => setRisk({ ...risk, max_open_positions: Number(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">{t('قفل الخسارة اليومية (%)', 'Daily Drawdown Lock (%)')}</label>
                <input
                  type="number"
                  step="0.5"
                  min={0.5}
                  max={50}
                  value={risk.max_daily_drawdown_pct}
                  onChange={(e) => setRisk({ ...risk, max_daily_drawdown_pct: Number(e.target.value) })}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-[#2a344d] px-4 py-2 text-xs text-slate-300"
              >
                {t('إغلاق', 'Close')}
              </button>
              <button
                type="submit"
                disabled={saving}
                className={`rounded-lg px-4 py-2 text-xs font-bold ${
                  isTerminal
                    ? 'bg-[#ffbd59] text-[#151515] hover:bg-[#ffca75]'
                    : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
                }`}
              >
                {saving ? '...' : t('حفظ الإعدادات', 'Save Risk Config')}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={saveAlerts} className="mt-4 space-y-3">
            <label className="flex items-center justify-between rounded-lg border border-white/10 bg-[#0b0e14] px-3 py-2 text-xs">
              <span className="font-medium text-white">{t('تفعيل إرسال التنبيهات التلقائية', 'Enable Automated Alerts')}</span>
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                className="h-4 w-4 accent-emerald-500"
              />
            </label>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div>
                <label className="text-xs text-slate-400">
                  Telegram Bot Token {notif?.telegram_bot_token_set ? '✓' : ''}
                </label>
                <input
                  type="password"
                  value={tgToken}
                  onChange={(e) => setTgToken(e.target.value)}
                  placeholder={notif?.telegram_bot_token_set ? '•••••••• (Saved)' : '123456:ABC-DEF...'}
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
              <div>
                <label className="text-xs text-slate-400">Telegram Chat ID</label>
                <input
                  type="text"
                  value={tgChat}
                  onChange={(e) => setTgChat(e.target.value)}
                  placeholder="-1001234567890"
                  className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
                />
              </div>
            </div>

            <div>
              <label className="text-xs text-slate-400">
                Discord Webhook URL {notif?.discord_webhook_set ? '✓' : ''}
              </label>
              <input
                type="password"
                value={discordUrl}
                onChange={(e) => setDiscordUrl(e.target.value)}
                placeholder={notif?.discord_webhook_set ? '•••••••• (Saved)' : 'https://discord.com/api/webhooks/...'}
                className="mt-1 w-full rounded-lg border border-[#2a344d] bg-[#0b0e14] px-3 py-2 font-mono text-xs text-white"
              />
            </div>

            <div className="flex flex-wrap gap-4 pt-1 text-xs text-slate-300">
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={notifyOrder} onChange={(e) => setNotifyOrder(e.target.checked)} />
                {t('تنفيذ الأوامر', 'Order fills')}
              </label>
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={notifySlTp} onChange={(e) => setNotifySlTp(e.target.checked)} />
                {t('ضرب SL/TP', 'SL / TP hits')}
              </label>
              <label className="flex items-center gap-1.5">
                <input type="checkbox" checked={notifyLock} onChange={(e) => setNotifyLock(e.target.checked)} />
                {t('قفل الخسارة اليومية', 'Daily drawdown lock')}
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
              <button
                type="button"
                disabled={testing}
                onClick={() => void sendTest()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#2a344d] bg-[#171d2c] px-3 py-2 text-xs text-slate-200 hover:text-white"
              >
                <Send className="h-3.5 w-3.5" />
                {testing ? '...' : t('إرسال تنبيه تجريبي', 'Test Alert')}
              </button>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-lg border border-[#2a344d] px-4 py-2 text-xs text-slate-300"
                >
                  {t('إغلاق', 'Close')}
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className={`rounded-lg px-4 py-2 text-xs font-bold ${
                    isTerminal
                      ? 'bg-[#ffbd59] text-[#151515] hover:bg-[#ffca75]'
                      : 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
                  }`}
                >
                  {saving ? '...' : t('حفظ التنبيهات', 'Save Alerts')}
                </button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
