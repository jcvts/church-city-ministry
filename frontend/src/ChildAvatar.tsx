import { useEffect, useState } from 'react'
import './ChildPhoto.css'

type Props = {
  childId: string
  name: string
  accessToken: string
  large?: boolean
}

export default function ChildAvatar({
  childId,
  name,
  accessToken,
  large,
}: Props) {
  const [loaded, setLoaded] = useState<{
    id: string
    token: string
    url: string
  } | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    let objectUrl: string | undefined

    async function load() {
      try {
        const response = await fetch(
          `/api/children/${encodeURIComponent(childId)}/photo`,
          {
            headers: { Authorization: `Bearer ${accessToken}` },
            cache: 'no-store',
            signal: controller.signal,
          },
        )
        if (!response.ok) return
        const blob = await response.blob()
        if (controller.signal.aborted) return
        objectUrl = URL.createObjectURL(blob)
        setLoaded({ id: childId, token: accessToken, url: objectUrl })
      } catch {
        // An unavailable photo never prevents identification by name.
      }
    }
    void load()
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [childId, accessToken])

  const photo =
    loaded?.id === childId && loaded.token === accessToken ? loaded.url : null
  const initials = name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0] ?? '')
    .join('')
    .toUpperCase()

  return (
    <span
      className={`child-avatar${large ? ' child-avatar-large' : ''}`}
      aria-hidden="true"
    >
      {photo ? <img src={photo} alt="" /> : initials || '—'}
    </span>
  )
}
