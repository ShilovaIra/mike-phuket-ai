import { useEffect, useRef, useState, type FormEvent } from 'react'
import { placeCategoriesApi, type PlaceCategory } from '../place-categories/placeCategoriesApi'
import placeholder from '../assets/placeholders/empty_picture_placeholder.jpg'
import { placesApi, type Place } from '../places/placesApi'
import { CollectionPlaceSelector } from './CollectionPlaceSelector'
import { CollectionPreview } from './CollectionPreview'
import {
  COLLECTION_INTERESTS,
  COLLECTION_STATUS_LABEL,
  collectionsApi,
  type Collection,
  type CollectionInput,
  type CollectionStatus,
} from './collectionsApi'

const emptyForm: CollectionInput = {
  title: '',
  description: '',
  status: 'draft',
  is_featured: false,
  interests: [],
  sort_order: 0,
  place_ids: [],
}

type Props = {
  collection?: Collection
  onClose: () => void
  onSaved: () => void
}

type CoverState = {
  previewUrl: string
  uploadToken: string | null
  uploading: boolean
  error: string | null
}

const emptyCover: CoverState = { previewUrl: '', uploadToken: null, uploading: false, error: null }
const MAX_PHOTO_BYTES = 5 * 1024 * 1024
const PHOTO_TYPES = ['image/png', 'image/jpeg']

function photoFileProblem(file: File): string | null {
  if (!PHOTO_TYPES.includes(file.type)) return 'Только JPEG или PNG'
  if (file.size > MAX_PHOTO_BYTES) return 'Файл больше 5 МБ'
  return null
}

function inputFromCollection(collection: Collection): CollectionInput {
  return {
    title: collection.title,
    description: collection.description,
    status: collection.status,
    is_featured: collection.is_featured,
    interests: [...collection.interests],
    sort_order: collection.sort_order,
    place_ids: [...collection.place_ids],
  }
}

function allowedStatuses(current?: CollectionStatus): CollectionStatus[] {
  if (!current) return ['draft', 'published']
  if (current === 'draft') return ['draft', 'published']
  if (current === 'published') return ['published', 'draft', 'archived']
  return ['archived', 'draft']
}

