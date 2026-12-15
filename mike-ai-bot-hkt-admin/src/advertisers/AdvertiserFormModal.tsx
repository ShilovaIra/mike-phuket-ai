import { useEffect, useRef, useState, type FormEvent } from 'react'
import { advertisersApi, type AdvertiserInput } from './advertisersApi'

const emptyForm: AdvertiserInput = {
  name: '',
  blurb: '',
  whatsapp: '',
  telegram: '',
  site: '',
  phone: '',
  is_active: true,
  sort_order: 0,
}

type Props = {
  mode: 'create' | 'edit'
  advertiserId?: string
  onClose: () => void
  onSaved: () => void
  onChanged?: () => void
}

type LogoState = {
  previewUrl: string
  uploadToken: string | null
  uploading: boolean
  error: string | null
}

const emptyLogo: LogoState = { previewUrl: '', uploadToken: null, uploading: false, error: null }
const MAX_LOGO_BYTES = 5 * 1024 * 1024
const LOGO_TYPES = ['image/png', 'image/jpeg']

function logoFileProblem(file: File): string | null {
  if (!LOGO_TYPES.includes(file.type)) return 'Только JPEG или PNG'
  if (file.size > MAX_LOGO_BYTES) return 'Файл больше 5 МБ'
  return null
}

