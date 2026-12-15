import { useEffect, useState, type DragEvent, type FormEvent } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { apiFetch } from '../auth/authApi'
import type { DeskContext } from '../auth/RequireAuth'
import {
  LOSS_REASONS,
  SOURCES,
  STAGES,
  readError,
  type CrmUserRow,
  type Deal,
  type Package,
} from './types'

type Gate =
  | { kind: 'paid'; dealId: string }
  | { kind: 'loss'; dealId: string }
  | { kind: 'later'; dealId: string }

export function DealsPage() {
  const { role } = useOutletContext<DeskContext>()
  const [deals, setDeals] = useState<Deal[] | null>(null)
  const [packages, setPackages] = useState<Package[]>([])
  const [users, setUsers] = useState<CrmUserRow[]>([])
  const [error, setError] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [stage, setStage] = useState('')
  const [category, setCategory] = useState('')
  const [source, setSource] = useState('')
  const [packageId, setPackageId] = useState('')
  const [ownerEmail, setOwnerEmail] = useState('')
  const [relation, setRelation] = useState('all')
  const [nextOn, setNextOn] = useState('')
  const [creating, setCreating] = useState(false)
  const [gate, setGate] = useState<Gate | null>(null)

  function load() {
    const params = new URLSearchParams()
    if (q.trim()) params.set('q', q.trim())
    if (stage) params.set('stage', stage)
    if (category.trim()) params.set('category', category.trim())
    if (source) params.set('source', source)
    if (packageId) params.set('package_id', packageId)
    if (ownerEmail) params.set('owner_email', ownerEmail)
    if (relation !== 'all') params.set('relation', relation)
    if (nextOn) params.set('next_on', nextOn)
    const query = params.toString()
    return apiFetch(`/api/crm/deals${query ? `?${query}` : ''}`)
      .then(async (response) => {
        if (!response.ok) throw new Error(await readError(response, 'Не удалось загрузить сделки'))
        return response.json() as Promise<Deal[]>
      })
      .then(setDeals)
      .catch((err: Error) => setError(err.message))
  }

  useEffect(() => {
    void load()
    // Filters are applied when the manager changes them.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, stage, category, source, packageId, ownerEmail, relation, nextOn])

  useEffect(() => {
    void apiFetch('/api/crm/packages')
      .then((response) => (response.ok ? response.json() : []))
      .then(setPackages)
    if (role === 'admin') {
      void apiFetch('/api/crm/users')
        .then((response) => (response.ok ? response.json() : []))
        .then(setUsers)
    }
  }, [role])

  async function move(dealId: string, nextStage: string) {
    setError(null)
    if (nextStage === 'Оплачено') {
      setGate({ kind: 'paid', dealId })
      return
    }
    if (nextStage === 'Отказ / Неактуально') {
      setGate({ kind: 'loss', dealId })
      return
    }
    if (nextStage === 'Связаться позже') {
      setGate({ kind: 'later', dealId })
      return
    }
    const response = await apiFetch(`/api/crm/deals/${dealId}`, {
      method: 'PATCH',
      body: JSON.stringify({ stage: nextStage }),
    })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось перенести сделку'))
      return
    }
    await load()
  }

  function onDrop(nextStage: string, event: DragEvent) {
    event.preventDefault()
    const dealId = event.dataTransfer.getData('text/plain')
    if (!dealId) return
    const current = deals?.find((deal) => deal.id === dealId)
    if (current?.stage === nextStage) return
    void move(dealId, nextStage)
  }

  return (
    <main>
      <header className="crm-toolbar">
        <h1>Сделки</h1>
        <button type="button" className="ice-button" onClick={() => setCreating((open) => !open)}>
          Новая сделка
        </button>
      </header>
      {creating ? (
        <CreateDeal
          onClose={() => setCreating(false)}
          onCreated={() => {
            setCreating(false)
            void load()
          }}
        />
      ) : null}
      <form className="crm-filters" onSubmit={(event) => event.preventDefault()}>
        <label className="cast-label">
          Поиск
          <input className="glass-field" value={q} onChange={(event) => setQ(event.target.value)} placeholder="Компания, контакт, телефон, email" />
        </label>
        <label className="cast-label">
          Статус
          <select className="glass-field" value={stage} onChange={(event) => setStage(event.target.value)}>
            <option value="">Все</option>
            {STAGES.map((item) => (
              <option key={item} value={item}>{item}</option>
            ))}
          </select>
        </label>
        <label className="cast-label">
          Категория
          <input className="glass-field" value={category} onChange={(event) => setCategory(event.target.value)} />
        </label>
        <label className="cast-label">
          Источник
          <select className="glass-field" value={source} onChange={(event) => setSource(event.target.value)}>
            <option value="">Все</option>
            {SOURCES.map((item) => (
              <option key={item} value={item}>{item}</option>
            ))}
          </select>
        </label>
        <label className="cast-label">
          Тариф
          <select className="glass-field" value={packageId} onChange={(event) => setPackageId(event.target.value)}>
            <option value="">Все</option>
            {packages.map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
        </label>
        {role === 'admin' ? (
          <label className="cast-label">
            Менеджер
            <select className="glass-field" value={ownerEmail} onChange={(event) => setOwnerEmail(event.target.value)}>
              <option value="">Все</option>
              {users.map((item) => (
                <option key={item.id} value={item.email}>{item.email}</option>
              ))}
            </select>
          </label>
        ) : null}
        <label className="cast-label">
          Следующий контакт
          <input className="glass-field" type="date" value={nextOn} onChange={(event) => setNextOn(event.target.value)} />
        </label>
        <label className="cast-label">
          Состояние
          <select className="glass-field" value={relation} onChange={(event) => setRelation(event.target.value)}>
            <option value="all">Все</option>
            <option value="active">Активный</option>
            <option value="finished">Завершённый</option>
          </select>
        </label>
      </form>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      {gate ? (
        <GateDialog
          gate={gate}
          packages={packages}
          onClose={() => setGate(null)}
          onDone={() => {
            setGate(null)
            void load()
          }}
          onError={setError}
        />
      ) : null}
      <div className="crm-board" aria-label="Доска сделок">
        {STAGES.map((column) => (
          <section
            key={column}
            className="glass-pane crm-column"
            aria-label={column}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => onDrop(column, event)}
          >
            <h2>{column}</h2>
            <ul>
              {(deals ?? [])
                .filter((deal) => deal.stage === column)
                .map((deal) => (
                  <li
                    key={deal.id}
                    draggable
                    onDragStart={(event) => event.dataTransfer.setData('text/plain', deal.id)}
                  >
                    <Link to={`/deals/${deal.id}`}>{deal.company_name}</Link>
                    {deal.next_contact_at ? <p className="crm-meta">{deal.next_contact_at.slice(0, 16).replace('T', ' ')}</p> : null}
                  </li>
                ))}
            </ul>
          </section>
        ))}
      </div>
    </main>
  )
}

function CreateDeal({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [error, setError] = useState<string | null>(null)

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const potential = String(form.get('potential_amount') || '')
    const response = await apiFetch('/api/crm/deals', {
      method: 'POST',
      body: JSON.stringify({
        company_name: form.get('company_name'),
        contact_name: form.get('contact_name'),
        category: form.get('category'),
        source: form.get('source'),
        phone: form.get('phone'),
        email: form.get('email'),
        site: form.get('site'),
        description: form.get('description'),
        potential_amount: potential ? Number(potential) : null,
      }),
    })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось создать сделку'))
      return
    }
    onCreated()
  }

  return (
    <form className="glass-pane crm-create" onSubmit={onSubmit}>
      <h2>Новая сделка</h2>
      <label className="cast-label">Компания<input className="glass-field" name="company_name" required /></label>
      <label className="cast-label">Контакт<input className="glass-field" name="contact_name" required /></label>
      <label className="cast-label">Категория<input className="glass-field" name="category" /></label>
      <label className="cast-label">
        Источник
        <select className="glass-field" name="source" defaultValue="">
          <option value="">Не выбран</option>
          {SOURCES.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
      </label>
      <label className="cast-label">Телефон<input className="glass-field" name="phone" /></label>
      <label className="cast-label">Email<input className="glass-field" name="email" type="email" /></label>
      <label className="cast-label">Сайт<input className="glass-field" name="site" /></label>
      <label className="cast-label">Потенциал, THB<input className="glass-field" name="potential_amount" type="number" min="0" /></label>
      <label className="cast-label">Описание<textarea className="glass-field" name="description" rows={3} /></label>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      <div className="roster-form-actions">
        <button type="submit" className="ice-button">Создать</button>
        <button type="button" className="ghost-button" onClick={onClose}>Отмена</button>
      </div>
    </form>
  )
}

function GateDialog({
  gate,
  packages,
  onClose,
  onDone,
  onError,
}: {
  gate: Gate
  packages: Package[]
  onClose: () => void
  onDone: () => void
  onError: (message: string) => void
}) {
  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    if (gate.kind === 'later') {
      const due = String(form.get('due_at') || '')
      const task = await apiFetch(`/api/crm/deals/${gate.dealId}/tasks`, {
        method: 'POST',
        body: JSON.stringify({ title: form.get('title'), due_at: `${due}:00+07:00` }),
      })
      if (!task.ok) {
        onError(await readError(task, 'Не удалось поставить задачу'))
        return
      }
    }
    const body =
      gate.kind === 'paid'
        ? {
            stage: 'Оплачено',
            package_id: form.get('package_id'),
            start_date: form.get('start_date'),
            end_date: form.get('end_date'),
            final_price: Number(form.get('final_price')),
          }
        : gate.kind === 'loss'
          ? { stage: 'Отказ / Неактуально', loss_reason: form.get('loss_reason') }
          : { stage: 'Связаться позже' }
    const response = await apiFetch(`/api/crm/deals/${gate.dealId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    })
    if (!response.ok) {
      onError(await readError(response, 'Не удалось перенести сделку'))
      return
    }
    onDone()
  }

  return (
    <form className="glass-pane crm-create" onSubmit={onSubmit}>
      <h2>
        {gate.kind === 'paid' ? 'Оплата' : gate.kind === 'loss' ? 'Причина отказа' : 'Следующее действие'}
      </h2>
      {gate.kind === 'paid' ? (
        <>
          <label className="cast-label">Тариф
            <select className="glass-field" name="package_id" required>
              {packages.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}{item.regular_price == null ? '' : ` · ${item.regular_price} THB`}
                </option>
              ))}
            </select>
          </label>
          <label className="cast-label">Начало<input className="glass-field" type="date" name="start_date" required /></label>
          <label className="cast-label">Окончание<input className="glass-field" type="date" name="end_date" required /></label>
          <label className="cast-label">Итог, THB<input className="glass-field" type="number" name="final_price" min="0" required /></label>
        </>
      ) : null}
      {gate.kind === 'loss' ? (
        <label className="cast-label">Причина
          <select className="glass-field" name="loss_reason" required>
            {LOSS_REASONS.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
      ) : null}
      {gate.kind === 'later' ? (
        <>
          <label className="cast-label">Действие<input className="glass-field" name="title" required /></label>
          <label className="cast-label">Когда<input className="glass-field" type="datetime-local" name="due_at" required /></label>
        </>
      ) : null}
      <div className="roster-form-actions">
        <button type="submit" className="ice-button">Сохранить</button>
        <button type="button" className="ghost-button" onClick={onClose}>Отмена</button>
      </div>
    </form>
  )
}
