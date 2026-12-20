import { useEffect, useState, type FormEvent } from 'react'
import './AttendanceReport.css'
import './VolunteerStatistics.css'

type Role = 'monitor' | 'reception'
type Filters = {
  start_date: string
  end_date: string
  volunteer_id: string
  role: Role | ''
  room_id: string
}
type Option = { id: string; name: string; is_active: boolean }
type Group = { key: string; label: string; planned: number; confirmed: number }
type Participation = {
  service_id: string
  service_name: string
  service_starts_at: string
  volunteer_id: string
  volunteer_name: string
  volunteer_is_active: boolean
  role: Role
  room_id: string | null
  room_name: string | null
}
type Report = {
  start_date: string
  end_date: string
  planned_assignments: number
  confirmed_participations: number
  unique_volunteers: number
  services_with_participation: number
  by_volunteer: Group[]
  by_role: Group[]
  by_room: Group[]
  by_month: Group[]
  participations: Participation[]
  volunteer_options: Option[]
  room_options: Option[]
}

const roles: Record<Role, string> = {
  monitor: 'Monitor',
  reception: 'Recepção',
}

function initialFilters(): Filters {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const prefix = `${now.getFullYear()}-${month}-`
  return {
    start_date: prefix + '01',
    end_date: prefix + String(now.getDate()).padStart(2, '0'),
    volunteer_id: '',
    role: '',
    room_id: '',
  }
}

function dateLabel(value: string): string {
  return value.slice(0, 10).split('-').reverse().join('/')
}

function serviceDateLabel(value: string): string {
  return `${dateLabel(value)} ${value.slice(11, 16)}`
}

function roomLabel(item: Participation): string {
  return item.room_name ?? 'Recepção'
}

function buildUrl(filters: Filters): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) {
    if (value) query.set(key, value)
  }
  return `/api/admin/volunteer-statistics?${query.toString()}`
}

function csvCell(value: string): string {
  // Prevent spreadsheet formula interpretation, even for names from the database.
  const safe =
    /^[\t\r\n]/.test(value) || /^[=+\-@＝＋－＠]/.test(value.trimStart())
      ? "'" + value
      : value
  return '"' + safe.replaceAll('"', '""') + '"'
}

