import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import './AdminPanel.css'

type UserRole = 'admin' | 'volunteer'

type UserAccount = {
  id: string
  username: string
  role: UserRole
  is_active: boolean
}

type Volunteer = {
  id: string
  full_name: string
  is_active: boolean
}

type Room = {
  id: string
  name: string
  min_age_years: number | null
  max_age_years: number | null
}

type AccessProps = { accessToken: string }
type MutationMethod = 'POST' | 'PATCH'

async function requestError(
  response: Response,
  fallback: string,
): Promise<Error> {
  if (response.status === 401) {
    return new Error('Sua sessão expirou. Entre novamente no sistema.')
  }
  if (response.status === 403) {
    return new Error('Você não tem permissão para esta operação.')
  }
  const data: unknown = await response.json().catch(() => null)
  const detail =
    data && typeof data === 'object' && 'detail' in data ? data.detail : null
  if (typeof detail === 'string') {
    const messages: Record<string, string> = {
      'Username already exists': 'Já existe um usuário com esse nome.',
      'Room name already exists': 'Já existe uma sala com esse nome.',
      'User not found': 'Usuário não encontrado.',
      'Volunteer not found': 'Voluntário não encontrado.',
      'Room not found': 'Sala não encontrada.',
      'Current password is incorrect': 'A senha atual está incorreta.',
      'Cannot remove the last active administrator':
        'O último administrador ativo não pode ser desativado ou rebaixado.',
      'Cannot change own administrator role':
        'Outro administrador precisa alterar seu perfil.',
      'Cannot deactivate own account':
        'Outro administrador precisa desativar sua conta.',
      'Use the current-password endpoint for your own account':
        'Para alterar sua senha, use Minha senha.',
      'Password must contain at least 12 characters':
        'A senha deve ter pelo menos 12 caracteres.',
      'Password cannot contain only whitespace':
        'A senha não pode conter apenas espaços.',
      'Username cannot be blank': 'Informe o nome de usuário.',
      'Username cannot contain more than 100 characters':
        'O nome de usuário pode ter até 100 caracteres.',
    }
    if (messages[detail]) return new Error(messages[detail])
  }
  return new Error(fallback)
}

function operationError(err: unknown, fallback: string): string {
  return err instanceof Error && !(err instanceof TypeError)
    ? err.message
    : fallback
}

function useAdminRecords<T>(accessToken: string, path: string) {
  const [records, setRecords] = useState<T[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [revision, setRevision] = useState(0)
  const [listError, setListError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await fetch(path, {
          headers: { Authorization: `Bearer ${accessToken}` },
          signal: controller.signal,
        })
        if (!response.ok) {
          throw await requestError(
            response,
            'Não foi possível carregar a lista.',
          )
        }
        const data: T[] = await response.json()
        if (!controller.signal.aborted) setRecords(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setListError(
            operationError(err, 'Não foi possível carregar a lista.'),
          )
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [accessToken, path, revision])

  function refresh() {
    setLoading(true)
    setListError(null)
    setRevision((value) => value + 1)
  }

  function clearFeedback() {
    setError(null)
    setMessage(null)
  }

  const busy = loading || saving
  const canEdit = !busy && listError === null

  async function mutate(
    endpoint: string,
    method: MutationMethod,
    body: object,
    success: string,
    fallback: string,
  ): Promise<boolean> {
    if (!canEdit) return false
    setSaving(true)
    clearFeedback()
    try {
      const response = await fetch(endpoint, {
        method,
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body),
      })
      if (!response.ok) throw await requestError(response, fallback)
      setMessage(success)
      return true
    } catch (err) {
      setError(
        operationError(
          err,
          'Não foi possível confirmar a operação. Confira a lista antes de tentar novamente.',
        ),
      )
      return false
    } finally {
      refresh()
      setSaving(false)
    }
  }

  return {
    records,
    loading,
    saving,
    busy,
    canEdit,
    listError,
    error,
    message,
    setError,
    clearFeedback,
    refresh,
    mutate,
  }
}

function Feedback({
  error,
  message,
}: {
  error: string | null
  message: string | null
}) {
  return (
    <>
      {error && (
        <p role="alert" className="admin-error">
          {error}
        </p>
      )}
      {message && (
        <p role="status" className="admin-success">
          {message}
        </p>
      )}
    </>
  )
}

function RecordList({
  title,
  loading,
  busy,
  listError,
  refresh,
  children,
}: {
  title: string
  loading: boolean
  busy: boolean
  listError: string | null
  refresh: () => void
  children: ReactNode
}) {
  return (
    <section className="admin-panel">
      <div className="admin-section-heading">
        <h2>{title}</h2>
        <button
          type="button"
          className="secondary-button"
          disabled={busy}
          onClick={refresh}
        >
          Atualizar
        </button>
      </div>
      {loading ? (
        <p role="status">Carregando...</p>
      ) : listError ? (
        <p role="alert" className="admin-error">
          {listError} Clique em Atualizar para tentar novamente.
        </p>
      ) : (
        children
      )}
    </section>
  )
}

function Status({ active }: { active: boolean }) {
  return (
    <span
      className={`admin-status ${active ? 'admin-available' : 'admin-inactive'}`}
    >
      {active ? 'Ativo' : 'Inativo'}
    </span>
  )
}

function RoleField({
  value,
  onChange,
  disabled,
}: {
  value: UserRole
  onChange: (role: UserRole) => void
  disabled: boolean
}) {
  return (
    <label className="form-field">
      <span>Perfil de acesso</span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value as UserRole)}
        disabled={disabled}
      >
        <option value="volunteer">Voluntário</option>
        <option value="admin">Administrador</option>
      </select>
    </label>
  )
}