export function AdvertiserFormModal({
  mode,
  advertiserId,
  onClose,
  onSaved,
  onChanged = () => {},
}: Props) {
  const [form, setForm] = useState<AdvertiserInput>(emptyForm)
  const [logo, setLogo] = useState<LogoState>(emptyLogo)
  const [savedLogoUrl, setSavedLogoUrl] = useState('')
  const [createdId, setCreatedId] = useState<string | undefined>(undefined)
  const [fileInputKey, setFileInputKey] = useState(0)
  const [fileName, setFileName] = useState('')
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [error, setError] = useState<string | null>(null)
  const [ready, setReady] = useState(mode === 'create')

  useEffect(() => {
    if (mode !== 'edit' || !advertiserId) return
    let cancelled = false
    advertisersApi
      .get(advertiserId)
      .then((existing) => {
        if (cancelled) return
        if (!existing) {
          setError('Рекламодатель не найден')
          setReady(true)
          return
        }
        setForm({
          name: existing.name,
          blurb: existing.blurb,
          whatsapp: existing.whatsapp,
          telegram: existing.telegram,
          site: existing.site,
          phone: existing.phone,
          is_active: existing.is_active,
          sort_order: existing.sort_order,
        })
        setLogo({ ...emptyLogo, previewUrl: existing.logo_url })
        setSavedLogoUrl(existing.logo_url)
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
  }, [mode, advertiserId])

  function setField<K extends keyof AdvertiserInput>(key: K, value: AdvertiserInput[K]) {
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  async function onLogoPicked(file: File | undefined) {
    if (!file) return
    const invalid = logoFileProblem(file)
    if (invalid) {
      setLogo((prev) => ({ ...prev, uploadToken: null, error: invalid }))
      return
    }
    setLogo((prev) => ({ ...prev, uploading: true, error: null }))
    try {
      const staged = await advertisersApi.uploadLogo(file)
      setLogo({
        previewUrl: staged.preview_url,
        uploadToken: staged.upload_token,
        uploading: false,
        error: null,
      })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Не удалось загрузить логотип'
      setLogo((prev) => ({ ...prev, uploading: false, error: message }))
    }
  }

  async function removeSavedLogo() {
    const id = advertiserId ?? createdId
    if (!id) return
    try {
      await advertisersApi.removeLogo(id)
      setSavedLogoUrl('')
      setLogo(emptyLogo)
      setFileName('')
      onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось удалить логотип')
    }
  }

  function dropPickedLogo() {
    setLogo({ ...emptyLogo, previewUrl: savedLogoUrl })
    setFileName('')
    setFileInputKey((key) => key + 1)
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      let savedId = advertiserId ?? createdId
      if (!savedId) {
        savedId = (await advertisersApi.create(form)).id
        setCreatedId(savedId)
        onChanged()
      } else {
        await advertisersApi.update(savedId, form)
      }
      if (logo.uploadToken) {
        try {
          await advertisersApi.linkLogo(savedId, logo.uploadToken)
        } catch (err) {
          const reason = err instanceof Error ? err.message : 'Не удалось привязать логотип'
          setError(
            mode === 'create'
              ? `Рекламодатель создан, но логотип не загрузился: ${reason}`
              : `Логотип не загрузился: ${reason}`,
          )
          return
        }
      }
      onSaved()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Не удалось сохранить')
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={mode === 'create' ? 'Новый рекламодатель' : 'Изменить рекламодателя'}
        className="mt-8 w-full max-w-2xl rounded-lg bg-white p-6 shadow-lg"
        onClick={(event) => event.stopPropagation()}
      >
        <h2 className="mb-6 text-xl font-semibold tracking-tight">
          {mode === 'create' ? 'Новый рекламодатель' : 'Изменить рекламодателя'}
        </h2>
        {!ready ? (
          <p>Загрузка…</p>
        ) : error === 'Рекламодатель не найден' ? (
          <p role="alert">{error}</p>
        ) : (
          <form onSubmit={onSubmit} className="flex flex-col gap-4">
            <label className="flex flex-col gap-1 text-sm">
              Имя
              <input
                value={form.name}
                onChange={(event) => setField('name', event.target.value)}
                className="rounded border border-slate-300 bg-white px-3 py-2"
                required
              />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              Описание
              <textarea
                value={form.blurb}
                onChange={(event) => setField('blurb', event.target.value)}
                className="rounded border border-slate-300 bg-white px-3 py-2"
                rows={3}
              />
            </label>
            {(
              [
                ['whatsapp', 'WhatsApp'],
                ['telegram', 'Telegram'],
                ['site', 'Сайт'],
                ['phone', 'Телефон'],
              ] as const
            ).map(([key, label]) => (
              <label key={key} className="flex flex-col gap-1 text-sm">
                {label}
                <input
                  value={form[key]}
                  onChange={(event) => setField(key, event.target.value)}
                  className="rounded border border-slate-300 bg-white px-3 py-2"
                />
              </label>
            ))}
            <label className="flex flex-col gap-1 text-sm">
              Порядок
              <input
                type="number"
                value={form.sort_order}
                onChange={(event) => setField('sort_order', Number(event.target.value))}
                className="rounded border border-slate-300 bg-white px-3 py-2"
                required
              />
            </label>
            <div className="flex flex-col gap-2 text-sm">
              <label htmlFor="advertiser-logo">Логотип</label>
              <div className="flex items-center gap-4">
                {logo.previewUrl ? (
                  <img
                    src={logo.previewUrl}
                    alt="Предпросмотр логотипа"
                    className="h-16 w-16 rounded border border-slate-200 object-contain"
                  />
                ) : (
                  <div className="flex h-16 w-16 items-center justify-center rounded border border-dashed border-slate-300 text-center text-xs text-slate-400">
                    Нет логотипа
                  </div>
                )}
                <input
                  key={fileInputKey}
                  ref={fileInputRef}
                  id="advertiser-logo"
                  type="file"
                  accept="image/png,image/jpeg"
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    setFileName(file?.name ?? '')
                    void onLogoPicked(file)
                  }}
                  disabled={logo.uploading}
                  className="sr-only"
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={logo.uploading}
                  className="self-start rounded border border-slate-300 bg-white px-4 py-2 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {logo.uploading ? 'Загружаем…' : logo.previewUrl ? 'Заменить файл' : 'Выбрать файл'}
                </button>
                {logo.uploadToken || logo.error ? (
                  <button type="button" onClick={dropPickedLogo} className="text-slate-700 underline">
                    Убрать файл
                  </button>
                ) : savedLogoUrl ? (
                  <button type="button" onClick={() => void removeSavedLogo()} className="text-red-700 underline">
                    Удалить логотип
                  </button>
                ) : null}
              </div>
              {fileName ? <span className="truncate text-slate-500">{fileName}</span> : null}
              <p className="text-slate-500">JPEG или PNG, до 5 МБ</p>
              {logo.error ? <p role="alert">{logo.error}</p> : null}
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={form.is_active}
                onChange={(event) => setField('is_active', event.target.checked)}
              />
              Показывать в приложении
            </label>
            {error && error !== 'Рекламодатель не найден' ? <p role="alert">{error}</p> : null}
            <div className="flex gap-3">
              <button
                type="submit"
                disabled={logo.uploading || logo.error !== null}
                className="rounded bg-slate-900 px-4 py-2 text-white hover:bg-slate-800 disabled:opacity-50"
              >
                Сохранить
              </button>
              <button
                type="button"
                onClick={onClose}
                className="rounded border border-slate-300 px-4 py-2 hover:bg-slate-50"
              >
                Отмена
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
