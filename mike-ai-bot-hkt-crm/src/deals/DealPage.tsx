import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiFetch } from '../auth/authApi'
import { ACTIVITY_KINDS, readError, type Activity, type Deal } from './types'

export function DealPage() {
  const { dealId } = useParams()
  const [deal, setDeal] = useState<Deal | null>(null)
  const [activities, setActivities] = useState<Activity[]>([])
  const [error, setError] = useState<string | null>(null)

  function load() {
    if (!dealId) return
    void apiFetch('/api/crm/deals')
      .then(async (response) => {
        if (!response.ok) throw new Error(await readError(response, 'Не удалось загрузить сделку'))
        return response.json() as Promise<Deal[]>
      })
      .then((items) => {
        const found = items.find((item) => item.id === dealId) ?? null
        setDeal(found)
        if (!found) setError('Сделка не найдена')
      })
      .catch((err: Error) => setError(err.message))
    void apiFetch(`/api/crm/deals/${dealId}/activities`)
      .then((response) => (response.ok ? response.json() : []))
      .then(setActivities)
  }

  useEffect(load, [dealId])

  async function onActivity(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const response = await apiFetch(`/api/crm/deals/${dealId}/activities`, {
      method: 'POST',
      body: JSON.stringify({ kind: form.get('kind'), body: form.get('body') }),
    })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось добавить запись'))
      return
    }
    event.currentTarget.reset()
    load()
  }

  async function onTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const due = String(form.get('due_at') || '')
    const response = await apiFetch(`/api/crm/deals/${dealId}/tasks`, {
      method: 'POST',
      body: JSON.stringify({ title: form.get('title'), due_at: `${due}:00+07:00` }),
    })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось поставить задачу'))
      return
    }
    event.currentTarget.reset()
    load()
  }

  async function createAdvertiser() {
    const response = await apiFetch(`/api/crm/deals/${dealId}/advertiser`, { method: 'POST' })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось создать рекламодателя'))
      return
    }
    load()
  }

  return (
    <main>
      <p><Link to="/">К сделкам</Link></p>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      {deal ? (
        <div className="crm-deal">
          <article className="glass-pane">
            <h1>{deal.company_name}</h1>
            <p>{deal.stage}</p>
            <p>{deal.owner_email}</p>
            {deal.category ? <p>Категория: {deal.category}</p> : null}
            {deal.source ? <p>Источник: {deal.source}</p> : null}
            {deal.description ? <p>{deal.description}</p> : null}
            {deal.site ? <p>{deal.site}</p> : null}
            <h2>Контакт</h2>
            <p>{deal.contact_name}</p>
            {deal.phone ? <p>{deal.phone}</p> : null}
            {deal.email ? <p>{deal.email}</p> : null}
            {deal.final_price != null ? <p>Итог: {deal.final_price} THB</p> : null}
            {deal.start_date ? <p>Размещение: {deal.start_date} — {deal.end_date}</p> : null}
            {deal.loss_reason ? <p>Отказ: {deal.loss_reason}</p> : null}
            {deal.stage === 'Оплачено' && !deal.advertiser_id ? (
              <button type="button" className="ice-button" onClick={() => void createAdvertiser()}>
                Создать рекламодателя
              </button>
            ) : null}
          </article>
          <section className="glass-pane">
            <h2>История</h2>
            <ul className="crm-feed">
              {activities.map((item) => (
                <li key={item.id}>
                  <strong>{labelKind(item.kind)}</strong>
                  <span>{item.created_at?.slice(0, 16).replace('T', ' ')}</span>
                  {item.body ? <p>{item.body}</p> : null}
                </li>
              ))}
            </ul>
            <form onSubmit={onActivity} className="crm-stack">
              <label className="cast-label">Запись
                <select className="glass-field" name="kind" defaultValue="note">
                  {ACTIVITY_KINDS.map((item) => (
                    <option key={item.value} value={item.value}>{item.label}</option>
                  ))}
                </select>
              </label>
              <label className="cast-label">Текст
                <textarea className="glass-field" name="body" rows={3} />
              </label>
              <button type="submit" className="ice-button">Добавить</button>
            </form>
          </section>
          <section className="glass-pane">
            <h2>Следующее действие</h2>
            <form onSubmit={onTask} className="crm-stack">
              <label className="cast-label">Действие<input className="glass-field" name="title" required /></label>
              <label className="cast-label">Когда<input className="glass-field" type="datetime-local" name="due_at" required /></label>
              <button type="submit" className="ice-button">Поставить</button>
            </form>
          </section>
        </div>
      ) : null}
    </main>
  )
}

function labelKind(kind: string): string {
  return ACTIVITY_KINDS.find((item) => item.value === kind)?.label ?? (kind === 'status' ? 'Статус' : kind === 'task' ? 'Задача' : kind)
}