export function UserManagement({ accessToken }: AccessProps) {
  const data = useAdminRecords<UserAccount>(accessToken, '/api/users')
  const [editing, setEditing] = useState<string | null>(null)
  const [resetting, setResetting] = useState<UserAccount | null>(null)
  const [username, setUsername] = useState('')
  const [role, setRole] = useState<UserRole>('volunteer')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')

  const activeAdmins = data.records.filter(
    (user) => user.is_active && user.role === 'admin',
  ).length
  const edited = data.records.find((user) => user.id === editing)
  const lastAdmin =
    edited?.is_active && edited.role === 'admin' && activeAdmins === 1

  function clearForm() {
    setEditing(null)
    setResetting(null)
    setUsername('')
    setRole('volunteer')
    setPassword('')
    setConfirmation('')
  }

  function startEdit(user: UserAccount) {
    clearForm()
    data.clearFeedback()
    setEditing(user.id)
    setUsername(user.username)
    setRole(user.role)
  }

  function startReset(user: UserAccount) {
    clearForm()
    data.clearFeedback()
    setResetting(user)
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!data.canEdit) return
    data.clearFeedback()
    if (resetting || !editing) {
      if (!password.trim() || Array.from(password).length < 12) {
        data.setError(
          'A senha deve ter pelo menos 12 caracteres e não pode conter apenas espaços.',
        )
        return
      }
      if (password !== confirmation) {
        data.setError('As senhas não coincidem.')
        return
      }
    }
    if (!resetting && !username.trim()) {
      data.setError('Informe o nome de usuário.')
      return
    }

    if (resetting) {
      if (
        await data.mutate(
          `/api/users/${resetting.id}/password`,
          'PATCH',
          { new_password: password },
          'Senha redefinida com sucesso.',
          'Não foi possível redefinir a senha. Confira os requisitos de senha.',
        )
      )
        clearForm()
    } else if (editing) {
      if (
        await data.mutate(
          `/api/users/${editing}`,
          'PATCH',
          { username: username.trim(), role },
          'Usuário atualizado.',
          'Não foi possível atualizar o usuário. Verifique o nome e o perfil.',
        )
      )
        clearForm()
    } else {
      if (
        await data.mutate(
          '/api/users',
          'POST',
          { username: username.trim(), role, password },
          'Usuário cadastrado.',
          'Não foi possível cadastrar o usuário. Confira os dados e os requisitos de senha.',
        )
      )
        clearForm()
    }
  }

  async function toggleStatus(user: UserAccount) {
    const active = !user.is_active
    if (!data.canEdit) return
    if (!active && user.role === 'admin' && activeAdmins === 1) return
    if (!active && !window.confirm(`Desativar o acesso de ${user.username}?`))
      return
    if (
      await data.mutate(
        `/api/users/${user.id}/status`,
        'PATCH',
        { is_active: active },
        active ? 'Usuário ativado.' : 'Usuário desativado.',
        'Não foi possível alterar a situação do usuário.',
      )
    )
      clearForm()
  }

  return (
    <>
      <section className="admin-panel">
        <h2>
          {resetting
            ? `Redefinir senha de ${resetting.username}`
            : editing
              ? 'Editar usuário'
              : 'Novo usuário'}
        </h2>
        <p className="admin-muted">
          Contas de acesso são independentes do cadastro de voluntários.
        </p>
        <form className="admin-record-form" onSubmit={save}>
          <fieldset disabled={!data.canEdit}>
            {!resetting && (
              <>
                <label className="form-field">
                  <span>Nome de usuário</span>
                  <input
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                    autoComplete="off"
                    maxLength={100}
                    required
                  />
                </label>
                <RoleField
                  value={role}
                  onChange={setRole}
                  disabled={!data.canEdit || Boolean(lastAdmin)}
                />
              </>
            )}
            {(resetting || !editing) && (
              <>
                <label className="form-field">
                  <span>
                    {resetting ? 'Nova senha' : 'Senha inicial'} (mínimo de 12
                    caracteres)
                  </span>
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    required
                  />
                </label>
                <label className="form-field">
                  <span>Confirmar senha</span>
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={confirmation}
                    onChange={(event) => setConfirmation(event.target.value)}
                    required
                  />
                </label>
              </>
            )}
          </fieldset>
          <div className="admin-actions admin-form-actions">
            {(editing || resetting) && (
              <button
                type="button"
                className="secondary-button"
                disabled={data.busy}
                onClick={() => {
                  clearForm()
                  data.clearFeedback()
                }}
              >
                Cancelar
              </button>
            )}
            <button
              type="submit"
              className="login-button"
              disabled={!data.canEdit}
            >
              {data.saving
                ? 'Salvando...'
                : resetting
                  ? 'Redefinir senha'
                  : editing
                    ? 'Salvar alterações'
                    : 'Cadastrar usuário'}
            </button>
          </div>
        </form>
        <Feedback error={data.error} message={data.message} />
      </section>
      <RecordList title="Contas cadastradas" {...data}>
        {data.records.length === 0 ? (
          <p>Nenhum usuário cadastrado.</p>
        ) : (
          <div className="admin-record-list">
            {data.records.map((user) => {
              const protectedAdmin =
                user.is_active && user.role === 'admin' && activeAdmins === 1
              return (
                <article className="admin-record-row" key={user.id}>
                  <div className="admin-record-info">
                    <strong>{user.username}</strong>
                    <span>
                      {user.role === 'admin' ? 'Administrador' : 'Voluntário'}
                    </span>
                    <Status active={user.is_active} />
                    {protectedAdmin && (
                      <small>Último administrador ativo</small>
                    )}
                  </div>
                  <div className="admin-record-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={!data.canEdit}
                      onClick={() => startEdit(user)}
                    >
                      Editar
                    </button>
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={!data.canEdit}
                      onClick={() => startReset(user)}
                    >
                      Redefinir senha
                    </button>
                    <button
                      type="button"
                      className="secondary-button"
                      disabled={!data.canEdit || protectedAdmin}
                      onClick={() => void toggleStatus(user)}
                    >
                      {user.is_active ? 'Desativar' : 'Ativar'}
                    </button>
                  </div>
                </article>
              )
            })}
          </div>
        )}
      </RecordList>
    </>
  )
}

