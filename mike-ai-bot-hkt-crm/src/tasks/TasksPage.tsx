import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiFetch } from '../auth/authApi'
import { readError, type TaskRow } from '../deals/types'

const BUCKETS = ['Просрочено', 'Сегодня', 'Завтра', 'На этой неделе', 'Позже'] as const

export function TasksPage() {
  const [tasks, setTasks] = useState<TaskRow[]>([])
  const [error, setError] = useState<string | null>(null)

  function load() {
    void apiFetch('/api/crm/tasks')
      .then(async (response) => {
        if (!response.ok) throw new Error(await readError(response, 'Не удалось загрузить задачи'))
        return response.json() as Promise<TaskRow[]>
      })
      .then(setTasks)
      .catch((err: Error) => setError(err.message))
  }

  useEffect(load, [])

  async function done(id: string) {
    const response = await apiFetch(`/api/crm/tasks/${id}/done`, { method: 'POST' })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось закрыть задачу'))
      return
    }
    load()
  }

  return (
    <main>
      <h1>Задачи</h1>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      <div className="crm-board">
        {BUCKETS.map((bucket) => (
          <section key={bucket} className="glass-pane crm-column" aria-label={bucket}>
            <h2>{bucket}</h2>
            <ul>
              {tasks.filter((task) => bucketOf(task.due_at) === bucket).map((task) => (
                <li key={task.id} className={bucket === 'Просрочено' ? 'crm-overdue' : undefined}>
                  <Link to={`/deals/${task.deal_id}`}>{task.company_name}</Link>
                  <p>{task.title}</p>
                  <p className="crm-meta">{task.due_at.slice(0, 16).replace('T', ' ')}</p>
                  <button type="button" className="ghost-button" onClick={() => void done(task.id)}>Готово</button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </main>
  )
}

function bangkokDay(iso: string): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Bangkok' }).format(new Date(iso))
}

function addDays(day: string, count: number): string {
  const [year, month, date] = day.split('-').map(Number)
  const value = new Date(Date.UTC(year, month - 1, date + count))
  return value.toISOString().slice(0, 10)
}

function bucketOf(due: string): (typeof BUCKETS)[number] {
  const today = bangkokDay(new Date().toISOString())
  const day = bangkokDay(due)
  if (day < today) return 'Просрочено'
  if (day === today) return 'Сегодня'
  if (day === addDays(today, 1)) return 'Завтра'
  const weekday = new Date(`${today}T12:00:00+07:00`).getUTCDay()
  const untilSunday = weekday === 0 ? 0 : 7 - weekday
  const sunday = addDays(today, untilSunday)
  if (day <= sunday) return 'На этой неделе'
  return 'Позже'
}
