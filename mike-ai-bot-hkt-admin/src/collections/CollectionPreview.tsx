import type { Place } from '../places/placesApi'
import placeholder from '../assets/placeholders/empty_picture_placeholder.jpg'
import { COLLECTION_STATUS_LABEL, type Collection } from './collectionsApi'

type Props = {
  collection: Collection
  places: Place[]
  onClose: () => void
}

export function CollectionPreview({ collection, places, onClose }: Props) {
  const visibleCount = collection.place_ids.filter((id) => {
    const place = places.find((item) => item.id === id)
    return place?.is_active
  }).length

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Предпросмотр подборки"
        className="mt-8 w-full max-w-lg rounded-lg bg-white p-6 shadow-lg"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 className="mb-2 text-xl font-semibold tracking-tight">Предпросмотр</h2>
        <p className="mb-4 text-sm text-slate-600">
          Это административный предпросмотр. Публично видны только опубликованные подборки и
          активные места. Сейчас в каталоге доступно мест: {visibleCount}.
        </p>
        <img
          src={collection.cover_url || placeholder}
          alt=""
          className="mb-4 h-40 w-full rounded object-cover"
        />
        <p className="text-sm text-slate-500">{COLLECTION_STATUS_LABEL[collection.status]}</p>
        <h3 className="text-lg font-semibold">{collection.title || 'Без названия'}</h3>
        <p className="mb-4 text-sm text-slate-700">{collection.description || 'Без описания'}</p>
        <ol className="mb-4 list-decimal pl-5 text-sm">
          {collection.place_ids.map((id) => {
            const place = places.find((item) => item.id === id)
            return (
              <li key={id}>
                {place ? place.name : 'Место недоступно'}
                {place && !place.is_active ? ' · неактивно' : ''}
              </li>
            )
          })}
        </ol>
        <button
          type="button"
          onClick={onClose}
          className="rounded border border-slate-300 px-3 py-2 text-sm"
        >
          Закрыть
        </button>
      </div>
    </div>
  )
}