export function VolunteerManagement({ accessToken }: AccessProps) {
  const data = useAdminRecords<Volunteer>(accessToken, '/api/volunteers')
  const [editing, setEditing] = useState<string | null>(null)
  const [fullName, setFullName] = useState('')

  function clearForm() {
    setEditing(null)
    setFullName('')
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!data.canEdit) return
    data.clearFeedback()
    if (!fullName.trim()) {
      data.setError('Informe o nome completo.')
      return
    }
    if (
      await data.mutate(
        editing ? `/api/volunteers/${editing}` : '/api/volunteers',
        editing ? 'PATCH' : 'POST',
        { full_name: fullName.trim() },
        editing ? 'Voluntário atualizado.' : 'Voluntário cadastrado.',
        'Não foi possível salvar o voluntário.',
      )
    )
      clearForm()
  }

  async function toggleStatus(volunteer: Volunteer) {
    if (!data.canEdit) return
    const active = !volunteer.is_active
    if (
      !active &&
      !window.confirm(
        `Desativar ${volunteer.full_name} no cadastro de voluntários?`,
      )
    )
      return
    if (
      await data.mutate(
        `/api/volunteers/${volunteer.id}/status`,
        'PATCH',
        { is_active: active },
        active ? 'Voluntário ativado.' : 'Voluntário desativado.',
        'Não foi possível alterar a situação do voluntário.',
      )
    )
      clearForm()
  }

  return (
    <>
      <section className="admin-panel">
        <h2>{editing ? 'Editar voluntário' : 'Novo voluntário'}</h2>
        <form className="admin-record-form" onSubmit={save}>
          <fieldset disabled={!data.canEdit}>
            <label className="form-field">
              <span>Nome completo</span>
              <input
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                required
              />
            </label>
          </fieldset>
          <div className="admin-actions admin-form-actions">
            {editing && (
              <button
                type="button"
                className="secondary-button"
                disabled={data.busy}
                onClick={() => {
                  clearForm()
                  data.clearFeedback()
                }}
              >
                Cancelar
              </button>
            )}
            <button
              type="submit"
              className="login-button"
              disabled={!data.canEdit}
            >
              {data.saving
                ? 'Salvando...'
                : editing
                  ? 'Salvar alterações'
                  : 'Cadastrar voluntário'}
            </button>
          </div>
        </form>
        <Feedback error={data.error} message={data.message} />
      </section>
      <RecordList title="Voluntários cadastrados" {...data}>
        {data.records.length === 0 ? (
          <p>Nenhum voluntário cadastrado.</p>
        ) : (
          <div className="admin-record-list">
            {data.records.map((volunteer) => (
              <article className="admin-record-row" key={volunteer.id}>
                <div className="admin-record-info">
                  <strong>{volunteer.full_name}</strong>
                  <Status active={volunteer.is_active} />
                </div>
                <div className="admin-record-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={!data.canEdit}
                    onClick={() => {
                      data.clearFeedback()
                      setEditing(volunteer.id)
                      setFullName(volunteer.full_name)
                    }}
                  >
                    Editar
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={!data.canEdit}
                    onClick={() => void toggleStatus(volunteer)}
                  >
                    {volunteer.is_active ? 'Desativar' : 'Ativar'}
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </RecordList>
    </>
  )
}

export function RoomManagement({ accessToken }: AccessProps) {
  const data = useAdminRecords<Room>(accessToken, '/api/rooms')
  const [editing, setEditing] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [minAge, setMinAge] = useState('')
  const [maxAge, setMaxAge] = useState('')

  function clearForm() {
    setEditing(null)
    setName('')
    setMinAge('')
    setMaxAge('')
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!data.canEdit) return
    data.clearFeedback()
    const minimum = Number(minAge)
    const maximum = Number(maxAge)
    if (
      !name.trim() ||
      minAge === '' ||
      maxAge === '' ||
      !Number.isSafeInteger(minimum) ||
      !Number.isSafeInteger(maximum) ||
      minimum < 0 ||
      maximum < minimum
    ) {
      data.setError(
        'Informe o nome e uma faixa etária válida, com idade máxima igual ou superior à mínima.',
      )
      return
    }
    if (
      await data.mutate(
        editing ? `/api/rooms/${editing}` : '/api/rooms',
        editing ? 'PATCH' : 'POST',
        { name: name.trim(), min_age_years: minimum, max_age_years: maximum },
        editing ? 'Sala atualizada.' : 'Sala cadastrada.',
        'Não foi possível salvar a sala. Verifique o nome e a faixa etária.',
      )
    )
      clearForm()
  }

  return (
    <>
      <section className="admin-panel">
        <h2>{editing ? 'Editar sala' : 'Nova sala'}</h2>
        <p className="admin-muted">
          A faixa etária é usada na criação das sessões dos cultos. Informe as
          idades em anos completos.
        </p>
        <form className="admin-record-form" onSubmit={save}>
          <fieldset disabled={!data.canEdit}>
            <label className="form-field">
              <span>Nome da sala</span>
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
              />
            </label>
            <div className="admin-age-fields">
              <label className="form-field">
                <span>Idade mínima (anos)</span>
                <input
                  type="number"
                  min={0}
                  step={1}
                  value={minAge}
                  onChange={(event) => setMinAge(event.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                <span>Idade máxima (anos)</span>
                <input
                  type="number"
                  min={0}
                  step={1}
                  value={maxAge}
                  onChange={(event) => setMaxAge(event.target.value)}
                  required
                />
              </label>
            </div>
          </fieldset>
          <div className="admin-actions admin-form-actions">
            {editing && (
              <button
                type="button"
                className="secondary-button"
                disabled={data.busy}
                onClick={() => {
                  clearForm()
                  data.clearFeedback()
                }}
              >
                Cancelar
              </button>
            )}
            <button
              type="submit"
              className="login-button"
              disabled={!data.canEdit}
            >
              {data.saving
                ? 'Salvando...'
                : editing
                  ? 'Salvar alterações'
                  : 'Cadastrar sala'}
            </button>
          </div>
        </form>
        <Feedback error={data.error} message={data.message} />
      </section>
      <RecordList title="Salas cadastradas" {...data}>
        {data.records.length === 0 ? (
          <p>Nenhuma sala cadastrada.</p>
        ) : (
          <div className="admin-record-list">
            {data.records.map((room) => (
              <article className="admin-record-row" key={room.id}>
                <div className="admin-record-info">
                  <strong>{room.name}</strong>
                  <span>
                    {room.min_age_years === null || room.max_age_years === null
                      ? 'Faixa etária ainda não configurada'
                      : `${room.min_age_years} a ${room.max_age_years} anos`}
                  </span>
                </div>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={!data.canEdit}
                  onClick={() => {
                    data.clearFeedback()
                    setEditing(room.id)
                    setName(room.name)
                    setMinAge(
                      room.min_age_years === null
                        ? ''
                        : String(room.min_age_years),
                    )
                    setMaxAge(
                      room.max_age_years === null
                        ? ''
                        : String(room.max_age_years),
                    )
                  }}
                >
                  Editar
                </button>
              </article>
            ))}
          </div>
        )}
      </RecordList>
    </>
  )
}

export function OwnPasswordPage({
  accessToken,
  onBack,
}: AccessProps & { onBack: () => void }) {
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving) return
    setError(null)
    setMessage(null)
    if (!currentPassword) {
      setError('Informe a senha atual.')
      return
    }
    if (!newPassword.trim() || Array.from(newPassword).length < 12) {
      setError(
        'A nova senha deve ter pelo menos 12 caracteres e não pode conter apenas espaços.',
      )
      return
    }
    if (newPassword !== confirmation) {
      setError('As senhas não coincidem.')
      return
    }
    setSaving(true)
    try {
      const response = await fetch('/api/users/me/password', {
        method: 'PATCH',
        headers: {
          Authorization: `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      })
      if (!response.ok)
        throw await requestError(
          response,
          'Não foi possível alterar a senha. Confira os dados e os requisitos de senha.',
        )
      setCurrentPassword('')
      setNewPassword('')
      setConfirmation('')
      setMessage('Senha alterada com sucesso.')
    } catch (err) {
      setError(
        operationError(err, 'Não foi possível confirmar a alteração da senha.'),
      )
    } finally {
      setSaving(false)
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
        <button type="button" onClick={onBack} disabled={saving}>
          Voltar aos cultos
        </button>
      </header>
      <section className="services-content admin-password-content">
        <h1>Minha senha</h1>
        <section className="admin-panel">
          <form className="admin-record-form" onSubmit={save}>
            <fieldset disabled={saving}>
              <label className="form-field">
                <span>Senha atual</span>
                <input
                  type="password"
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(event) => setCurrentPassword(event.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                <span>Nova senha (mínimo de 12 caracteres)</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  required
                />
              </label>
              <label className="form-field">
                <span>Confirmar nova senha</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  value={confirmation}
                  onChange={(event) => setConfirmation(event.target.value)}
                  required
                />
              </label>
            </fieldset>
            <button className="login-button" type="submit" disabled={saving}>
              {saving ? 'Salvando...' : 'Alterar senha'}
            </button>
          </form>
          <Feedback error={error} message={message} />
        </section>
      </section>
    </main>
  )
}
