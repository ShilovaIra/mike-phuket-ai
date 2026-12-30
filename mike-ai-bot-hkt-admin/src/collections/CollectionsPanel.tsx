import { Icon } from '../shell/icons'
import placeholder from '../assets/placeholders/empty_picture_placeholder.jpg'
import {
  COLLECTION_STATUS_LABEL,
  type Collection,
  type CollectionStatus,
} from './collectionsApi'

const PAGE_SIZE = 8

function collectionMatches(collection: Collection, query: string): boolean {
  const needle = query.trim().toLowerCase()
  if (!needle) return true
  return [collection.title, collection.description].some((value) =>
    value.toLowerCase().includes(needle),
  )
}

function formatUpdated(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('ru-RU')
}

function Pager({
  page,
  pageCount,
  onPage,
}: {
  page: number
  pageCount: number
  onPage: (page: number) => void
}) {
  return (
    <div className="roster-pager">
      <button
        type="button"
        className="icon-button"
        aria-label="Предыдущая страница"
        disabled={page === 0}
        onClick={() => onPage(page - 1)}
      >
        <Icon name="chevronLeft" />
      </button>
      <span className="roster-page" aria-current="page">
        {page + 1}
      </span>
      <button
        type="button"
        className="icon-button"
        aria-label="Следующая страница"
        disabled={page >= pageCount - 1}
        onClick={() => onPage(page + 1)}
      >
        <Icon name="chevronRight" />
      </button>
    </div>
  )
}

type Props = {
  collections: Collection[]
  query: string
  statusFilter: string
  featuredFilter: string
  page: number
  onQuery: (value: string) => void
  onStatusFilter: (value: string) => void
  onFeaturedFilter: (value: string) => void
  onPage: (page: number) => void
  onEdit: (collection: Collection) => void
  onPreview: (collection: Collection) => void
  onStatus: (collection: Collection, status: CollectionStatus) => void
  onDelete: (collection: Collection) => void
}

export function CollectionsPanel({
  collections,
  query,
  statusFilter,
  featuredFilter,
  page,
  onQuery,
  onStatusFilter,
  onFeaturedFilter,
  onPage,
  onEdit,
  onPreview,
  onStatus,
  onDelete,
}: Props) {
  const filtered = collections
    .filter((collection) => (statusFilter ? collection.status === statusFilter : true))
    .filter((collection) => {
      if (featuredFilter === 'featured') return collection.is_featured
      if (featuredFilter === 'plain') return !collection.is_featured
      return true
    })
    .filter((collection) => collectionMatches(collection, query))

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, pageCount - 1)
  const rows = filtered.slice(safePage * PAGE_SIZE, safePage * PAGE_SIZE + PAGE_SIZE)

  return (
    <>
      <div className="roster-tools">
        <label className="roster-search">
          <Icon name="search" size={16} />
          <input
            className="glass-field"
            type="search"
            value={query}
            placeholder="Поиск по названию или описанию…"
            aria-label="Поиск по названию или описанию"
            onChange={(event) => onQuery(event.target.value)}
          />
        </label>
        <label className="roster-filter">
          <select
            className="glass-field"
            aria-label="Статус подборки"
            value={statusFilter}
            onChange={(event) => onStatusFilter(event.target.value)}
          >
            <option value="">Все статусы</option>
            <option value="draft">Черновик</option>
            <option value="published">Опубликована</option>
            <option value="archived">В архиве</option>
          </select>
          <Icon name="chevronDown" size={16} />
        </label>
        <label className="roster-filter">
          <select
            className="glass-field"
            aria-label="Избранные"
            value={featuredFilter}
            onChange={(event) => onFeaturedFilter(event.target.value)}
          >
            <option value="">Все подборки</option>
            <option value="featured">Избранные</option>
            <option value="plain">Обычные</option>
          </select>
          <Icon name="chevronDown" size={16} />
        </label>
      </div>
      <div className="roster-scroll">
        <table className="roster-table">
          <thead>
            <tr>
              <th scope="col">Обложка</th>
              <th scope="col">Название</th>
              <th scope="col">Места</th>
              <th scope="col">Статус</th>
              <th scope="col">Избранная</th>
              <th scope="col">Приоритет</th>
              <th scope="col">Изменена</th>
              <th scope="col">Действия</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={8} className="roster-empty">
                  {collections.length === 0
                    ? 'Подборок пока нет. Создайте первую кнопкой выше.'
                    : 'Ничего не найдено. Измените поиск или фильтр.'}
                </td>
              </tr>
            ) : (
              rows.map((collection) => (
                <tr key={collection.id}>
                  <td>
                    <img
                      src={collection.cover_url || placeholder}
                      alt={`Обложка ${collection.title || 'без названия'}`}
                      className="place-thumb"
                    />
                  </td>
                  <td className="roster-name">{collection.title || 'Без названия'}</td>
                  <td className="roster-num">{collection.place_ids.length}</td>
                  <td>{COLLECTION_STATUS_LABEL[collection.status]}</td>
                  <td>{collection.is_featured ? 'Да' : 'Нет'}</td>
                  <td className="roster-num">{collection.sort_order}</td>
                  <td>{formatUpdated(collection.updated_at)}</td>
                  <td className="roster-actions is-pair">
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`Изменить: ${collection.title || 'подборка'}`}
                      onClick={() => onEdit(collection)}
                    >
                      <Icon name="pencil" size={16} />
                    </button>
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`Предпросмотр: ${collection.title || 'подборка'}`}
                      onClick={() => onPreview(collection)}
                    >
                      <Icon name="book" size={16} />
                    </button>
                    {collection.status === 'draft' ? (
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`Опубликовать: ${collection.title || 'подборка'}`}
                        onClick={() => onStatus(collection, 'published')}
                      >
                        <Icon name="check" size={16} />
                      </button>
                    ) : null}
                    {collection.status === 'published' ? (
                      <>
                        <button
                          type="button"
                          className="icon-button"
                          aria-label={`Снять с публикации: ${collection.title || 'подборка'}`}
                          onClick={() => onStatus(collection, 'draft')}
                        >
                          <Icon name="layers" size={16} />
                        </button>
                        <button
                          type="button"
                          className="icon-button"
                          aria-label={`В архив: ${collection.title || 'подборка'}`}
                          onClick={() => onStatus(collection, 'archived')}
                        >
                          <Icon name="clock" size={16} />
                        </button>
                      </>
                    ) : null}
                    {collection.status === 'archived' ? (
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`Восстановить: ${collection.title || 'подборка'}`}
                        onClick={() => onStatus(collection, 'draft')}
                      >
                        <Icon name="play" size={16} />
                      </button>
                    ) : null}
                    {collection.status === 'draft' ? (
                      <button
                        type="button"
                        className="icon-button is-danger"
                        aria-label={`Удалить: ${collection.title || 'подборка'}`}
                        onClick={() => onDelete(collection)}
                      >
                        <Icon name="trash" size={16} />
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      <div className="roster-foot">
        <p>
          Показано {rows.length} из {filtered.length}
        </p>
        <Pager page={safePage} pageCount={pageCount} onPage={onPage} />
      </div>
    </>
  )
}
