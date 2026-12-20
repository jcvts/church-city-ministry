// Presentation only: do not use these helpers to validate or change stored data.
export function displayPhone(value: string | null | undefined): string {
  if (!value?.trim()) return ''
  const original = value.trim()
  // Keep international numbers, extensions and unfamiliar formats intact.
  if (!/^\+?[\d\s().-]+$/.test(original)) return original

  let digits = original.replace(/\D/g, '')
  const hasCountryCode =
    digits.startsWith('55') && (digits.length === 12 || digits.length === 13)
  if (original.startsWith('+') && !hasCountryCode) return original
  if (hasCountryCode) digits = digits.slice(2)

  const hasAreaCode = digits.length === 10 || digits.length === 11
  if (hasCountryCode && !hasAreaCode) return original
  if (hasAreaCode && digits.startsWith('0')) return original

  const number = hasAreaCode ? digits.slice(2) : digits
  if (!/^(?:[2-9]\d{7}|9\d{8})$/.test(number)) return original

  const formatted = `${number.slice(0, -4)}-${number.slice(-4)}`
  if (!hasAreaCode) return formatted
  return `${hasCountryCode ? '+55 ' : ''}(${digits.slice(0, 2)}) ${formatted}`
}

function isCalendarDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const year = Number(value.slice(0, 4))
  const month = Number(value.slice(5, 7))
  const day = Number(value.slice(8, 10))
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0)
  const days =
    month === 2 ? (leap ? 29 : 28) : [4, 6, 9, 11].includes(month) ? 30 : 31
  return year > 0 && month >= 1 && month <= 12 && day >= 1 && day <= days
}

export function displayAge(
  birthDate: string,
  referenceDate: string,
): string | null {
  if (
    !isCalendarDate(birthDate) ||
    !isCalendarDate(referenceDate) ||
    birthDate > referenceDate
  )
    return null

  const years =
    Number(referenceDate.slice(0, 4)) -
    Number(birthDate.slice(0, 4)) -
    (referenceDate.slice(5) < birthDate.slice(5) ? 1 : 0)

  if (years === 0) return 'menos de 1 ano'
  return years === 1 ? '1 ano' : `${years} anos`
}

export function displayBirthDate(
  birthDate: string,
  referenceDate: string,
  ageTitle: string,
): string {
  if (!isCalendarDate(birthDate)) return birthDate || 'Não informada'
  const date = birthDate.split('-').reverse().join('/')
  const age = displayAge(birthDate, referenceDate)
  return age === null ? date : `${date} · ${ageTitle}: ${age}`
}
