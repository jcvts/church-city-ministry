import { useEffect, useState, type FormEvent } from 'react'
import {
  buildHistoryUrl,
  EMPTY_HISTORY_FILTERS,
  historyDate,
  historyError,
  historyEventTime,
  historyGet,
  historyServiceTime,
  HISTORY_STATUS_LABELS,
  type AttendanceHistoryItem,
  type AttendanceHistoryPage,
  type HistoryChild,
  type HistoryFilters,
  type HistoryOptions,
} from './historyApi'
import AttendanceReport from './AttendanceReport'
import ChildAvatar from './ChildAvatar'
import './AttendanceHistory.css'

type Props = {
  accessToken: string
  onBack: () => void
} & ({ mode: 'individual'; child: HistoryChild } | { mode: 'consolidated' })

function ChildFilter({
  accessToken,
  selected,
  onSelect,
}: {
  accessToken: string
  selected: HistoryChild | null
  onSelect: (child: HistoryChild | null) => void
}) {
  const [name, setName] = useState('')
  const [request, setRequest] = useState<{ name: string } | null>(null)
  const [results, setResults] = useState<HistoryChild[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!request) return
    const controller = new AbortController()
    const params = new URLSearchParams({ name: request.name })

    async function search() {
      try {
        const data = await historyGet<HistoryChild[]>(
          accessToken,
          `/api/attendance-history/children?${params}`,
          controller.signal,
        )
        if (!controller.signal.aborted) setResults(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(historyError(err, 'Não foi possível buscar as crianças.'))
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void search()
    return () => controller.abort()
  }, [accessToken, request])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = name.trim()
    if (value.length < 2 || loading) return
    setResults(null)
    setError(null)
    setLoading(true)
    setRequest({ name: value })
  }

  function choose(child: HistoryChild | null) {
    onSelect(child)
    setName(child?.full_name ?? '')
    setRequest(null)
    setLoading(false)
    setResults(null)
    setError(null)
  }

  return (
    <div className="history-child-filter">
      <form className="history-child-search" onSubmit={submit}>
        <label className="form-field">
          <span>Buscar criança pelo nome</span>
          <input
            type="search"
            value={name}
            maxLength={200}
            placeholder="Digite pelo menos 2 caracteres"
            onChange={(event) => {
              setName(event.target.value)
              setRequest(null)
              setResults(null)
              setError(null)
              setLoading(false)
            }}
          />
        </label>
        <button
          type="submit"
          className="secondary-button"
          disabled={name.trim().length < 2 || loading}
        >
          {loading ? 'Buscando...' : 'Buscar criança'}
        </button>
      </form>
      {selected && (
        <div className="history-selected-child">
          <div>
            <strong>{selected.full_name}</strong>
            <span className="history-muted">
              Nascimento: {historyDate(selected.birth_date)}
              {!selected.is_active && ' · Inativa'}
            </span>
          </div>
          <button
            className="secondary-button"
            type="button"
            onClick={() => choose(null)}
          >
            Remover criança do filtro
          </button>
        </div>
      )}
      {error && (
        <p className="history-error" role="alert">
          {error}
        </p>
      )}
      {loading && <p role="status">Buscando crianças...</p>}
      {results !== null && (
        <div
          className="history-child-results"
          aria-label="Crianças encontradas"
        >
          {results.length === 0 ? (
            <p role="status">Nenhuma criança encontrada.</p>
          ) : (
            <>
              {results.length >= 50 && (
                <p className="history-muted">
                  Até 50 resultados. Refine a busca se necessário.
                </p>
              )}
              {results.map((child) => (
                <button
                  className="history-child-option"
                  key={child.id}
                  type="button"
                  onClick={() => choose(child)}
                >
                  <strong>{child.full_name}</strong>
                  <span>
                    Nascimento: {historyDate(child.birth_date)}
                    {!child.is_active && ' · Inativa'}
                  </span>
                </button>
              ))}
            </>
          )}
        </div>
      )}
    </div>
  )
}

function ExitDetails({ item }: { item: AttendanceHistoryItem }) {
  if (item.status === 'regularized') {
    return (
      <>
        <span>Sem saída registrada</span>
        <span className="history-muted">
          Regularizada em {historyEventTime(item.regularized_at)}
        </span>
        <span className="history-muted">
          Por: {item.regularized_by_username ?? 'Usuário não identificado'}
        </span>
      </>
    )
  }
  if (item.status === 'checked_out') {
    return (
      <>
        <span>{historyEventTime(item.checked_out_at)}</span>
        <span className="history-muted">
          Responsável: {item.checked_out_by_guardian_name ?? 'Não registrado'}
        </span>
      </>
    )
  }
  return <span className="history-muted">Sem saída registrada</span>
}

