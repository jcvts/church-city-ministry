
import { useState, type FormEvent } from 'react'

type Frequency = 'daily' | 'weekly' | 'monthly'

type Props = {
  accessToken: string
  userRole: 'admin' | 'volunteer'
  onBack: () => void
  onCreated: (serviceId?: string) => void
}

function getLocalDate(): string {
  const now = new Date()
  const year = now.getFullYear()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')

  return `${year}-${month}-${day}`
}

function formatDate(value: string): string {
  return value.split('-').reverse().join('/')
}

export default function CreateService({
  accessToken,
  userRole,
  onBack,
  onCreated,
}: Props) {
  const [name, setName] = useState('')
  const [date, setDate] = useState(getLocalDate)
  const [startsAt, setStartsAt] = useState('18:00')
  const [endsAt, setEndsAt] = useState('20:00')
  const [repeat, setRepeat] = useState(false)
  const [frequency, setFrequency] = useState<Frequency>('weekly')
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const isRecurring = userRole === 'admin' && repeat
  const defaultName = `Culto ${formatDate(date)}`

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (isSaving) return

    setError(null)

    if (!date || !startsAt || !endsAt) {
      setError('Preencha a data e os horários do culto.')
      return
    }

    if (endsAt <= startsAt) {
      setError('O horário de término deve ser posterior ao início.')
      return
    }

    setIsSaving(true)

    try {
      const endpoint = isRecurring
        ? '/api/admin/recurring-services'
        : '/api/services'

      const body = isRecurring
        ? {
            name: name.trim() || null,
            frequency,
            start_date: date,
            starts_at: startsAt,
            ends_at: endsAt,
          }
        : {
            name: name.trim() || defaultName,
            starts_at: `${date}T${startsAt}:00`,
            ends_at: `${date}T${endsAt}:00`,
          }

      const response = await fetch(endpoint, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body),
      })

      if (response.status === 401) {
        setError('Sua sessão expirou. Entre novamente no sistema.')
        return
      }

      if (response.status === 403) {
        setError('Você não tem permissão para realizar esta operação.')
        return
      }

      if (response.status === 409) {
        setError(
          'Não foi possível cadastrar o culto. Verifique a configuração das salas.',
        )
        return
      }

      if (!response.ok) {
        setError('Não foi possível cadastrar o culto. Verifique os dados.')
        return
      }

      if (isRecurring) {
        onCreated()
      } else {
        const created: { service_id: string } = await response.json()
        onCreated(created.service_id)
      }
    } catch {
      setError('Não foi possível conectar ao servidor.')
    } finally {
      setIsSaving(false)
    }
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
          onClick={onBack}
          disabled={isSaving}
        >
          Voltar
        </button>
      </header>

      <section className="services-content">
        <div className="service-form-card">
          <h1>Adicionar culto</h1>
          <p>Preencha os dados do culto.</p>

          <form className="service-form" onSubmit={handleSubmit}>
            <fieldset disabled={isSaving}>
              <div className="form-field">
                <label htmlFor="service-name">
                  Nome do culto (opcional)
                </label>
                <input
                  id="service-name"
                  type="text"
                  value={name}
                  placeholder={defaultName}
                  onChange={(event) => setName(event.target.value)}
                />
              </div>

              <div className="form-field">
                <label htmlFor="service-date">Data</label>
                <input
                  id="service-date"
                  type="date"
                  value={date}
                  onChange={(event) => setDate(event.target.value)}
                  required
                />
              </div>

              <div className="service-time-fields">
                <div className="form-field">
                  <label htmlFor="service-start">Início</label>
                  <input
                    id="service-start"
                    type="time"
                    value={startsAt}
                    onChange={(event) => setStartsAt(event.target.value)}
                    required
                  />
                </div>

                <div className="form-field">
                  <label htmlFor="service-end">Término</label>
                  <input
                    id="service-end"
                    type="time"
                    value={endsAt}
                    onChange={(event) => setEndsAt(event.target.value)}
                    required
                  />
                </div>
              </div>

              {userRole === 'admin' && (
                <div className="service-recurrence">
                  <label className="checkbox-field">
                    <input
                      type="checkbox"
                      checked={repeat}
                      onChange={(event) => setRepeat(event.target.checked)}
                    />
                    Repetir
                  </label>

                  {repeat && (
                    <div className="form-field">
                      <label htmlFor="service-frequency">
                        Frequência
                      </label>
                      <select
                        id="service-frequency"
                        value={frequency}
                        onChange={(event) =>
                          setFrequency(event.target.value as Frequency)
                        }
                      >
                        <option value="daily">Diariamente</option>
                        <option value="weekly">Semanalmente</option>
                        <option value="monthly">Mensalmente</option>
                      </select>

                      <small className="form-hint">
                        A recorrência começa na data selecionada.
                        {frequency === 'monthly' &&
                          ' Meses sem o dia selecionado serão ignorados.'}
                      </small>
                    </div>
                  )}
                </div>
              )}
            </fieldset>

            {error && (
              <p role="alert" className="login-error">
                {error}
              </p>
            )}

            <div className="service-form-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={onBack}
                disabled={isSaving}
              >
                Cancelar
              </button>

              <button
                type="submit"
                className="login-button"
                disabled={isSaving}
              >
                {isSaving ? 'Salvando...' : 'Adicionar culto'}
              </button>
            </div>
          </form>
        </div>
      </section>
    </main>
  )
}
