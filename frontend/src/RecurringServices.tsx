import { useEffect, useState, type FormEvent } from 'react'

type RecurringService = {
  id: number
  name: string | null
  weekday: number
  starts_at: string
  ends_at: string
  is_active: boolean
}

type Props = {
  accessToken: string
  onBack: () => void
}

const weekdays = [
  'Segunda-feira',
  'Terça-feira',
  'Quarta-feira',
  'Quinta-feira',
  'Sexta-feira',
  'Sábado',
  'Domingo',
]

export default function RecurringServices({
  accessToken,
  onBack,
}: Props) {
  const [services, setServices] = useState<RecurringService[]>([])
  const [name, setName] = useState('')
  const [weekday, setWeekday] = useState(6)
  const [startsAt, setStartsAt] = useState('18:00')
  const [endsAt, setEndsAt] = useState('20:00')
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    async function loadServices() {
      try {
        const response = await fetch('/api/admin/recurring-services', {
          headers: {
            Authorization: `Bearer ${accessToken}`,
          },
          signal: controller.signal,
        })

        if (!response.ok) {
          throw new Error('Failed to load recurring services')
        }

        const data: RecurringService[] = await response.json()
        setServices(data)
      } catch {
        if (!controller.signal.aborted) {
          setError('Não foi possível carregar os cultos recorrentes.')
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false)
        }
      }
    }

    void loadServices()

    return () => controller.abort()
  }, [accessToken])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSaving) return

    setError(null)
    setMessage(null)

    if (endsAt <= startsAt) {
      setError('O horário de término deve ser posterior ao início.')
      return
    }

    setIsSaving(true)

    try {
      const response = await fetch('/api/admin/recurring-services', {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          name: name.trim() || null,
          weekday,
          starts_at: startsAt,
          ends_at: endsAt,
        }),
      })

      if (!response.ok) {
        throw new Error('Failed to create recurring service')
      }

      const created: RecurringService = await response.json()

      setServices((current) =>
        [...current, created].sort(
          (a, b) =>
            a.weekday - b.weekday ||
            a.starts_at.localeCompare(b.starts_at),
        ),
      )

      setName('')
      setMessage('Culto recorrente cadastrado com sucesso!')
    } catch {
      setError('Não foi possível cadastrar o culto.')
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

        <button type="button" onClick={onBack}>
          Voltar
        </button>
      </header>

      <section className="services-content">
        <h1>Configuração de cultos</h1>
        <p>Cadastre os cultos que acontecem semanalmente.</p>

        <form className="login-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label htmlFor="service-name">Nome do culto</label>
            <input
              id="service-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Ex.: Culto da Família"
            />
          </div>

          <div className="form-field">
            <label htmlFor="service-weekday">Dia da semana</label>
            <select
              id="service-weekday"
              value={weekday}
              onChange={(event) =>
                setWeekday(Number(event.target.value))
              }
            >
              {weekdays.map((day, index) => (
                <option key={day} value={index}>
                  {day}
                </option>
              ))}
            </select>
          </div>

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

          {error && <p role="alert" className="login-error">{error}</p>}
          {message && <p role="status">{message}</p>}

          <button
            type="submit"
            className="login-button"
            disabled={isSaving}
          >
            {isSaving ? 'Salvando...' : 'Cadastrar culto'}
          </button>
        </form>

        <h2>Cultos cadastrados</h2>

        {isLoading ? (
          <p role="status">Carregando...</p>
        ) : services.length === 0 ? (
          <p>Nenhum culto recorrente cadastrado.</p>
        ) : (
          <div className="services-list">
            {services.map((service) => (
              <div className="service-card" key={service.id}>
                <strong>
                  {service.name || 'Culto'}
                </strong>
                <span>{weekdays[service.weekday]}</span>
                <span>
                  {service.starts_at.slice(0, 5)} –{' '}
                  {service.ends_at.slice(0, 5)}
                </span>
                <small>
                  {service.is_active ? 'Ativo' : 'Inativo'}
                </small>
              </div>
            ))}
          </div>
        )}
      </section>
    </main>
  )
}
