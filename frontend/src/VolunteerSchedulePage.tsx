import { useEffect, useState, type CSSProperties, type FormEvent } from 'react'
import './VolunteerSchedule.css'

type Kind = 'planned' | 'actual'
type Role = 'monitor' | 'reception'
type Service = {
  service_id: string
  name: string
  starts_at: string
  ends_at: string | null
  is_recurring: boolean
}
type Room = { session_id: string; room_name: string; status: string }
type Volunteer = { id: string; full_name: string; is_active: boolean }
type Assignment = {
  volunteer_id: string
  volunteer_name: string
  is_active: boolean
  role: Role
  session_id: string | null
  confirmed_at: string | null
}
type Schedule = {
  service: Service
  rooms: Room[]
  planned: Assignment[]
  actual: Assignment[]
  can_edit_plan: boolean
  can_edit_actual: boolean
}

const RECEPTION = 'reception'

function localDate(offset = 0): string {
  const value = new Date()
  value.setDate(value.getDate() + offset)
  const year = value.getFullYear()
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function dateLabel(value: string): string {
  return value.slice(0, 10).split('-').reverse().join('/')
}

function timeLabel(value: string): string {
  return value.slice(11, 16)
}

function serviceLabel(service: Service): string {
  const end = service.ends_at ? ` – ${timeLabel(service.ends_at)}` : ''
  return `${dateLabel(service.starts_at)} · ${timeLabel(service.starts_at)}${end}`
}

function errorMessage(error: unknown): string {
  return error instanceof Error && !(error instanceof TypeError)
    ? error.message
    : 'Não foi possível conectar ao servidor.'
}

async function request<T>(
  token: string,
  url: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(url, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    },
  })
  if (!response.ok) {
    const result: unknown = await response.json().catch(() => null)
    const detail =
      result && typeof result === 'object' && 'detail' in result
        ? result.detail
        : null
    const errors: Record<string, string> = {
      'Select a period of 1 to 62 days': 'Selecione um período de até 62 dias.',
      'Service is cancelled': 'Este culto foi cancelado.',
      'Service not found': 'Culto não encontrado.',
      'Volunteer not found': 'Voluntário não encontrado.',
      'Volunteer is inactive': 'Este voluntário está inativo.',
      'Session not found in this service': 'A sala não pertence a este culto.',
      'Session is cancelled': 'Esta sessão foi cancelada.',
      'Past schedule is read-only':
        'A escala de um culto passado é somente para consulta.',
      'Future participation cannot be confirmed':
        'Não é possível confirmar atuação em um culto futuro.',
      'Admin access required': 'Esta operação exige um administrador.',
      'Volunteer assignment conflicts with existing data':
        'A atribuição entra em conflito com outro registro. Atualize a escala.',
    }
    const fallback =
      response.status === 401
        ? 'Sua sessão expirou. Entre novamente.'
        : response.status === 403
          ? 'Você não tem permissão para esta operação.'
          : response.status === 422
            ? 'Verifique os dados informados.'
            : 'Não foi possível concluir a operação.'
    throw new Error(
      typeof detail === 'string' ? (errors[detail] ?? fallback) : fallback,
    )
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

type SectionProps = {
  kind: Kind
  schedule: Schedule
  volunteers: Volunteer[]
  busy: boolean
  onSave: (
    kind: Kind,
    volunteerId: string,
    location: string,
  ) => Promise<boolean>
  onRemove: (kind: Kind, entry: Assignment) => Promise<void>
}

function RosterSection({
  kind,
  schedule,
  volunteers,
  busy,
  onSave,
  onRemove,
}: SectionProps) {
  const [volunteerId, setVolunteerId] = useState('')
  const [location, setLocation] = useState('')
  const planned = kind === 'planned'
  const entries = schedule[kind]
  const canEdit = planned ? schedule.can_edit_plan : schedule.can_edit_actual
  const activeVolunteers = volunteers.filter((volunteer) => volunteer.is_active)
  const existing = entries.find((entry) => entry.volunteer_id === volunteerId)
  const locations = [
    { id: RECEPTION, name: 'Recepção', cancelled: false },
    ...schedule.rooms.map((room) => ({
      id: room.session_id,
      name: room.room_name,
      cancelled: room.status === 'cancelled',
    })),
  ]
  const validLocation = locations.some(
    (item) => item.id === location && !item.cancelled,
  )

  function edit(entry: Assignment) {
    setVolunteerId(entry.volunteer_id)
    setLocation(entry.session_id ?? RECEPTION)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canEdit || busy || !volunteerId || !validLocation) return
    if (await onSave(kind, volunteerId, location)) {
      setVolunteerId('')
      setLocation('')
    }
  }

  return (
    <section className="schedule-panel">
      <div className="schedule-panel-heading">
        <h2>{planned ? 'Escala planejada' : 'Atuação efetiva'}</h2>
        <span className="schedule-count">{entries.length} voluntário(s)</span>
      </div>
      <p className="schedule-help">
        {planned
          ? 'Distribua os voluntários entre as salas e a recepção.'
          : 'Registre somente quem realmente atuou neste culto, inclusive substituições.'}
      </p>

      {canEdit ? (
        <form className="schedule-form" onSubmit={submit}>
          <label className="form-field">
            Voluntário
            <select
              required
              value={volunteerId}
              onChange={(event) => {
                const id = event.target.value
                setVolunteerId(id)
                const assignment = entries.find(
                  (item) => item.volunteer_id === id,
                )
                setLocation(
                  assignment ? (assignment.session_id ?? RECEPTION) : '',
                )
              }}
              disabled={busy}
            >
              <option value="">Selecione</option>
              {activeVolunteers.map((volunteer) => (
                <option value={volunteer.id} key={volunteer.id}>
                  {volunteer.full_name}
                </option>
              ))}
            </select>
          </label>
          <label className="form-field">
            Função / local
            <select
              required
              value={location}
              onChange={(event) => setLocation(event.target.value)}
              disabled={busy}
            >
              <option value="">Selecione</option>
              {locations.map((item) => (
                <option value={item.id} key={item.id} disabled={item.cancelled}>
                  {item.id === RECEPTION
                    ? 'Recepção'
                    : `Monitor — ${item.name}`}
                </option>
              ))}
            </select>
          </label>
          <button
            type="submit"
            className="login-button"
            disabled={busy || !volunteerId || !validLocation}
          >
            {existing
              ? 'Salvar alteração'
              : planned
                ? 'Adicionar à escala'
                : 'Registrar atuação'}
          </button>
        </form>
      ) : (
        <p className="schedule-readonly">
          {planned
            ? 'Escala disponível para consulta.'
            : 'O registro de atuação não está disponível para edição.'}
        </p>
      )}

      <div className="schedule-locations">
        {locations.map((item) => {
          const assigned = entries.filter(
            (entry) => (entry.session_id ?? RECEPTION) === item.id,
          )
          return (
            <article className="schedule-location" key={item.id}>
              <div className="schedule-location-heading">
                <h3>
                  {item.name}
                  {item.cancelled && ' (cancelada)'}
                </h3>
                <span>{assigned.length}</span>
              </div>
              {assigned.length === 0 ? (
                <p className="schedule-empty">
                  {planned
                    ? 'Ninguém escalado.'
                    : 'Nenhuma atuação confirmada.'}
                </p>
              ) : (
                <ul className="schedule-assigned-list">
                  {assigned.map((entry) => {
                    const confirmed = schedule.actual.some(
                      (actual) => actual.volunteer_id === entry.volunteer_id,
                    )
                    return (
                      <li key={entry.volunteer_id}>
                        <span>
                          <strong>{entry.volunteer_name}</strong>
                          {!entry.is_active && <small>Inativo</small>}
                          {planned && confirmed && (
                            <small>Atuação registrada</small>
                          )}
                        </span>
                        <div className="schedule-row-actions">
                          {planned &&
                            schedule.can_edit_actual &&
                            !confirmed &&
                            entry.is_active &&
                            !item.cancelled && (
                              <button
                                type="button"
                                className="secondary-button"
                                disabled={busy}
                                onClick={() => {
                                  void onSave(
                                    'actual',
                                    entry.volunteer_id,
                                    entry.session_id ?? RECEPTION,
                                  )
                                }}
                              >
                                Confirmar atuação
                              </button>
                            )}
                          {canEdit && (
                            <>
                              {entry.is_active && (
                                <button
                                  type="button"
                                  className="secondary-button"
                                  disabled={busy}
                                  onClick={() => edit(entry)}
                                >
                                  Editar
                                </button>
                              )}
                              <button
                                type="button"
                                className="secondary-button"
                                disabled={busy}
                                onClick={() => {
                                  if (
                                    !planned &&
                                    !window.confirm(
                                      `Remover a atuação confirmada de ${entry.volunteer_name}?`,
                                    )
                                  )
                                    return
                                  void onRemove(kind, entry)
                                }}
                              >
                                Remover
                              </button>
                            </>
                          )}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              )}
            </article>
          )
        })}
      </div>
    </section>
  )
}

function ScheduleDetail({
  accessToken,
  serviceId,
}: {
  accessToken: string
  serviceId: string
}) {
  const [schedule, setSchedule] = useState<Schedule | null>(null)
  const [volunteers, setVolunteers] = useState<Volunteer[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [reload, setReload] = useState(0)
  const endpoint = `/api/services/${encodeURIComponent(serviceId)}/volunteer-schedule`

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const [data, people] = await Promise.all([
          request<Schedule>(accessToken, endpoint, {
            signal: controller.signal,
          }),
          request<Volunteer[]>(accessToken, '/api/volunteers', {
            signal: controller.signal,
          }),
        ])
        if (controller.signal.aborted) return
        setSchedule(data)
        setVolunteers(people)
      } catch (err) {
        if (!controller.signal.aborted) setError(errorMessage(err))
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [accessToken, endpoint, reload])

  async function mutate(
    kind: Kind,
    id: string,
    location?: string,
  ): Promise<boolean> {
    if (busy) return false
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await request<void>(
        accessToken,
        `${endpoint}/${kind}/${encodeURIComponent(id)}`,
        location === undefined
          ? { method: 'DELETE' }
          : {
              method: 'PUT',
              body: JSON.stringify({
                role: location === RECEPTION ? 'reception' : 'monitor',
                session_id: location === RECEPTION ? null : location,
              }),
            },
      )
      try {
        setSchedule(await request<Schedule>(accessToken, endpoint))
      } catch (err) {
        setSchedule(null)
        setError(
          `Alteração salva, mas não foi possível atualizar a escala. ${errorMessage(err)}`,
        )
        return true
      }
      setNotice(
        location === undefined
          ? 'Registro removido.'
          : kind === 'planned'
            ? 'Escala atualizada.'
            : 'Atuação registrada.',
      )
      return true
    } catch (err) {
      setError(errorMessage(err))
      return false
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      {loading && <p role="status">Carregando escala...</p>}
      {error && (
        <p role="alert" className="login-error">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="schedule-success">
          {notice}
        </p>
      )}
      {!loading && !schedule && (
        <button
          type="button"
          className="secondary-button"
          onClick={() => {
            setError(null)
            setLoading(true)
            setReload((value) => value + 1)
          }}
        >
          Tentar novamente
        </button>
      )}
      {schedule && (
        <>
          <div className="schedule-service-heading">
            <h1>{schedule.service.name}</h1>
            <p>{serviceLabel(schedule.service)}</p>
          </div>
          <div
            className="schedule-panels schedule-panels-aligned"
            style={
              {
                '--schedule-row-count': schedule.rooms.length + 4,
              } as CSSProperties
            }
          >
            <RosterSection
              kind="planned"
              schedule={schedule}
              volunteers={volunteers}
              busy={busy}
              onSave={mutate}
              onRemove={async (kind, entry) => {
                await mutate(kind, entry.volunteer_id)
              }}
            />
            <RosterSection
              kind="actual"
              schedule={schedule}
              volunteers={volunteers}
              busy={busy}
              onSave={mutate}
              onRemove={async (kind, entry) => {
                await mutate(kind, entry.volunteer_id)
              }}
            />
          </div>
        </>
      )}
    </>
  )
}

type Props = {
  accessToken: string
  initialServiceId?: string
  onBack: () => void
}

export default function VolunteerSchedulePage({
  accessToken,
  initialServiceId,
  onBack,
}: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(
    initialServiceId ?? null,
  )
  const [start, setStart] = useState(() => localDate())
  const [end, setEnd] = useState(() => localDate(30))
  const [period, setPeriod] = useState(() => ({
    start: localDate(),
    end: localDate(30),
  }))
  const [services, setServices] = useState<Service[]>([])
  const [loading, setLoading] = useState(!initialServiceId)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (initialServiceId) return
    const controller = new AbortController()
    async function load() {
      try {
        const params = new URLSearchParams({
          start_date: period.start,
          end_date: period.end,
        })
        const result = await request<Service[]>(
          accessToken,
          `/api/admin/volunteer-schedule/services?${params}`,
          {
            signal: controller.signal,
          },
        )
        if (!controller.signal.aborted) setServices(result)
      } catch (err) {
        if (!controller.signal.aborted) setError(errorMessage(err))
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [accessToken, initialServiceId, period])

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (loading) return
    setError(null)
    if (!start || !end || end < start) {
      setError('Informe um intervalo de datas válido.')
      return
    }
    setServices([])
    setLoading(true)
    setPeriod({ start, end })
  }

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <button
          type="button"
          onClick={() => {
            if (selectedId && !initialServiceId) setSelectedId(null)
            else onBack()
          }}
        >
          {selectedId && !initialServiceId ? 'Voltar à lista' : 'Voltar'}
        </button>
      </header>
      <section className="services-content schedule-content">
        {selectedId ? (
          <ScheduleDetail
            key={selectedId}
            accessToken={accessToken}
            serviceId={selectedId}
          />
        ) : (
          <>
            <h1>Escalas de voluntários</h1>
            <p>Selecione um período e organize a equipe de cada culto.</p>
            <form className="schedule-range" onSubmit={search}>
              <label className="form-field">
                De
                <input
                  type="date"
                  required
                  value={start}
                  onChange={(event) => setStart(event.target.value)}
                />
              </label>
              <label className="form-field">
                Até
                <input
                  type="date"
                  required
                  value={end}
                  min={start}
                  onChange={(event) => setEnd(event.target.value)}
                />
              </label>
              <button type="submit" className="login-button" disabled={loading}>
                {loading ? 'Carregando...' : 'Consultar cultos'}
              </button>
            </form>
            {error && (
              <p role="alert" className="login-error">
                {error}
              </p>
            )}
            {!loading && !error && services.length === 0 && (
              <p>Nenhum culto no período informado.</p>
            )}
            <div className="schedule-service-list">
              {services.map((service) => (
                <button
                  type="button"
                  className="service-card"
                  key={service.service_id}
                  onClick={() => setSelectedId(service.service_id)}
                >
                  <strong>{service.name}</strong>
                  <span>{serviceLabel(service)}</span>
                  <small>
                    {service.is_recurring ? 'Recorrente' : 'Não recorrente'}
                  </small>
                </button>
              ))}
            </div>
          </>
        )}
      </section>
    </main>
  )
}
