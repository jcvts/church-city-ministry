export type PhotoDraft = { file: File; consentConfirmed: boolean }

export const MAX_PHOTO_BYTES = 5 * 1024 * 1024

export function readPhotoDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') resolve(reader.result)
      else reject(new Error('Não foi possível ler a fotografia.'))
    }
    reader.onerror = () =>
      reject(new Error('Não foi possível ler a fotografia.'))
    reader.readAsDataURL(file)
  })
}

export async function photoPayload(photo: PhotoDraft | null | undefined) {
  if (photo == null) return photo
  if (!photo.consentConfirmed) {
    throw new Error('Confirme a autorização do responsável para usar a foto.')
  }
  const data = await readPhotoDataUrl(photo.file)
  return {
    image_base64: data.slice(data.indexOf(',') + 1),
    consent_confirmed: true,
  }
}
