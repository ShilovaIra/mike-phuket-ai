import { apiFetch } from '../auth/authApi'
import type { StagedLogo } from '../partners/partnersApi'

export type Advertiser = {
  id: string
  name: string
  blurb: string
  logo_path: string
  logo_url: string
  whatsapp: string
  telegram: string
  site: string
  phone: string
  is_active: boolean
  sort_order: number
}

export type AdvertiserInput = {
  name: string
  blurb: string
  whatsapp: string
  telegram: string
  site: string
  phone: string
  is_active: boolean
  sort_order: number
}

async function detailOr(response: Response, fallback: string): Promise<string> {
  const body: unknown = await response.json().catch(() => null)
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
  }
  return fallback
}

export const advertisersApi = {
  async list(): Promise<Advertiser[]> {
    const response = await apiFetch('/api/advertisers')
    if (!response.ok) throw new Error('Не удалось загрузить рекламодателей')
    return response.json()
  },

  async get(id: string): Promise<Advertiser | null> {
    const advertisers = await advertisersApi.list()
    return advertisers.find((item) => item.id === id) ?? null
  },

  async create(input: AdvertiserInput): Promise<Advertiser> {
    const response = await apiFetch('/api/advertisers', {
      method: 'POST',
      body: JSON.stringify(input),
    })
    if (!response.ok) throw new Error(await detailOr(response, 'Не удалось создать рекламодателя'))
    return response.json()
  },

  async update(id: string, input: AdvertiserInput): Promise<Advertiser> {
    const response = await apiFetch(`/api/advertisers/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(input),
    })
    if (!response.ok) throw new Error(await detailOr(response, 'Не удалось сохранить рекламодателя'))
    return response.json()
  },

  async remove(id: string): Promise<void> {
    const response = await apiFetch(`/api/advertisers/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    })
    if (!response.ok) throw new Error(await detailOr(response, 'Не удалось удалить рекламодателя'))
  },

  async uploadLogo(file: File): Promise<StagedLogo> {
    const body = new FormData()
    body.append('file', file)
    const response = await apiFetch('/api/partner-logos/uploads', { method: 'POST', body })
    if (!response.ok) throw new Error(await detailOr(response, 'Не удалось загрузить логотип'))
    return response.json()
  },

  async linkLogo(id: string, uploadToken: string): Promise<Advertiser> {
    const response = await apiFetch(`/api/advertisers/${encodeURIComponent(id)}/logo`, {
      method: 'PUT',
      body: JSON.stringify({ upload_token: uploadToken }),
    })
    if (!response.ok) throw new Error(await detailOr(response, 'Не удалось привязать логотип'))
    return response.json()
  },

  async removeLogo(id: string): Promise<Advertiser> {
    const response = await apiFetch(`/api/advertisers/${encodeURIComponent(id)}/logo`, {
      method: 'DELETE',
    })
    if (!response.ok) throw new Error(await detailOr(response, 'Не удалось удалить логотип'))
    return response.json()
  },
}
