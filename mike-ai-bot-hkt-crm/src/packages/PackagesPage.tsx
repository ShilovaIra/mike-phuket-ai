import { useEffect, useState, type FormEvent } from 'react'
import { useOutletContext } from 'react-router-dom'
import { apiFetch } from '../auth/authApi'
import type { DeskContext } from '../auth/RequireAuth'
import { readError, type Package } from '../deals/types'

export function PackagesPage() {
  const { role } = useOutletContext<DeskContext>()
  const [packages, setPackages] = useState<Package[]>([])
  const [error, setError] = useState<string | null>(null)

  function load() {
    void apiFetch('/api/crm/packages')
      .then(async (response) => {
        if (!response.ok) throw new Error(await readError(response, 'Не удалось загрузить тарифы'))
        return response.json() as Promise<Package[]>
      })
      .then(setPackages)
      .catch((err: Error) => setError(err.message))
  }

  useEffect(load, [])

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const rawPrice = String(form.get('regular_price') ?? '').trim()
    const response = await apiFetch('/api/crm/packages', {
      method: 'POST',
      body: JSON.stringify({
        name: form.get('name'),
        regular_price: rawPrice === '' ? null : Number(rawPrice),
      }),
    })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось создать тариф'))
      return
    }
    event.currentTarget.reset()
    setError(null)
    load()
  }

  async function onSubmit(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault()
    const price = Number(new FormData(event.currentTarget).get('regular_price'))
    const response = await apiFetch(`/api/crm/packages/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ regular_price: price }),
    })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось сохранить цену'))
      return
    }
    load()
  }

  return (
    <main>
      <h1>Тарифы</h1>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      {role === 'admin' ? (
        <form className="glass-pane crm-package-new" onSubmit={(event) => void onCreate(event)}>
          <label className="cast-label">
            Название
            <input className="glass-field" name="name" required />
          </label>
          <label className="cast-label">
            Цена, THB
            <input className="glass-field" name="regular_price" type="number" min="0" />
          </label>
          <button type="submit" className="ice-button">Добавить</button>
        </form>
      ) : null}
      <ul className="crm-packages">
        {packages.map((item) => (
          <li key={item.id} className="glass-pane crm-package">
            <h2>{item.name}</h2>
            <p>{item.regular_price == null ? 'Цена не задана' : `${item.regular_price} THB`}</p>
            {role === 'admin' ? (
              <form onSubmit={(event) => void onSubmit(event, item.id)} className="crm-price">
                <label className="cast-label">
                  Цена, THB
                  <input className="glass-field" name="regular_price" type="number" min="0" required defaultValue={item.regular_price ?? ''} />
                </label>
                <button type="submit" className="ice-button">Сохранить</button>
              </form>
            ) : null}
          </li>
        ))}
      </ul>
    </main>
  )
}