function exportParticipations(report: Report) {
  const rows = [
    ['Data e hora do culto', 'Culto', 'Voluntário', 'Função', 'Sala/Local'],
    ...report.participations.map((item) => [
      serviceDateLabel(item.service_starts_at),
      item.service_name,
      item.volunteer_name,
      roles[item.role],
      roomLabel(item),
    ]),
  ]
  const content = rows.map((row) => row.map(csvCell).join(';')).join('\r\n')
  const url = URL.createObjectURL(
    new Blob(['\uFEFF', content], { type: 'text/csv;charset=utf-8' }),
  )
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `atuacao-voluntarios_${report.start_date}_${report.end_date}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function Breakdown({
  title,
  label,
  rows,
  initiallyOpen = false,
}: {
  title: string
  label: string
  rows: Group[]
  initiallyOpen?: boolean
}) {
  return (
    <details className="history-breakdown" open={initiallyOpen || undefined}>
      <summary>{title}</summary>
      {rows.length === 0 ? (
        <p className="admin-muted">Nenhum registro no período.</p>
      ) : (
        <div
          className="history-breakdown-scroll"
          aria-label={title}
          role="region"
          tabIndex={0}
        >
          <table>
            <thead>
              <tr>
                <th scope="col">{label}</th>
                <th scope="col">Escaladas</th>
                <th scope="col">Confirmadas</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key}>
                  <td>{row.label}</td>
                  <td>{row.planned}</td>
                  <td>{row.confirmed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  )
}

export default function VolunteerStatistics({
  accessToken,
  onBack,
}: {
  accessToken: string
  onBack: () => void
}) {
  const [filters, setFilters] = useState(initialFilters)
  const [applied, setApplied] = useState(filters)
  const [report, setReport] = useState<Report | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch(buildUrl(applied), {
          headers: { Authorization: `Bearer ${accessToken}` },
          signal: controller.signal,
        })
        if (!response.ok) {
          throw new Error(
            response.status === 401
              ? 'Sua sessão expirou. Entre novamente.'
              : response.status === 403
                ? 'Você não tem permissão para consultar este relatório.'
                : response.status === 422
                  ? 'Verifique o período e os filtros informados.'
                  : 'Não foi possível consultar as estatísticas.',
          )
        }
        const data: Report = await response.json()
        if (!controller.signal.aborted) {
          setReport(data)
          setError(null)
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          setError(
            err instanceof Error && !(err instanceof TypeError)
              ? err.message
              : 'Não foi possível conectar ao servidor.',
          )
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [accessToken, applied])

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (loading) return
    if (
      !filters.start_date ||
      !filters.end_date ||
      filters.start_date > filters.end_date
    ) {
      return
    }
    setLoading(true)
    setError(null)
    setApplied({ ...filters })
  }

  function update<K extends keyof Filters>(key: K, value: Filters[K]) {
    setFilters((current) => ({ ...current, [key]: value }))
  }

  const hasDraftChanges =
    filters.start_date !== applied.start_date ||
    filters.end_date !== applied.end_date ||
    filters.volunteer_id !== applied.volunteer_id ||
    filters.role !== applied.role ||
    filters.room_id !== applied.room_id

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <button type="button" onClick={onBack}>
          Voltar à administração
        </button>
      </header>
      <section className="services-content admin-content volunteer-statistics">
        <h1>Atuação dos voluntários</h1>
        <form className="admin-panel" onSubmit={apply}>
          <div className="volunteer-statistics-filters">
            <div className="form-field">
              <label htmlFor="vs-start">Data inicial</label>
              <input
                id="vs-start"
                type="date"
                required
                value={filters.start_date}
                max={filters.end_date || undefined}
                onChange={(event) => update('start_date', event.target.value)}
              />
            </div>
            <div className="form-field">
              <label htmlFor="vs-end">Data final</label>
              <input
                id="vs-end"
                type="date"
                required
                value={filters.end_date}
                min={filters.start_date || undefined}
                onChange={(event) => update('end_date', event.target.value)}
              />
            </div>
            <div className="form-field">
              <label htmlFor="vs-volunteer">Voluntário</label>
              <select
                id="vs-volunteer"
                value={filters.volunteer_id}
                onChange={(event) => update('volunteer_id', event.target.value)}
              >
                <option value="">Todos</option>
                {report?.volunteer_options.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.name}
                    {option.is_active ? '' : ' (inativo)'}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="vs-role">Função</label>
              <select
                id="vs-role"
                value={filters.role}
                onChange={(event) => {
                  const role = event.target.value as Filters['role']
                  setFilters((current) => ({
                    ...current,
                    role,
                    room_id: role === 'reception' ? '' : current.room_id,
                  }))
                }}
              >
                <option value="">Todas</option>
                <option value="monitor">Monitor</option>
                <option value="reception">Recepção</option>
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="vs-room">Sala</label>
              <select
                id="vs-room"
                value={filters.room_id}
                disabled={filters.role === 'reception'}
                onChange={(event) => update('room_id', event.target.value)}
              >
                <option value="">Todas</option>
                {report?.room_options.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.name}
                    {option.is_active ? '' : ' (inativa)'}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="volunteer-statistics-actions">
            <button type="submit" className="login-button" disabled={loading}>
              {loading ? 'Consultando...' : 'Consultar'}
            </button>
          </div>
        </form>
        {loading ? (
          <p role="status">Carregando estatísticas...</p>
        ) : error ? (
          <p className="admin-error" role="alert">
            {error}
          </p>
        ) : (
          report && (
            <section className="admin-panel">
              <h2>
                {dateLabel(report.start_date)} a {dateLabel(report.end_date)}
              </h2>
              {hasDraftChanges && (
                <p className="admin-muted" role="status">
                  Clique em Consultar para aplicar os novos filtros.
                </p>
              )}
              <div className="history-report-totals volunteer-statistics-totals">
                <div>
                  <strong>{report.confirmed_participations}</strong>
                  <span>Atuações confirmadas</span>
                </div>
                <div>
                  <strong>{report.unique_volunteers}</strong>
                  <span>Voluntários que atuaram</span>
                </div>
                <div>
                  <strong>{report.services_with_participation}</strong>
                  <span>Cultos com atuação registrada</span>
                </div>
                <div>
                  <strong>{report.planned_assignments}</strong>
                  <span>Escalas planejadas</span>
                </div>
              </div>
              <p className="admin-muted">
                Uma atuação é contabilizada por voluntário e culto. Escalas não
                confirmadas não são consideradas faltas.
              </p>
              <div className="history-breakdowns">
                <Breakdown
                  title="Por voluntário"
                  label="Voluntário"
                  rows={report.by_volunteer}
                  initiallyOpen
                />
                <Breakdown
                  title="Por função"
                  label="Função"
                  rows={report.by_role}
                  initiallyOpen
                />
                <Breakdown
                  title="Por sala/local"
                  label="Sala/Local"
                  rows={report.by_room}
                  initiallyOpen
                />
                <Breakdown
                  title="Por mês"
                  label="Mês"
                  rows={report.by_month}
                  initiallyOpen
                />
              </div>
              <div className="volunteer-statistics-detail-heading">
                <h2>Atuações confirmadas</h2>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={
                    report.participations.length === 0 || hasDraftChanges
                  }
                  onClick={() => exportParticipations(report)}
                >
                  Exportar atuações (CSV)
                </button>
              </div>
              {report.participations.length === 0 ? (
                <p className="admin-muted">
                  Nenhuma atuação confirmada no período selecionado.
                </p>
              ) : (
                <div
                  className="volunteer-statistics-table"
                  role="region"
                  aria-label="Atuações confirmadas"
                  tabIndex={0}
                >
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Data do culto</th>
                        <th scope="col">Culto</th>
                        <th scope="col">Voluntário</th>
                        <th scope="col">Função</th>
                        <th scope="col">Sala/Local</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.participations.map((item) => (
                        <tr key={`${item.service_id}-${item.volunteer_id}`}>
                          <td>{serviceDateLabel(item.service_starts_at)}</td>
                          <td>{item.service_name}</td>
                          <td>
                            {item.volunteer_name}
                            {item.volunteer_is_active ? '' : ' (inativo)'}
                          </td>
                          <td>{roles[item.role]}</td>
                          <td>{roomLabel(item)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )
        )}
      </section>
    </main>
  )
}
