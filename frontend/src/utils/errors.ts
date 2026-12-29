/**
 * Converts technical backend/network errors into clear, actionable messages
 * in the active UI language (Arabic or English).
 */
export function formatUserError(err: unknown, lang: 'ar' | 'en'): string {
  const raw = err instanceof Error ? err.message : String(err ?? '')
  // Strip accidental Python KeyError single quotes or surrounding whitespace
  const msg = raw.trim().replace(/^['"]+|['"]+$/g, '')
  const lower = msg.toLowerCase()

  const t = (ar: string, en: string) => (lang === 'ar' ? ar : en)

  if (!msg) {
    return t(
      'حدث خطأ غير متوقع، يرجى المحاولة مرة أخرى.',
      'An unexpected error occurred. Please try again.'
    )
  }

  // Network / backend unreachable
  if (
    lower.includes('failed to fetch') ||
    lower.includes('networkerror') ||
    lower.includes('load failed') ||
    lower.includes('econnrefused') ||
    lower.includes('http 502') ||
    lower.includes('http 503')
  ) {
    return t(
      'تعذر الاتصال بالخادم حالياً — تأكد من أن خادم الـ Backend يعمل ثم أعد المحاولة.',
      'Cannot reach the backend server right now — make sure the backend is running and try again.'
    )
  }

  // Position not found (already closed or paper session restarted)
  if (lower.includes('position') && lower.includes('not found')) {
    return t(
      'هذه الصفقة لم تعد مفتوحة (قد تكون أُغلقت مسبقاً أو أُعيد تشغيل جلسة التداول التجريبي). تم تحديث القائمة تلقائياً.',
      'This position is no longer open (it may have already been closed or the paper session restarted). The list has been refreshed.'
    )
  }

  // Spot holding not found
  if (lower.includes('spot holding') && lower.includes('not found')) {
    return t(
      'هذا المركز غير موجود حالياً في حساب Spot. تم تحديث البيانات.',
      'This Spot holding is no longer available in the account. Data has been refreshed.'
    )
  }

  // Insufficient balance
  if (lower.includes('insufficient') && lower.includes('balance')) {
    const nums = msg.match(/\$[\d,.]+/g)
    if (nums && nums.length >= 2) {
      return t(
        `الرصيد المتاح غير كافٍ لتنفيذ هذه الصفقة (المطلوب ${nums[0]} والمتاح ${nums[1]}). قلّل الكمية أو أغلق بعض المراكز المفتوحة أولاً.`,
        `Insufficient available balance for this order (need ${nums[0]}, available ${nums[1]}). Reduce quantity or close some open positions first.`
      )
    }
    return t(
      'الرصيد المتاح غير كافٍ لتنفيذ هذه الصفقة. قلّل الكمية أو أغلق بعض المراكز المفتوحة أولاً.',
      'Insufficient available balance for this order. Reduce quantity or close open positions first.'
    )
  }

  // Short selling disabled (Binance Spot)
  if (lower.includes('short selling is disabled') || lower.includes('spot mode')) {
    return t(
      'البيع على المكشوف (Short) غير متاح في وضع Spot — يمكنك استخدام Paper Trading أو Exness أو Capital.com لصفقات البيع.',
      'Short selling is disabled in Spot mode — use Paper Trading, Exness, or Capital.com to open short positions.'
    )
  }

  // Missing API keys / credentials
  if (
    lower.includes('requires binance_api_key') ||
    lower.includes('requires api_key') ||
    lower.includes('not authenticated') ||
    lower.includes('unable to authenticate')
  ) {
    return t(
      'يتطلب هذا الوضع إدخال مفاتيح API أولاً من زر «مفاتيح API» في تبويب إدارة المنصات، أو التبديل إلى وضع PAPER للتجربة بدون مفاتيح.',
      'This mode requires API keys first (click API Keys in Broker Management), or switch to PAPER mode to test without keys.'
    )
  }

  // Invalid quantity / validation errors
  if (lower.includes('quantity') && (lower.includes('greater than') || lower.includes('valid number'))) {
    return t(
      'الكمية غير صالحة — يرجى إدخال رقم أكبر من صفر.',
      'Invalid quantity — please enter a number greater than zero.'
    )
  }

  // Insufficient candles
  if (lower.includes('insufficient candles')) {
    return t(
      'عدد الشموع التاريخية غير كافٍ لتشغيل الاختبار — جرّب زيادة عدد الشموع إلى 100 على الأقل.',
      'Not enough historical candles to run the backtest — try increasing the bar count to at least 100.'
    )
  }

  // Raw HTTP 500 fallback
  if (lower === 'http 500' || lower.includes('internal server error')) {
    return t(
      'واجه الخادم خطأً مؤقتاً أثناء معالجة الطلب — أعد المحاولة بعد لحظات.',
      'The server encountered a temporary error while processing your request — please try again.'
    )
  }

  return msg
}
