import { apiErrorMessage, apiFetch } from '../auth/authApi'

export type CollectionStatus = 'draft' | 'published' | 'archived'

export type Collection = {
  id: string
  title: string
  description: string
  status: CollectionStatus
  is_featured: boolean
  interests: string[]
  sort_order: number
  place_ids: string[]
  cover_url: string | null
  created_at: string
  updated_at: string
}

export type CollectionInput = {
  title: string
  description: string
  status: CollectionStatus
  is_featured: boolean
  interests: string[]
  sort_order: number
  place_ids: string[]
  cover_upload_token?: string
}

export type StagedCollectionCover = {
  upload_token: string
  preview_url: string
}

async function readCollection(response: Response, fallback: string): Promise<Collection> {
  if (!response.ok) {
    throw new Error(await apiErrorMessage(response, fallback))
  }
  return response.json() as Promise<Collection>
}

export const collectionsApi = {
  async list(): Promise<Collection[]> {
    const response = await apiFetch('/api/collections')
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Не удалось загрузить подборки'))
    }
    const data: unknown = await response.json()
    if (!Array.isArray(data)) {
      throw new Error('Не удалось загрузить подборки (ответ не список)')
    }
    return data as Collection[]
  },

  async get(id: string): Promise<Collection> {
    return readCollection(
      await apiFetch(`/api/collections/${encodeURIComponent(id)}`),
      'Не удалось загрузить подборку',
    )
  },

  async create(input: CollectionInput): Promise<Collection> {
    return readCollection(
      await apiFetch('/api/collections', { method: 'POST', body: JSON.stringify(input) }),
      'Не удалось создать подборку',
    )
  },

  async update(id: string, input: Partial<CollectionInput>): Promise<Collection> {
    return readCollection(
      await apiFetch(`/api/collections/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: JSON.stringify(input),
      }),
      'Не удалось сохранить подборку',
    )
  },

  async remove(id: string): Promise<void> {
    const response = await apiFetch(`/api/collections/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Не удалось удалить подборку'))
    }
  },

  async uploadCover(file: File): Promise<StagedCollectionCover> {
    const body = new FormData()
    body.append('file', file)
    const response = await apiFetch('/api/collection-photos/uploads', { method: 'POST', body })
    if (!response.ok) {
      throw new Error(await apiErrorMessage(response, 'Не удалось загрузить обложку'))
    }
    return response.json() as Promise<StagedCollectionCover>
  },
}

export const COLLECTION_INTERESTS: { id: string; label: string }[] = [
  { id: 'beaches', label: 'Пляжи' },
  { id: 'food', label: 'Еда' },
  { id: 'walks', label: 'Прогулки' },
  { id: 'viewpoints', label: 'Смотровые' },
  { id: 'excursions', label: 'Экскурсии' },
]

export const COLLECTION_STATUS_LABEL: Record<CollectionStatus, string> = {
  draft: 'Черновик',
  published: 'Опубликована',
  archived: 'В архиве',
}