function HistoryTable({
  items,
  consolidated,
}: {
  items: AttendanceHistoryItem[]
  consolidated: boolean
}) {
  return (
    <div
      className="history-table-wrap"
      role="region"
      aria-label="Registros de presença"
      tabIndex={0}
    >
      <table className="history-table">
        <thead>
          <tr>
            {consolidated && <th scope="col">Criança</th>}
            <th scope="col">Culto / sala</th>
            <th scope="col">Entrada</th>
            <th scope="col">Situação</th>
            <th scope="col">Saída / regularização</th>
            <th scope="col">Pager</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.attendance_id}>
              {consolidated && (
                <td>
                  <strong>{item.child_name}</strong>
                  <span className="history-muted">
                    Nasc.: {historyDate(item.child_birth_date)}
                    {!item.child_is_active && ' · Inativa'}
                  </span>
                </td>
              )}
              <td>
                <strong>{item.service_name}</strong>
                <span>{historyServiceTime(item.service_starts_at)}</span>
                {item.service_is_cancelled && (
                  <span className="history-cancelled">Culto cancelado</span>
                )}
                <span className="history-muted">
                  {item.room_name}
                  {!item.room_is_active && ' · Sala inativa'}
                </span>
              </td>
              <td>{historyEventTime(item.checked_in_at)}</td>
              <td>
                <span className={`history-badge history-${item.status}`}>
                  {HISTORY_STATUS_LABELS[item.status]}
                </span>
              </td>
              <td>
                <ExitDetails item={item} />
              </td>
              <td>
                {item.pager_codes.length ? item.pager_codes.join(', ') : '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function AttendanceHistory(props: Props) {
  const { accessToken, onBack } = props
  const child = props.mode === 'individual' ? props.child : null
  const childId = child?.id ?? null
  const consolidated = props.mode === 'consolidated'
  const [draft, setDraft] = useState<HistoryFilters>(EMPTY_HISTORY_FILTERS)
  const [selectedChild, setSelectedChild] = useState<HistoryChild | null>(null)
  const [childFilterKey, setChildFilterKey] = useState(0)
  const [request, setRequest] = useState({
    filters: EMPTY_HISTORY_FILTERS,
    offset: 0,
  })
  const [page, setPage] = useState<AttendanceHistoryPage | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filterError, setFilterError] = useState<string | null>(null)
  const [options, setOptions] = useState<HistoryOptions | null>(null)
  const [optionsError, setOptionsError] = useState<string | null>(null)
  const [optionsReload, setOptionsReload] = useState(0)

  useEffect(() => {
    if (!consolidated) return
    const controller = new AbortController()

    async function loadOptions() {
      try {
        const data = await historyGet<HistoryOptions>(
          accessToken,
          '/api/admin/attendance-history/options',
          controller.signal,
        )
        if (!controller.signal.aborted) setOptions(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setOptionsError(
            historyError(err, 'Não foi possível carregar cultos e salas.'),
          )
        }
      }
    }
    void loadOptions()
    return () => controller.abort()
  }, [accessToken, consolidated, optionsReload])

  useEffect(() => {
    const controller = new AbortController()

    async function loadHistory() {
      try {
        const data = await historyGet<AttendanceHistoryPage>(
          accessToken,
          buildHistoryUrl(childId, request.filters, request.offset),
          controller.signal,
        )
        if (!controller.signal.aborted) setPage(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(historyError(err, 'Não foi possível consultar o histórico.'))
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void loadHistory()
    return () => controller.abort()
  }, [accessToken, childId, request])

  function consult(filters: HistoryFilters, offset = 0) {
    setPage(null)
    setError(null)
    setLoading(true)
    setRequest({ filters, offset })
  }

  function updateFilter(field: keyof HistoryFilters, value: string) {
    setDraft((previous) => ({ ...previous, [field]: value }))
    setFilterError(null)
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (draft.startDate && draft.endDate && draft.startDate > draft.endDate) {
      setFilterError('A data inicial deve ser anterior ou igual à data final.')
      return
    }
    setFilterError(null)
    consult({ ...draft, childId: selectedChild?.id ?? '' })
  }

  function clearFilters() {
    setDraft(EMPTY_HISTORY_FILTERS)
    setSelectedChild(null)
    setChildFilterKey((previous) => previous + 1)
    setFilterError(null)
    consult(EMPTY_HISTORY_FILTERS)
  }

  const filtersChanged =
    draft.startDate !== request.filters.startDate ||
    draft.endDate !== request.filters.endDate ||
    draft.serviceId !== request.filters.serviceId ||
    draft.roomId !== request.filters.roomId ||
    (selectedChild?.id ?? '') !== request.filters.childId

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <button type="button" onClick={onBack}>
          {consolidated ? 'Voltar à administração' : 'Voltar à família'}
        </button>
      </header>

      <section className="services-content history-content">
        <div className="history-heading">
          <h1>Histórico de presenças</h1>
          {child && (
            <div className="child-photo-identity">
              <ChildAvatar
                childId={child.id}
                name={child.full_name}
                accessToken={accessToken}
                large
              />
              <p>
                <strong>{child.full_name}</strong>
                <span className="history-muted">
                  {' · '}Nascimento: {historyDate(child.birth_date)}
                  {!child.is_active && ' · Inativa'}
                </span>
              </p>
            </div>
          )}
        </div>

        <section className="history-panel" aria-label="Filtros de consulta">
          <h2>Filtros</h2>
          {consolidated && (
            <ChildFilter
              key={childFilterKey}
              accessToken={accessToken}
              selected={selectedChild}
              onSelect={setSelectedChild}
            />
          )}
          <form onSubmit={submit} className="history-filter-form">
            <div className="history-filter-grid">
              <label className="form-field">
                <span>Data inicial do culto</span>
                <input
                  type="date"
                  value={draft.startDate}
                  onChange={(event) =>
                    updateFilter('startDate', event.target.value)
                  }
                />
              </label>
              <label className="form-field">
                <span>Data final do culto</span>
                <input
                  type="date"
                  value={draft.endDate}
                  onChange={(event) =>
                    updateFilter('endDate', event.target.value)
                  }
                />
              </label>
              {consolidated && (
                <>
                  <label className="form-field">
                    <span>Culto</span>
                    <select
                      value={draft.serviceId}
                      disabled={options === null}
                      onChange={(event) =>
                        updateFilter('serviceId', event.target.value)
                      }
                    >
                      <option value="">Todos os cultos</option>
                      {options?.services.map((service) => (
                        <option key={service.id} value={service.id}>
                          {service.name} ·{' '}
                          {historyServiceTime(service.starts_at)}
                          {service.is_cancelled ? ' · Cancelado' : ''}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="form-field">
                    <span>Sala</span>
                    <select
                      value={draft.roomId}
                      disabled={options === null}
                      onChange={(event) =>
                        updateFilter('roomId', event.target.value)
                      }
                    >
                      <option value="">Todas as salas</option>
                      {options?.rooms.map((room) => (
                        <option key={room.id} value={room.id}>
                          {room.name}
                          {!room.is_active ? ' · Inativa' : ''}
                        </option>
                      ))}
                    </select>
                  </label>
                </>
              )}
            </div>
            {consolidated && options === null && !optionsError && (
              <p role="status" className="history-muted">
                Carregando cultos e salas...
              </p>
            )}
            {optionsError && (
              <div className="history-options-error">
                <p role="alert" className="history-error">
                  {optionsError}
                </p>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => {
                    setOptionsError(null)
                    setOptionsReload((previous) => previous + 1)
                  }}
                >
                  Recarregar cultos e salas
                </button>
              </div>
            )}
            {filterError && (
              <p className="history-error" role="alert">
                {filterError}
              </p>
            )}
            <div className="history-filter-actions">
              {filtersChanged && (
                <span className="history-muted">
                  Clique em Consultar para aplicar as alterações.
                </span>
              )}
              <button
                type="button"
                className="secondary-button"
                onClick={clearFilters}
              >
                Limpar filtros
              </button>
              <button type="submit" className="login-button">
                Consultar
              </button>
            </div>
          </form>
        </section>

        {consolidated && (
          <AttendanceReport
            key={JSON.stringify(request.filters)}
            accessToken={accessToken}
            filters={request.filters}
          />
        )}

        <section
          className="history-panel"
          aria-labelledby="history-results-title"
          aria-busy={loading}
        >
          <div className="history-results-heading">
            <div>
              <h2 id="history-results-title">Presenças registradas</h2>
              <p className="history-muted">Horários de Arapiraca (AL).</p>
            </div>
            <button
              type="button"
              className="secondary-button"
              disabled={loading}
              onClick={() => consult(request.filters, request.offset)}
            >
              Atualizar
            </button>
          </div>
          {loading ? (
            <p role="status">Carregando histórico...</p>
          ) : error ? (
            <p role="alert" className="history-error">
              {error} Clique em Atualizar para tentar novamente.
            </p>
          ) : (
            page && (
              <>
                {page.items.length > 0 ? (
                  <HistoryTable
                    items={page.items}
                    consolidated={consolidated}
                  />
                ) : (
                  <p role="status">
                    {page.total === 0
                      ? 'Nenhum registro encontrado para esta consulta.'
                      : 'Não há registros nesta página. Volte à página anterior.'}
                  </p>
                )}
                <div className="history-pagination">
                  <span role="status" className="history-muted">
                    {page.items.length
                      ? `${page.offset + 1}–${page.offset + page.items.length} de ${page.total} registro(s)`
                      : `${page.total} registro(s)`}
                  </span>
                  <div>
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={page.offset === 0}
                      onClick={() =>
                        consult(
                          request.filters,
                          Math.max(0, page.offset - page.limit),
                        )
                      }
                    >
                      Anterior
                    </button>
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={page.offset + page.limit >= page.total}
                      onClick={() =>
                        consult(request.filters, page.offset + page.limit)
                      }
                    >
                      Próxima
                    </button>
                  </div>
                </div>
              </>
            )
          )}
        </section>
      </section>
    </main>
  )
}
