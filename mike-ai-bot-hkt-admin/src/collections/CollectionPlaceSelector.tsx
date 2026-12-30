import { useState } from 'react'
import type { PlaceCategory } from '../place-categories/placeCategoriesApi'
import type { Place } from '../places/placesApi'

type Props = {
  places: Place[]
  categories: PlaceCategory[]
  selectedIds: string[]
  onChange: (ids: string[]) => void
}

export function CollectionPlaceSelector({ places, categories, selectedIds, onChange }: Props) {
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState('')
  const selected = new Set(selectedIds)
  const labelFor = (slug: string) => categories.find((item) => item.slug === slug)?.label ?? slug

  const available = places.filter((place) => {
    if (selected.has(place.id)) return false
    if (category && place.category !== category) return false
    if (status === 'active' && !place.is_active) return false
    if (status === 'inactive' && place.is_active) return false
    const needle = query.trim().toLowerCase()
    if (!needle) return true
    return [place.name, place.blurb, labelFor(place.category)].some((value) =>
      value.toLowerCase().includes(needle),
    )
  })

  function move(index: number, delta: number) {
    const next = [...selectedIds]
    const target = index + delta
    if (target < 0 || target >= next.length) return
    const [item] = next.splice(index, 1)
    next.splice(target, 0, item)
    onChange(next)
  }

  return (
    <div className="flex flex-col gap-4">
      <div>
        <p className="mb-2 text-sm font-medium">Выбранные места: {selectedIds.length}</p>
        {selectedIds.length === 0 ? (
          <p className="text-sm text-slate-500">Места ещё не добавлены.</p>
        ) : (
          <ol className="flex flex-col gap-2">
            {selectedIds.map((id, index) => {
              const place = places.find((item) => item.id === id)
              const unavailable = !place
              const inactive = Boolean(place && !place.is_active)
              return (
                <li
                  key={id}
                  className="flex flex-wrap items-center gap-2 rounded border border-slate-200 px-3 py-2 text-sm"
                >
                  {place?.photos[0]?.url ? (
                    <img
                      src={place.photos[0].url}
                      alt=""
                      className="h-10 w-10 rounded object-cover"
                    />
                  ) : null}
                  <span className="min-w-0 flex-1">
                    {place ? place.name : 'Место недоступно'}
                    {inactive ? ' · неактивно, скрыто в каталоге' : ''}
                    {unavailable ? ' · нет в каталоге' : ''}
                  </span>
                  <button
                    type="button"
                    onClick={() => move(index, -1)}
                    disabled={index === 0}
                    aria-label={`Выше: ${place?.name ?? id}`}
                  >
                    Выше
                  </button>
                  <button
                    type="button"
                    onClick={() => move(index, 1)}
                    disabled={index === selectedIds.length - 1}
                    aria-label={`Ниже: ${place?.name ?? id}`}
                  >
                    Ниже
                  </button>
                  <button
                    type="button"
                    onClick={() => onChange(selectedIds.filter((item) => item !== id))}
                  >
                    Убрать
                  </button>
                </li>
              )
            })}
          </ol>
        )}
      </div>

      <div className="flex flex-col gap-2">
        <p className="text-sm font-medium">Каталог мест</p>
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Поиск по названию или описанию"
          aria-label="Поиск мест для подборки"
          className="rounded border border-slate-300 px-3 py-2 text-sm"
        />
        <div className="flex flex-wrap gap-2">
          <select
            aria-label="Категория места"
            value={category}
            onChange={(event) => setCategory(event.target.value)}
            className="rounded border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Все категории</option>
            {categories.map((item) => (
              <option key={item.slug} value={item.slug}>
                {item.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Активность места"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="rounded border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Все статусы</option>
            <option value="active">Активные</option>
            <option value="inactive">Неактивные</option>
          </select>
        </div>
        <ul className="max-h-56 overflow-y-auto rounded border border-slate-200">
          {available.length === 0 ? (
            <li className="px-3 py-2 text-sm text-slate-500">Нет подходящих мест.</li>
          ) : (
            available.map((place) => (
              <li
                key={place.id}
                className="flex items-center justify-between gap-2 border-b border-slate-100 px-3 py-2 text-sm"
              >
                <span className="flex items-center gap-2">
                  {place.photos[0]?.url ? (
                    <img
                      src={place.photos[0].url}
                      alt=""
                      className="h-10 w-10 rounded object-cover"
                    />
                  ) : null}
                  <span>
                    {place.name}
                    {!place.is_active ? ' · неактивно, скрыто в каталоге' : ''}
                  </span>
                </span>
                <button type="button" onClick={() => onChange([...selectedIds, place.id])}>
                  Добавить
                </button>
              </li>
            ))
          )}
        </ul>
      </div>
    </div>
  )
}
