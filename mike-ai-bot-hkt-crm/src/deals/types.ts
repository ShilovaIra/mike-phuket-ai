export type Deal = {
  id: string
  company_name: string
  contact_name: string
  stage: string
  owner_email: string
  payment_status: string
  currency: string
  regular_price: number | null
  discount: number | null
  final_price: number | null
  start_date: string | null
  end_date: string | null
  loss_reason: string | null
  category?: string
  source?: string
  phone?: string
  email?: string
  site?: string
  description?: string
  instagram?: string
  address?: string
  job_title?: string
  language?: string
  advertiser_id?: string | null
  next_contact_at?: string | null
}

export type Package = {
  id: string
  name: string
  regular_price: number | null
}

export type CrmUserRow = {
  id: string
  email: string
  role: string
}

export type Activity = {
  id: string
  kind: string
  body: string
  created_at: string
}

export type TaskRow = {
  id: string
  deal_id: string
  company_name: string
  title: string
  due_at: string
  kind: string
}

export const STAGES = [
  'Новый лид',
  'Связались',
  'Есть интерес',
  'Переговоры',
  'Отправлено предложение',
  'Договор',
  'Оплачено',
  'Активный рекламодатель',
  'Связаться позже',
  'Отказ / Неактуально',
] as const

export const SOURCES = [
  'Холодный поиск',
  'Instagram',
  'Telegram',
  'TikTok',
  'Сайт',
  'Mike AI',
  'Рекомендация',
  'Входящая заявка',
  'Личная встреча',
  'Existing partner',
  'Другое',
]

export const LOSS_REASONS = [
  'Дорого',
  'Неинтересно',
  'Нет бюджета',
  'Уже используют другую рекламу',
  'Не видят ценности',
  'Не удалось связаться',
  'Другое',
]

export const ACTIVITY_KINDS: { value: string; label: string }[] = [
  { value: 'note', label: 'Заметка' },
  { value: 'call', label: 'Звонок' },
  { value: 'meeting', label: 'Встреча' },
  { value: 'message', label: 'Сообщение' },
  { value: 'proposal', label: 'Предложение' },
]

export async function readError(response: Response, fallback: string): Promise<string> {
  const body: unknown = await response.json().catch(() => null)
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
  }
  return fallback
}
