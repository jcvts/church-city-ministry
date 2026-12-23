import { useEffect, useState } from 'react'
import type { MinistryProfile } from './ministryProfile'

type Service = {
  service_id: string
  name: string
  starts_at: string
  ends_at: string | null
}

type ServiceSelectionProps = {
  accessToken: string
  profile: MinistryProfile
  onSelectService: (service: Service) => void
  onCreateService: () => void
  onOpenFamilies: () => void
  onLogout: () => void
  onOwnPassword: () => void
  onOpenSettings?: () => void
  onOpenSchedule?: () => void
}

function getLocalDate(): string {
  const now = new Date()
  const year = now.getFullYear()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')

  return `${year}-${month}-${day}`
}

function formatTime(value: string): string {
  const time = value.split('T')[1]?.slice(0, 5)
  return time ?? '--:--'
}

export default function ServiceSelection({
  accessToken,
  profile,
  onSelectService,
  onCreateService,
  onOpenFamilies,
  onLogout,
  onOwnPassword,
  onOpenSettings,
  onOpenSchedule,
}: ServiceSelectionProps) {
  const [services, setServices] = useState<Service[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()

    async function loadServices() {
      try {
        const response = await fetch(`/api/services?date=${getLocalDate()}`, {
          headers: {
            Authorization: `Bearer ${accessToken}`,
          },
          signal: controller.signal,
        })

        if (!response.ok) {
          throw new Error('Failed to load services')
        }

        const data: Service[] = await response.json()
        setServices(data)
      } catch (error) {
        if (controller.signal.aborted) return

        console.error(error)
        setError('Não foi possível carregar os cultos.')
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false)
        }
      }
    }

    void loadServices()

    return () => controller.abort()
  }, [accessToken])

  return (
    <main className="services-page">
      <header className="services-header">
        <img
          src="/kids-logo.jpeg"
          alt="Church City Kids"
          className="services-logo"
        />
        <div className="services-header-actions">
          <button type="button" onClick={onOpenFamilies}>
            Famílias
          </button>
          {onOpenSchedule && (
            <button type="button" onClick={onOpenSchedule}>
              Escalas
            </button>
          )}
          {onOpenSettings && (
            <button type="button" onClick={onOpenSettings}>
              Administração
            </button>
          )}
          <button type="button" onClick={onOwnPassword}>
            Minha senha
          </button>
          <button type="button" onClick={onLogout}>
            Sair
          </button>
        </div>
      </header>

      <section className="services-content">
        <div className="services-content-heading">
          <div>
            <p className="ministry-identity">
              {profile.church_name} · {profile.ministry_name}
            </p>
            <h1>Cultos de hoje</h1>
            <p>Escolha o culto para iniciar a recepção das crianças.</p>
          </div>

          <button
            type="button"
            className="login-button add-service-button"
            onClick={onCreateService}
          >
            + Adicionar culto
          </button>
        </div>

        {isLoading && <p role="status">Carregando cultos...</p>}

        {error && (
          <p role="alert" className="login-error">
            {error}
          </p>
        )}

        {!isLoading && !error && services.length === 0 && (
          <p className="service-empty">Nenhum culto cadastrado para hoje.</p>
        )}

        {!isLoading && !error && services.length > 0 && (
          <div className="services-list">
            {services.map((service) => (
              <button
                key={service.service_id}
                type="button"
                className="service-card service-selection-card"
                onClick={() => onSelectService(service)}
              >
                <strong>{service.name}</strong>
                <span className="service-card-time">
                  {formatTime(service.starts_at)}
                  {service.ends_at ? ` – ${formatTime(service.ends_at)}` : ''}
                </span>
                <span className="service-card-action">Selecionar culto →</span>
              </button>
            ))}
          </div>
        )}
      </section>
    </main>
  )
}

export type { Service }
