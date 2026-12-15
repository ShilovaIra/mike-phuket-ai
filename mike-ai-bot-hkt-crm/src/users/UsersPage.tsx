import { useEffect, useState, type FormEvent } from 'react'
import { apiFetch } from '../auth/authApi'
import { readError, type CrmUserRow } from '../deals/types'

export function UsersPage() {
  const [users, setUsers] = useState<CrmUserRow[]>([])
  const [error, setError] = useState<string | null>(null)

  function load() {
    void apiFetch('/api/crm/users')
      .then(async (response) => {
        if (!response.ok) throw new Error(await readError(response, 'Не удалось загрузить пользователей'))
        return response.json() as Promise<CrmUserRow[]>
      })
      .then(setUsers)
      .catch((err: Error) => setError(err.message))
  }

  useEffect(load, [])

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const response = await apiFetch('/api/crm/users', {
      method: 'POST',
      body: JSON.stringify({
        email: form.get('email'),
        password: form.get('password'),
        role: form.get('role'),
      }),
    })
    if (!response.ok) {
      setError(await readError(response, 'Не удалось создать пользователя'))
      return
    }
    event.currentTarget.reset()
    load()
  }

  return (
    <main>
      <h1>Пользователи</h1>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      <form className="glass-pane crm-create" onSubmit={onSubmit}>
        <label className="cast-label">Email<input className="glass-field" name="email" type="email" required /></label>
        <label className="cast-label">Пароль<input className="glass-field" name="password" type="password" required /></label>
        <label className="cast-label">Роль
          <select className="glass-field" name="role" defaultValue="manager">
            <option value="manager">Менеджер</option>
            <option value="admin">Админ</option>
          </select>
        </label>
        <button type="submit" className="ice-button">Добавить</button>
      </form>
      <ul className="crm-stack">
        {users.map((user) => (
          <li key={user.id}>{user.email} · {user.role === 'admin' ? 'Админ' : 'Менеджер'}</li>
        ))}
      </ul>
    </main>
  )
}
