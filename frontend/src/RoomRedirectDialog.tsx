import { useEffect, useRef, useState } from 'react'
import './RoomRedirectDialog.css'

export type RoomDestination = {
  session_id: string
  name: string
  min_age_years: number
  max_age_years: number
  status: 'scheduled' | 'open'
}

export type RoomRedirectOptions = {
  code: 'room_redirect_required'
  age: number
  destinations: RoomDestination[]
}

export function isRoomRedirectOptions(
  value: unknown,
): value is RoomRedirectOptions {
  if (
    !value ||
    typeof value !== 'object' ||
    !('code' in value) ||
    value.code !== 'room_redirect_required' ||
    !('age' in value) ||
    typeof value.age !== 'number' ||
    !('destinations' in value) ||
    !Array.isArray(value.destinations)
  ) {
    return false
  }
  return value.destinations.every(
    (item: unknown) =>
      !!item &&
      typeof item === 'object' &&
      'session_id' in item &&
      typeof item.session_id === 'string' &&
      'name' in item &&
      typeof item.name === 'string' &&
      'min_age_years' in item &&
      typeof item.min_age_years === 'number' &&
      'max_age_years' in item &&
      typeof item.max_age_years === 'number' &&
      'status' in item &&
      (item.status === 'scheduled' || item.status === 'open'),
  )
}

type Props = {
  childName: string
  sourceName: string
  sourceAgeRange: string
  options: RoomRedirectOptions
  isBusy: boolean
  optionsChanged: boolean
  canConfirm: boolean
  onConfirm: (destination: RoomDestination) => void
  onCancel: () => void
}

export default function RoomRedirectDialog({
  childName,
  sourceName,
  sourceAgeRange,
  options,
  isBusy,
  optionsChanged,
  canConfirm,
  onConfirm,
  onCancel,
}: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleRef = useRef<HTMLHeadingElement>(null)
  const [selectedId, setSelectedId] = useState('')
  const destinations = options.destinations
  const destination =
    destinations.length === 1
      ? destinations[0]
      : destinations.find((item) => item.session_id === selectedId)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    dialog.showModal()
    titleRef.current?.focus()
    return () => dialog.close()
  }, [])

  return (
    <dialog
      ref={dialogRef}
      className="room-redirect-dialog"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="room-redirect-title"
      aria-describedby="room-redirect-description"
      onCancel={(event) => {
        event.preventDefault()
        if (!isBusy) onCancel()
      }}
    >
      <header className="room-redirect-heading">
        <span className="room-redirect-symbol" aria-hidden="true">
          !
        </span>
        <div>
          <h2 ref={titleRef} id="room-redirect-title" tabIndex={-1}>
            {destinations.length
              ? 'Encaminhamento para outra sala'
              : 'Nenhuma sala disponível'}
          </h2>
          <p id="room-redirect-description">
            A idade da criança não corresponde à faixa etária da sala atual.
          </p>
        </div>
      </header>

      <dl className="room-redirect-details">
        <dt>Criança</dt>
        <dd>
          {childName} · {options.age} anos
        </dd>
        <dt>Sala atual</dt>
        <dd>
          {sourceName} · {sourceAgeRange}
        </dd>
      </dl>

      {optionsChanged && (
        <p role="status" className="room-redirect-unavailable">
          A sala escolhida não está mais disponível. Confira as opções
          atualizadas.
        </p>
      )}

      {destinations.length > 1 && (
        <div className="form-field">
          <label htmlFor="room-redirect-destination">
            Selecione a sala apropriada
          </label>
          <select
            id="room-redirect-destination"
            value={selectedId}
            onChange={(event) => setSelectedId(event.target.value)}
            disabled={isBusy}
          >
            <option value="">Selecione uma sala</option>
            {destinations.map((item) => (
              <option key={item.session_id} value={item.session_id}>
                {item.name} ({item.min_age_years}–{item.max_age_years} anos)
                {' · '}
                {item.status === 'open' ? 'Aberta' : 'Agendada'}
              </option>
            ))}
          </select>
        </div>
      )}

      {destination && (
        <div className="room-redirect-destination">
          <span>Sala de destino</span>
          <strong>{destination.name}</strong>
          <span>
            {destination.min_age_years}–{destination.max_age_years} anos
          </span>
          <p>
            {destination.status === 'scheduled'
              ? 'A sessão será aberta automaticamente e a entrada será registrada nesta sala.'
              : 'A sessão já está aberta. A entrada será registrada nesta sala.'}
          </p>
        </div>
      )}

      {destinations.length === 0 && (
        <p className="room-redirect-unavailable">
          Não há sessão aberta ou agendada para esta idade neste culto. Sessões
          encerradas, canceladas e salas inativas não podem receber novas
          entradas. Nenhuma entrada foi registrada. Consulte o administrador.
        </p>
      )}

      {destinations.length > 0 && (
        <p className="room-redirect-help">
          A seleção do pager será preservada. Você continuará na recepção atual.
        </p>
      )}

      <div className="room-redirect-actions">
        {destinations.length > 0 && (
          <button
            className="login-button"
            type="button"
            disabled={isBusy || !canConfirm || !destination}
            onClick={() => {
              if (destination && canConfirm) onConfirm(destination)
            }}
          >
            {isBusy
              ? 'Registrando entrada...'
              : destination
                ? `Confirmar entrada em ${destination.name}`
                : 'Confirmar entrada'}
          </button>
        )}
        <button
          className="secondary-button"
          type="button"
          disabled={isBusy}
          onClick={onCancel}
        >
          {destinations.length ? 'Cancelar entrada' : 'Fechar'}
        </button>
      </div>
    </dialog>
  )
}
