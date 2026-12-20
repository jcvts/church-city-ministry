import { useEffect, useState, type FormEvent } from 'react'
import './AdminPanel.css'

type Frequency = 'daily' | 'weekly' | 'monthly'

type RecurringService = {
  id: number
  name: string | null
  frequency: Frequency
  start_date: string | null
  weekday: number | null
  day_of_month: number | null
  starts_at: string
  ends_at: string
  is_active: boolean
}

type Props = {
  accessToken: string
  onBack: () => void
}

type ScheduleForm = {
  name: string
  frequency: Frequency
  startDate: string
  weekday: number
  startsAt: string
  endsAt: string
}

const endpoint = '/api/admin/recurring-services'
const weekdays = [
  'Segunda-feira',
  'Terça-feira',
  'Quarta-feira',
  'Quinta-feira',
  'Sexta-feira',
  'Sábado',
  'Domingo',
]

function getLocalDate(): string {
  const now = new Date()
  const year = now.getFullYear()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function emptyForm(): ScheduleForm {
  return {
    name: '',
    frequency: 'weekly',
    startDate: getLocalDate(),
    weekday: 6,
    startsAt: '18:00',
    endsAt: '20:00',
  }
}

function formatDate(value: string): string {
  return value.split('-').reverse().join('/')
}

function frequencyLabel(service: RecurringService): string {
  if (service.frequency === 'daily') return 'Diariamente'
  if (service.frequency === 'monthly') {
    return `Mensalmente · dia ${service.day_of_month}`
  }
  return service.weekday === null
    ? 'Semanalmente'
    : `Semanalmente · ${weekdays[service.weekday]}`
}

function timeValue(value: string): number {
  const [hours, minutes, seconds = 0] = value.split(':').map(Number)
  return hours * 3600 + minutes * 60 + seconds
}

function errorMessage(status: number, fallback: string): string {
  if (status === 401) return 'Sua sessão expirou. Entre novamente no sistema.'
  if (status === 403) return 'Você não tem permissão para esta operação.'
  if (status === 404) return 'Culto recorrente não encontrado. Atualize a lista.'
  if (status === 422) return 'Verifique a frequência, a data e os horários.'
  return fallback
}

export default function RecurringServices({ accessToken, onBack }: Props) {
  const [services, setServices] = useState<RecurringService[]>([])
  const [form, setForm] = useState<ScheduleForm>(emptyForm)
  const [editing, setEditing] = useState<RecurringService | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [revision, setRevision] = useState(0)
  const [listError, setListError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  const busy = isLoading || isSaving
  const canEdit = !busy && listError === null
  const legacyWeekly =
    editing?.frequency === 'weekly' &&
    editing.start_date === null &&
    form.frequency === 'weekly'

  useEffect(() => {
    const controller = new AbortController()

    async function loadServices() {
      try {
        const response = await fetch(endpoint, {
          headers: { Authorization: `Bearer ${accessToken}` },
          signal: controller.signal,
        })

        if (!response.ok) {
          throw new Error(
            errorMessage(response.status, 'Não foi possível carregar os cultos recorrentes.'),
          )
        }

        const data: RecurringService[] = await response.json()
        if (!controller.signal.aborted) setServices(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setListError(
            err instanceof Error && !(err instanceof TypeError)
              ? err.message
              : 'Não foi possível carregar os cultos recorrentes.',
          )
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false)
      }
    }

    void loadServices()
    return () => controller.abort()
  }, [accessToken, revision])

  function refresh() {
    setIsLoading(true)
    setListError(null)
    setRevision((current) => current + 1)
  }

  function updateForm<K extends keyof ScheduleForm>(
    key: K,
    value: ScheduleForm[K],
  ) {
    setForm((current) => ({ ...current, [key]: value }))
  }

  function clearFeedback() {
    setError(null)
    setMessage(null)
  }

  function startEditing(service: RecurringService) {
    clearFeedback()
    setEditing(service)
    setForm({
      name: service.name ?? '',
      frequency: service.frequency,
      startDate: service.start_date ?? '',
      weekday: service.weekday ?? 6,
      startsAt: service.starts_at,
      endsAt: service.ends_at,
    })
  }

  function resetForm() {
    setEditing(null)
    setForm(emptyForm())
  }

  async function mutate(
    url: string,
    method: 'POST' | 'PATCH',
    body: object,
    success: string,
  ): Promise<boolean> {
    if (!canEdit) return false
    clearFeedback()
    setIsSaving(true)

    try {
      const response = await fetch(url, {
        method,
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body),
      })
      if (!response.ok) {
        throw new Error(errorMessage(response.status, 'Não foi possível salvar o culto recorrente.'))
      }
      setMessage(success)
      return true
    } catch (err) {
      setError(
        err instanceof Error && !(err instanceof TypeError)
          ? err.message
          : 'Não foi possível confirmar a operação. Confira a lista antes de tentar novamente.',
      )
      return false
    } finally {
      refresh()
      setIsSaving(false)
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!canEdit) return
    clearFeedback()

    if (!form.startDate && !legacyWeekly) {
      setError('Informe a data de início da recorrência.')
      return
    }
    if (
      !form.startsAt ||
      !form.endsAt ||
      timeValue(form.endsAt) <= timeValue(form.startsAt)
    ) {
      setError('O horário de término deve ser posterior ao início.')
      return
    }

    const saved = await mutate(
      editing ? `${endpoint}/${editing.id}` : endpoint,
      editing ? 'PATCH' : 'POST',
      {
        name: form.name.trim() || null,
        frequency: form.frequency,
        start_date: form.startDate || null,
        weekday: form.frequency === 'weekly' && !form.startDate
          ? form.weekday
          : null,
        starts_at: form.startsAt,
        ends_at: form.endsAt,
      },
      editing ? 'Culto recorrente atualizado.' : 'Culto recorrente cadastrado.',
    )

    if (saved) resetForm()
  }

  async function toggleStatus(service: RecurringService) {
    await mutate(
      `${endpoint}/${service.id}`,
      'PATCH',
      { is_active: !service.is_active },
      service.is_active ? 'Recorrência desativada.' : 'Recorrência ativada.',
    )
  }

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <button type="button" onClick={onBack} disabled={isSaving}>
          Voltar à administração
        </button>
      </header>

      <section className="services-content admin-content">
        <h1>Cultos recorrentes</h1>
        <p className="admin-muted">
          A recorrência define a geração de novos cultos. Alterações não
          modificam cultos já gerados.
        </p>
        <section className="admin-panel">
          <h2>{editing ? 'Editar culto recorrente' : 'Nova recorrência'}</h2>
          <form className="admin-record-form" onSubmit={handleSubmit}>
            <fieldset disabled={!canEdit}>
              <div className="form-field">
                <label htmlFor="service-name">Nome do culto (opcional)</label>
                <input
                  id="service-name"
                  value={form.name}
                  onChange={(event) => updateForm('name', event.target.value)}
                  placeholder="Ex.: Culto da Família"
                />
              </div>
              <div className="form-field">
                <label htmlFor="service-frequency">Frequência</label>
                <select
                  id="service-frequency"
                  value={form.frequency}
                  onChange={(event) =>
                    updateForm('frequency', event.target.value as Frequency)
                  }
                >
                  <option value="daily">Diariamente</option>
                  <option value="weekly">Semanalmente</option>
                  <option value="monthly">Mensalmente</option>
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="service-date">
                  Data de início{legacyWeekly ? ' (opcional)' : ''}
                </label>
                <input
                  id="service-date"
                  type="date"
                  value={form.startDate}
                  onChange={(event) => updateForm('startDate', event.target.value)}
                  required={!legacyWeekly}
                />
                {form.frequency === 'weekly' && !legacyWeekly && (
                  <small className="admin-muted">
                    O culto será repetido no mesmo dia da semana da data inicial.
                  </small>
                )}
                {legacyWeekly && (
                  <small className="admin-muted">
                    Esta recorrência antiga pode continuar sem uma data inicial.
                    Se informar uma data, ela definirá o dia da semana.
                  </small>
                )}
                {form.frequency === 'monthly' && (
                  <small className="admin-muted">
                    O culto será repetido no mesmo dia do mês. Meses sem esse
                    dia serão ignorados.
                  </small>
                )}
              </div>
              {legacyWeekly && !form.startDate && (
                <div className="form-field">
                  <label htmlFor="service-weekday">Dia da semana</label>
                  <select
                    id="service-weekday"
                    value={form.weekday}
                    onChange={(event) =>
                      updateForm('weekday', Number(event.target.value))
                    }
                  >
                    {weekdays.map((day, index) => (
                      <option key={day} value={index}>{day}</option>
                    ))}
                  </select>
                </div>
              )}
              <div className="admin-age-fields">
                <div className="form-field">
                  <label htmlFor="service-start">Início</label>
                  <input
                    id="service-start"
                    type="time"
                    step="any"
                    value={form.startsAt}
                    onChange={(event) => updateForm('startsAt', event.target.value)}
                    required
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="service-end">Término</label>
                  <input
                    id="service-end"
                    type="time"
                    step="any"
                    value={form.endsAt}
                    onChange={(event) => updateForm('endsAt', event.target.value)}
                    required
                  />
                </div>
              </div>
            </fieldset>
            <div className="admin-form-actions">
              <button type="submit" className="login-button" disabled={!canEdit}>
                {isSaving ? 'Salvando...' : editing ? 'Salvar alterações' : 'Cadastrar culto'}
              </button>
              {editing && (
                <button
                  type="button"
                  className="secondary-button"
                  disabled={isSaving}
                  onClick={() => {
                    resetForm()
                    clearFeedback()
                  }}
                >
                  Cancelar edição
                </button>
              )}
            </div>
          </form>
          {error && <p role="alert" className="admin-error">{error}</p>}
          {message && <p role="status" className="admin-success">{message}</p>}
        </section>

        <section className="admin-panel">
          <div className="admin-section-heading">
            <h2>Cultos cadastrados</h2>
            <button
              type="button"
              className="secondary-button"
              disabled={busy}
              onClick={refresh}
            >
              Atualizar
            </button>
          </div>

          {isLoading ? (
            <p role="status">Carregando...</p>
          ) : listError ? (
            <p role="alert" className="admin-error">
              {listError} Clique em Atualizar para tentar novamente.
            </p>
          ) : services.length === 0 ? (
            <p>Nenhum culto recorrente cadastrado.</p>
          ) : (
            <div className="admin-record-list">
              {services.map((service) => (
                <article key={service.id} className="admin-record-row">
                  <div className="admin-record-info">
                    <strong>{service.name || 'Culto'}</strong>
                    <span>{frequencyLabel(service)}</span>
                    <span>
                      {service.start_date
                        ? `A partir de ${formatDate(service.start_date)}`
                        : 'Sem data inicial'}
                    </span>
                    <span>
                      {service.starts_at.slice(0, 5)} – {service.ends_at.slice(0, 5)}
                    </span>
                    <span className={`admin-status ${service.is_active ? 'admin-available' : 'admin-inactive'}`}>
                      {service.is_active ? 'Ativo' : 'Inativo'}
                    </span>
                  </div>
                  <div className="admin-record-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={!canEdit || editing !== null}
                      onClick={() => startEditing(service)}
                    >
                      Editar
                    </button>
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={!canEdit || editing !== null}
                      onClick={() => void toggleStatus(service)}
                    >
                      {service.is_active ? 'Desativar' : 'Ativar'}
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </section>
    </main>
  )
}
