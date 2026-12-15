import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from '../shell/icons'
import { AdvertiserFormModal } from './AdvertiserFormModal'
import { advertisersApi, type Advertiser } from './advertisersApi'

const PAGE_SIZE = 8

function countLabel(count: number): string {
  const n = Math.abs(count) % 100
  const n1 = n % 10
  const word =
    n > 10 && n < 20
      ? 'рекламодателей'
      : n1 === 1
        ? 'рекламодатель'
        : n1 > 1 && n1 < 5
          ? 'рекламодателя'
          : 'рекламодателей'
  return `${count} ${word}`
}

function RowMenu({
  label,
  onEdit,
  onDelete,
}: {
  label: string
  onEdit: () => void
  onDelete: () => void
}) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const popRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const [pos, setPos] = useState({ top: 0, left: 0 })

  useEffect(() => {
    if (!open) return
    function place() {
      const rect = buttonRef.current?.getBoundingClientRect()
      if (!rect) return
      setPos({ top: rect.bottom + 6, left: rect.right })
    }
    place()
    function onPointer(event: MouseEvent) {
      const target = event.target as Node
      if (rootRef.current?.contains(target) || popRef.current?.contains(target)) return
      setOpen(false)
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    document.addEventListener('mousedown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
      document.removeEventListener('mousedown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <div className="row-menu" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="icon-button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Действия: ${label}`}
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name="dots" />
      </button>
      {open
        ? createPortal(
            <div ref={popRef} role="menu" className="row-menu-pop" style={{ top: pos.top, left: pos.left }}>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false)
                  onEdit()
                }}
              >
                Изменить
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false)
                  onDelete()
                }}
              >
                Удалить
              </button>
            </div>,
            document.body,
          )
        : null}
    </div>
  )
}

export function AdvertisersPage() {
  const [advertisers, setAdvertisers] = useState<Advertiser[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [pageIndex, setPageIndex] = useState(0)
  const [modal, setModal] = useState<{ mode: 'create' | 'edit'; advertiserId?: string } | null>(null)
  const [pendingDelete, setPendingDelete] = useState<Advertiser | null>(null)

  async function reload() {
    setAdvertisers(await advertisersApi.list())
  }

  useEffect(() => {
    let cancelled = false
    reload().catch((err: Error) => {
      if (!cancelled) setError(err.message)
    })
    return () => {
      cancelled = true
    }
  }, [])

  const list = advertisers ?? []
  const pageCount = Math.max(1, Math.ceil(list.length / PAGE_SIZE))
  const page = Math.min(pageIndex, pageCount - 1)
  const pageRows = list.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE)

  return (
    <main className="roster">
      <div className="roster-head">
        <div>
          <h1>Рекламодатели</h1>
          <p>Карточки в разделе «Полезно в поездке»</p>
        </div>
        <button type="button" className="ice-button roster-add" onClick={() => setModal({ mode: 'create' })}>
          <Icon name="plus" size={16} />
          Добавить рекламодателя
        </button>
      </div>

      <section className="glass-pane roster-card" aria-label="Список рекламодателей">
        {error ? <p role="alert">{error}</p> : null}
        {advertisers === null ? (
          error ? null : (
            <p className="roster-status">Загрузка…</p>
          )
        ) : (
          <>
            <div className="roster-scroll">
              <table className="roster-table">
                <thead>
                  <tr>
                    <th>Лого</th>
                    <th>Имя</th>
                    <th>Порядок</th>
                    <th>В приложении</th>
                    <th>Действия</th>
                  </tr>
                </thead>
                <tbody>
                  {pageRows.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="roster-empty">
                        Рекламодателей пока нет. Добавьте первого кнопкой выше.
                      </td>
                    </tr>
                  ) : (
                    pageRows.map((advertiser) => (
                      <tr key={advertiser.id}>
                        <td>
                          {advertiser.logo_url ? (
                            <img
                              src={advertiser.logo_url}
                              alt={`Логотип ${advertiser.name}`}
                              className="roster-logo"
                            />
                          ) : (
                            <span className="roster-logo-fallback" aria-hidden="true">
                              {Array.from(advertiser.name)[0] ?? ''}
                            </span>
                          )}
                        </td>
                        <td className="roster-name">{advertiser.name}</td>
                        <td className="roster-num">{advertiser.sort_order}</td>
                        <td>
                          <span className={advertiser.is_active ? 'status-pill is-on' : 'status-pill is-off'}>
                            {advertiser.is_active ? 'Да' : 'Нет'}
                          </span>
                        </td>
                        <td className="roster-actions">
                          <RowMenu
                            label={advertiser.name}
                            onEdit={() => setModal({ mode: 'edit', advertiserId: advertiser.id })}
                            onDelete={() => setPendingDelete(advertiser)}
                          />
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            <div className="roster-foot">
              <p>{countLabel(list.length)}</p>
              <div className="roster-pager">
                <button
                  type="button"
                  className="icon-button"
                  aria-label="Предыдущая страница"
                  disabled={page === 0}
                  onClick={() => setPageIndex(page - 1)}
                >
                  <Icon name="chevronLeft" />
                </button>
                <button
                  type="button"
                  className="icon-button"
                  aria-label="Следующая страница"
                  disabled={page >= pageCount - 1}
                  onClick={() => setPageIndex(page + 1)}
                >
                  <Icon name="chevronRight" />
                </button>
              </div>
            </div>
          </>
        )}
      </section>

      {modal ? (
        <AdvertiserFormModal
          mode={modal.mode}
          advertiserId={modal.advertiserId}
          onClose={() => setModal(null)}
          onChanged={() => {
            void reload()
          }}
          onSaved={() => {
            setModal(null)
            void reload()
          }}
        />
      ) : null}

      {pendingDelete ? (
        <div className="roster-modal" onClick={() => setPendingDelete(null)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="advertiser-delete-title"
            className="glass-pane roster-dialog"
            onClick={(event) => event.stopPropagation()}
          >
            <h2 id="advertiser-delete-title">Удалить {pendingDelete.name}?</h2>
            <p>Офисы останутся в каталоге без владельца. Сохранённые сердечки исчезнут.</p>
            <div className="roster-form-actions">
              <button
                type="button"
                className="ice-button"
                onClick={() => {
                  const target = pendingDelete
                  setPendingDelete(null)
                  void advertisersApi
                    .remove(target.id)
                    .then(() => reload())
                    .catch((err: Error) => setError(err.message))
                }}
              >
                Удалить
              </button>
              <button type="button" className="ghost-button" onClick={() => setPendingDelete(null)}>
                Отмена
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </main>
  )
}
