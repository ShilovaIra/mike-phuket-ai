import { useEffect, useState } from 'react'
import { apiFetch } from '../auth/authApi'
import { readError } from '../deals/types'

type Figures = {
  new_leads: number
  in_progress: number
  proposals: number
  sales: number
  revenue: number
  average_check: number | null
  conversion: number | null
  active_advertisers: number
  potential: number
  expected_renewals: number
}

const CARDS: { key: keyof Figures; label: string; money?: boolean; ratio?: boolean }[] = [
  { key: 'new_leads', label: 'Новые лиды' },
  { key: 'in_progress', label: 'В работе' },
  { key: 'proposals', label: 'Предложения' },
  { key: 'sales', label: 'Продажи' },
  { key: 'revenue', label: 'Выручка', money: true },
  { key: 'average_check', label: 'Средний чек', money: true },
  { key: 'conversion', label: 'Конверсия', ratio: true },
  { key: 'active_advertisers', label: 'Активные рекламодатели' },
  { key: 'potential', label: 'Потенциал', money: true },
  { key: 'expected_renewals', label: 'Ожидаемые продления' },
]

export function DashboardPage() {
  const [figures, setFigures] = useState<Figures | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void apiFetch('/api/crm/dashboard')
      .then(async (response) => {
        if (!response.ok) throw new Error(await readError(response, 'Не удалось загрузить показатели'))
        return response.json() as Promise<Figures>
      })
      .then(setFigures)
      .catch((err: Error) => setError(err.message))
  }, [])

  return (
    <main>
      <h1>Показатели</h1>
      <p>Текущий месяц, время Бангкока.</p>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      <div className="stat-kpis">
        {CARDS.map((card) => (
          <article key={card.key} className="stat-card">
            <p>{card.label}</p>
            <strong>{figures ? format(figures[card.key], card) : '…'}</strong>
          </article>
        ))}
      </div>
    </main>
  )
}

function format(value: number | null, card: { money?: boolean; ratio?: boolean }): string {
  if (value == null) return '—'
  if (card.ratio) return `${Math.round(value * 100)}%`
  if (card.money) return `${value.toLocaleString('ru-RU')} THB`
  return String(value)
}
