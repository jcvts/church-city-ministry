
import { useEffect, useState, type FormEvent } from 'react'
import './App.css'
import CheckIn from './CheckIn'
import CreateService from './CreateService'
import VolunteerSchedulePage from './VolunteerSchedulePage'
import FamilyManagement from './FamilyManagement'
import AdminPanel from './AdminPanel'
import {
  defaultMinistryProfile,
  ministryRequest,
  type MinistryProfile,
  type MinistrySetupStatus,
} from './ministryProfile'
import { OwnPasswordPage } from './AdminManagement'
import ServiceSelection, { type Service } from './ServiceSelection'
import SessionSelection, { type Session } from './SessionSelection'

type LoginResponse = {
  access_token: string
  token_type: string
  role: 'admin' | 'volunteer'
}

function AppContent({ isDemo }: { isDemo: boolean }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [accessToken, setAccessToken] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selectedService, setSelectedService] = useState<Service | null>(null)
  const [userRole, setUserRole] = useState<'admin' | 'volunteer' | null>(null)
  const [showSettings, setShowSettings] = useState(false)
  const [initialAdminView, setInitialAdminView] = useState<'menu' | 'setup'>('menu')
  const [profile, setProfile] = useState(defaultMinistryProfile)

  useEffect(() => {
    const controller = new AbortController()
    ministryRequest<MinistryProfile>('/api/ministry-profile', undefined, {
      signal: controller.signal,
    })
      .then((data) => {
        if (!controller.signal.aborted) setProfile(data)
      })
      .catch(() => {
        // Keep the last known/default identity if the server is unavailable.
      })
    return () => controller.abort()
  }, [accessToken])
  const [showOwnPassword, setShowOwnPassword] = useState(false)
  const [showCreateService, setShowCreateService] = useState(false)
  const [scheduleTarget, setScheduleTarget] = useState<{ serviceId?: string } | null>(null)
  const [showFamilies, setShowFamilies] = useState(false)
  const [selectedSession, setSelectedSession] = useState<Session | null>(null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (isLoading) return

    setIsLoading(true)
    setError(null)

    try {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          username: username.trim(),
          password,
        }),
      })

      if (response.status === 401) {
        setError('Usuário ou senha incorretos.')
        return
      }

      if (!response.ok) {
        setError('Não foi possível realizar o login. Tente novamente.')
        return
      }

      const data: LoginResponse = await response.json()

      if (
        !data.access_token ||
        data.token_type.toLowerCase() !== 'bearer' ||
        (data.role !== 'admin' && data.role !== 'volunteer')
      ) {
        setError('Resposta de autenticação inválida.')
        return
      }

      if (data.role === 'admin') {
        try {
          const setup = await ministryRequest<MinistrySetupStatus>(
            '/api/admin/initial-setup',
            data.access_token,
          )
          setProfile({
            church_name: setup.church_name,
            ministry_name: setup.ministry_name,
          })
          if (!setup.setup_completed) {
            setInitialAdminView('setup')
            setShowSettings(true)
          }
        } catch {
          // Setup is an orientation, not a prerequisite for authentication.
          // The administrator can explicitly open it from the admin menu.
        }
      }
      setUserRole(data.role)
      setAccessToken(data.access_token)
      setPassword('')

    } catch {
      setError(
        'Não foi possível conectar ao servidor. Verifique se o sistema está em execução.',
      )
    } finally {
      setIsLoading(false)
    }
  }