export function CollectionFormModal({ collection, onClose, onSaved }: Props) {
  const [form, setForm] = useState<CollectionInput>(
    collection ? inputFromCollection(collection) : emptyForm,
  )
  const [places, setPlaces] = useState<Place[]>([])
  const [categories, setCategories] = useState<PlaceCategory[]>([])
  const [error, setError] = useState<string | null>(null)
  const [ready, setReady] = useState(false)
  const [saving, setSaving] = useState(false)
  const [preview, setPreview] = useState(false)
  const [cover, setCover] = useState<CoverState>({
    ...emptyCover,
    previewUrl: collection?.cover_url ?? '',
  })
  const fileInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    let cancelled = false
    Promise.all([placesApi.list(), placeCategoriesApi.list()])
      .then(([loadedPlaces, loadedCategories]) => {
        if (cancelled) return
        setPlaces(loadedPlaces)
        setCategories(loadedCategories)
        setReady(true)
      })
      .catch((err: Error) => {
        if (!cancelled) {
          setError(err.message)
          setReady(true)
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  function setField<K extends keyof CollectionInput>(key: K, value: CollectionInput[K]) {
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  async function onCoverPicked(file: File | undefined) {
    if (!file) return
    const invalid = photoFileProblem(file)
    if (invalid) {
      setCover((prev) => ({ ...prev, uploadToken: null, error: invalid }))
      return
    }
    setCover((prev) => ({ ...prev, uploading: true, error: null }))
    try {
      const staged = await collectionsApi.uploadCover(file)
      setCover({
        previewUrl: staged.preview_url,
        uploadToken: staged.upload_token,
        uploading: false,
        error: null,
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Не удалось загрузить обложку'
      setCover((prev) => ({ ...prev, uploading: false, error: message }))
    }
  }

  function toggleInterest(id: string) {
    setForm((prev) => ({
      ...prev,
      interests: prev.interests.includes(id)
        ? prev.interests.filter((item) => item !== id)
        : [...prev.interests, id],
    }))
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (saving) return
    setSaving(true)
    setError(null)
    const payload: CollectionInput = {
      ...form,
      is_featured: form.status === 'archived' ? false : form.is_featured,
      cover_upload_token: cover.uploadToken ?? undefined,
    }
    try {
      if (collection) {
        await collectionsApi.update(collection.id, payload)
      } else {
        await collectionsApi.create(payload)
      }
      onSaved()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось сохранить')
      setSaving(false)
    }
  }

  const previewCollection: Collection = {
    id: collection?.id ?? 'preview',
    title: form.title,
    description: form.description,
    status: form.status,
    is_featured: form.is_featured,
    interests: form.interests,
    sort_order: form.sort_order,
    place_ids: form.place_ids,
    cover_url: cover.previewUrl || collection?.cover_url || null,
    created_at: collection?.created_at ?? '',
    updated_at: collection?.updated_at ?? '',
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={collection ? 'Изменить подборку' : 'Новая подборка'}
        className="mt-8 w-full max-w-2xl rounded-lg bg-white p-6 shadow-lg"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 className="mb-6 text-xl font-semibold tracking-tight">
          {collection ? 'Изменить подборку' : 'Новая подборка'}
        </h2>
        {!ready ? (
          <p>Загрузка…</p>
        ) : (
          <form onSubmit={onSubmit} className="flex flex-col gap-4">
            <label className="flex flex-col gap-1 text-sm">
              Название
              <input
                value={form.title}
                onChange={(event) => setField('title', event.target.value)}
                className="rounded border border-slate-300 bg-white px-3 py-2"
              />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              Описание
              <textarea
                value={form.description}
                onChange={(event) => setField('description', event.target.value)}
                className="rounded border border-slate-300 bg-white px-3 py-2"
                rows={3}
              />
            </label>
            <div className="flex flex-col gap-2 text-sm">
              <label htmlFor="collection-cover">Обложка</label>
              <img
                src={cover.previewUrl || placeholder}
                alt="Предпросмотр обложки"
                className="h-24 w-full max-w-xs rounded border border-slate-200 object-cover"
              />
              <input
                ref={fileInputRef}
                id="collection-cover"
                type="file"
                accept="image/png,image/jpeg"
                onChange={(event) => {
                  void onCoverPicked(event.target.files?.[0])
                }}
                disabled={cover.uploading}
                className="sr-only"
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={cover.uploading}
                className="self-start rounded border border-slate-300 bg-white px-4 py-2 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {cover.uploading ? 'Загружаем…' : cover.previewUrl ? 'Заменить файл' : 'Выбрать файл'}
              </button>
              <p className="text-slate-500">JPEG или PNG, до 5 МБ. Для публикации обложка обязательна.</p>
              {cover.error ? <p role="alert">{cover.error}</p> : null}
            </div>
            <fieldset className="flex flex-col gap-2 text-sm">
              <legend>Интересы</legend>
              {COLLECTION_INTERESTS.map((interest) => (
                <label key={interest.id} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={form.interests.includes(interest.id)}
                    onChange={() => toggleInterest(interest.id)}
                  />
                  {interest.label}
                </label>
              ))}
            </fieldset>
            <label className="flex flex-col gap-1 text-sm">
              Приоритет
              <input
                type="number"
                value={form.sort_order}
                onChange={(event) => setField('sort_order', Number(event.target.value))}
                className="rounded border border-slate-300 bg-white px-3 py-2"
              />
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={form.status === 'archived' ? false : form.is_featured}
                disabled={form.status === 'archived'}
                onChange={(event) => setField('is_featured', event.target.checked)}
              />
              Избранная
            </label>
            <label className="flex flex-col gap-1 text-sm">
              Статус
              <select
                value={form.status}
                onChange={(event) => {
                  const status = event.target.value as CollectionStatus
                  setForm((prev) => ({
                    ...prev,
                    status,
                    is_featured: status === 'archived' ? false : prev.is_featured,
                  }))
                }}
                className="rounded border border-slate-300 bg-white px-3 py-2"
              >
                {allowedStatuses(collection?.status).map((status) => (
                  <option key={status} value={status}>
                    {COLLECTION_STATUS_LABEL[status]}
                  </option>
                ))}
              </select>
            </label>
            <CollectionPlaceSelector
              places={places}
              categories={categories}
              selectedIds={form.place_ids}
              onChange={(place_ids) => setField('place_ids', place_ids)}
            />
            {error ? <p role="alert">{error}</p> : null}
            <div className="flex flex-wrap justify-end gap-2">
              <button
                type="button"
                onClick={() => setPreview(true)}
                className="rounded border border-slate-300 px-3 py-2 text-sm"
              >
                Предпросмотр
              </button>
              <button
                type="button"
                onClick={onClose}
                className="rounded border border-slate-300 px-3 py-2 text-sm"
              >
                Отмена
              </button>
              <button
                type="submit"
                disabled={saving || cover.uploading || cover.error !== null}
                className="rounded bg-slate-900 px-3 py-2 text-sm text-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saving ? 'Сохраняем…' : 'Сохранить'}
              </button>
            </div>
          </form>
        )}
      </div>
      {preview ? (
        <CollectionPreview
          collection={previewCollection}
          places={places}
          onClose={() => setPreview(false)}
        />
      ) : null}
    </div>
  )
}
