import { useEffect, useState } from 'react'
import ChildAvatar from './ChildAvatar'
import {
  MAX_PHOTO_BYTES,
  readPhotoDataUrl,
  type PhotoDraft,
} from './childPhoto'

type Props = {
  draft: PhotoDraft | null | undefined
  childId?: string
  name: string
  accessToken: string
  onChange: (photo: PhotoDraft | null | undefined) => void
}

export default function ChildPhotoFields({
  draft,
  childId,
  name,
  accessToken,
  onChange,
}: Props) {
  const [error, setError] = useState<string | null>(null)
  const [preview, setPreview] = useState<{ file: File; url: string } | null>(
    null,
  )
  const file = draft?.file

  useEffect(() => {
    if (!file) return
    let active = true
    void readPhotoDataUrl(file).then(
      (url) => {
        if (active) setPreview({ file, url })
      },
      () => {
        if (active) setError('Não foi possível visualizar a fotografia.')
      },
    )
    return () => {
      active = false
    }
  }, [file])

  return (
    <div className="child-photo-fields">
      <label className="form-field">
        Foto da criança (opcional)
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
          onChange={(event) => {
            const selected = event.target.files?.[0]
            event.target.value = ''
            if (!selected) return
            setError(null)
            if (selected.size > MAX_PHOTO_BYTES || !selected.size) {
              setError('Selecione uma imagem de até 5 MB.')
              return
            }
            if (
              selected.type &&
              !['image/jpeg', 'image/png', 'image/webp'].includes(selected.type)
            ) {
              setError('Use uma imagem JPEG, PNG ou WebP.')
              return
            }
            onChange({ file: selected, consentConfirmed: false })
          }}
        />
      </label>
      <small>
        JPEG, PNG ou WebP, até 5 MB. Uso exclusivo na identificação interna.
      </small>
      {error && (
        <p role="alert" className="login-error">
          {error}
        </p>
      )}
      {draft ? (
        <>
          {preview && preview.file === draft.file && (
            <img
              className="child-photo-preview"
              src={preview.url}
              alt="Prévia da fotografia selecionada"
            />
          )}
          <label className="checkbox-field child-photo-consent">
            <input
              type="checkbox"
              required
              checked={draft.consentConfirmed}
              onChange={(event) =>
                onChange({ ...draft, consentConfirmed: event.target.checked })
              }
            />
            Confirmo que o responsável autorizou esta foto para identificação no
            ministério.
          </label>
          <button
            type="button"
            className="secondary-button"
            onClick={() => {
              setError(null)
              onChange(undefined)
            }}
          >
            {childId ? 'Cancelar troca de foto' : 'Remover foto selecionada'}
          </button>
        </>
      ) : childId && draft === undefined ? (
        <div className="child-photo-identity">
          <ChildAvatar
            childId={childId}
            name={name}
            accessToken={accessToken}
            large
          />
          <button
            type="button"
            className="secondary-button"
            onClick={() => onChange(null)}
          >
            Remover foto
          </button>
        </div>
      ) : childId && draft === null ? (
        <div className="child-photo-identity">
          <span>A fotografia será removida ao salvar.</span>
          <button
            type="button"
            className="secondary-button"
            onClick={() => onChange(undefined)}
          >
            Desfazer remoção
          </button>
        </div>
      ) : null}
    </div>
  )
}