if (accessToken) {
  if (showOwnPassword) {
    return (
      <OwnPasswordPage
        accessToken={accessToken}
        onBack={() => setShowOwnPassword(false)}
      />
    )
  }

  if (showFamilies && userRole) {
    return (
      <FamilyManagement
        accessToken={accessToken}
        userRole={userRole}
        onBack={() => setShowFamilies(false)}
      />
    )
  }

  if (scheduleTarget) {
    return (
      <VolunteerSchedulePage
        accessToken={accessToken}
        initialServiceId={scheduleTarget.serviceId}
        onBack={() => setScheduleTarget(null)}
      />
    )
  }

  if (showCreateService && userRole) {
    return (
      <CreateService
        accessToken={accessToken}
        userRole={userRole}
        onBack={() => setShowCreateService(false)}
        onCreated={(serviceId) => {
          setShowCreateService(false)
          if (serviceId) setScheduleTarget({ serviceId })
        }}
      />
    )
  }

  if (showSettings && userRole === 'admin') {
    return (
      <AdminPanel
        accessToken={accessToken}
        initialView={initialAdminView}
        onProfileChanged={setProfile}
        onBack={() => setShowSettings(false)}
      />
    )
  }

  if (selectedService) {
    if (selectedSession) {
      return (
        <CheckIn
          accessToken={accessToken}
          service={selectedService}
          userRole={userRole ?? 'volunteer'}
          session={selectedSession}
          onBack={() => setSelectedSession(null)}
          onOpenSchedule={(status) => {
            setSelectedSession({ ...selectedSession, status })
            setScheduleTarget({ serviceId: selectedService.service_id })
          }}
        />
      )
    }

    return (
      <SessionSelection
        accessToken={accessToken}
        service={selectedService}
        onBack={() => setSelectedService(null)}
        onSelectSession={setSelectedSession}
        onOpenSchedule={() => setScheduleTarget({ serviceId: selectedService.service_id })}
      />
    )
  }

  return (
    <ServiceSelection
      accessToken={accessToken}
      profile={profile}
      onSelectService={setSelectedService}
      onCreateService={() => setShowCreateService(true)}
      onOpenFamilies={() => setShowFamilies(true)}
      onOpenSchedule={userRole === 'admin' ? () => setScheduleTarget({}) : undefined}
      onOwnPassword={() => setShowOwnPassword(true)}
      onOpenSettings={
        userRole === 'admin'
          ? () => {
              setInitialAdminView('menu')
              setShowSettings(true)
            }
          : undefined
      }
      onLogout={() => {
        setAccessToken(null)
        setUserRole(null)
        setSelectedService(null)
        setShowSettings(false)
        setInitialAdminView('menu')
        setShowOwnPassword(false)
        setShowCreateService(false)
        setScheduleTarget(null)
        setShowFamilies(false)
        setUsername('')
        setPassword('')
        setError(null)
        setSelectedSession(null)
      }}
    />
  )
}

  return (
    <main className="login-page">
      <section className="login-card" aria-labelledby="login-title">
        <header className="login-header">
          <img
            src="/kids-logo.jpeg"
            alt="Church City Kids"
            className="login-logo"
          />

          <h1 id="login-title" className="ministry-identity">
            Bem-vindo ao {profile.ministry_name}
          </h1>
          <p>Entre para iniciar a recepção das crianças.</p>
        </header>

        {isDemo && (
          <div className="demo-login-help">
            <p>Preencha os acessos iniciais da demonstração:</p>
            <div className="demo-login-actions">
              <button
                type="button"
                disabled={isLoading}
                onClick={() => {
                  setUsername('demo.admin')
                  setPassword('ChurchCityDemo2026!')
                  setError(null)
                }}
              >
                Administrador
              </button>
              <button
                type="button"
                disabled={isLoading}
                onClick={() => {
                  setUsername('demo.recepcao')
                  setPassword('ChurchCityDemo2026!')
                  setError(null)
                }}
              >
                Recepção
              </button>
            </div>
          </div>
        )}

        <form className="login-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label htmlFor="username">Usuário</label>
            <input
              id="username"
              name="username"
              type="text"
              autoComplete="username"
              placeholder="Digite seu usuário"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              disabled={isLoading}
              required
            />
          </div>

          <div className="form-field">
            <label htmlFor="password">Senha</label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              placeholder="Digite sua senha"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              disabled={isLoading}
              required
            />
          </div>

          {error && (
            <p role="alert" className="login-error">
              {error}
            </p>
          )}

          <button
            type="submit"
            className="login-button"
            disabled={isLoading}
          >
            {isLoading ? 'Entrando...' : 'Entrar'}
          </button>
        </form>

        <footer className="login-footer ministry-identity">
          {profile.church_name}
        </footer>
      </section>
    </main>
  )
}

function App() {
  const [isDemo, setIsDemo] = useState(
    () => window.location.port === '8765' &&
      ['127.0.0.1', 'localhost'].includes(window.location.hostname),
  )

  useEffect(() => {
    const controller = new AbortController()
    ministryRequest<{ environment: 'production' | 'demo' }>(
      '/api/environment',
      undefined,
      { signal: controller.signal },
    ).then((data) => {
      if (!controller.signal.aborted) setIsDemo(data.environment === 'demo')
    }).catch(() => {
      // The installed demonstration also has a dedicated local port.
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    const previous = document.title
    if (isDemo) document.title = 'Demonstração — Church City Kids'
    return () => { document.title = previous }
  }, [isDemo])

  return (
    <div className={isDemo ? 'demo-environment' : undefined}>
      {isDemo && (
        <aside className="demo-environment-banner" aria-label="Ambiente de demonstração">
          <strong>DEMONSTRAÇÃO</strong>
          <span>Use apenas dados fictícios. Sem ligação com a recepção real.</span>
        </aside>
      )}
      <AppContent isDemo={isDemo} />
    </div>
  )
}

export default App
