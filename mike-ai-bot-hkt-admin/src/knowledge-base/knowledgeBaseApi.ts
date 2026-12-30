import { apiFetch } from '../auth/authApi'

export type KnowledgeBaseEntry = {
  id: string
  partner_id: string | null
  place_id: string | null
  advertiser_id: string | null
  name: string
  kind: string
  blurb: string
  referral_url: string
  maps_url: string
  contacts?: { kind: string; label: string; url: string }[]
  in_chat: boolean
  index_status?: 'pending' | 'indexed' | 'failed'
  indexed_at?: string | null
}

const INDEX_LABEL: Record<string, string> = {
  indexed: 'В индексе',
  pending: 'Ожидает',
  failed: 'Ошибка',
}

export function indexStatusLabel(status?: string): string {
  return INDEX_LABEL[status ?? ''] ?? 'Ожидает'
}

export const knowledgeBaseApi = {
  async list(): Promise<KnowledgeBaseEntry[]> {
    const response = await apiFetch('/api/knowledge-base')
    if (!response.ok) throw new Error('Не удалось загрузить базу знаний')
    return response.json()
  },

  async add(
    body: { partner_id: string } | { place_id: string } | { advertiser_id: string },
  ): Promise<KnowledgeBaseEntry> {
    const response = await apiFetch('/api/knowledge-base', {
      method: 'POST',
      body: JSON.stringify(body),
    })
    if (!response.ok) throw new Error('Не удалось добавить в базу знаний')
    return response.json()
  },

  async remove(id: string): Promise<void> {
    const response = await apiFetch(`/api/knowledge-base/${id}`, { method: 'DELETE' })
    if (!response.ok) throw new Error('Не удалось удалить из базы знаний')
  },

  async reindex(): Promise<void> {
    const response = await apiFetch('/api/search-index/reindex', { method: 'POST' })
    if (!response.ok) throw new Error('Не удалось обновить индекс')
  },
}
