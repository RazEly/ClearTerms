const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: 'medium',
  timeStyle: 'short',
})

const timeFormatter = new Intl.DateTimeFormat(undefined, {
  hour: '2-digit',
  minute: '2-digit',
})

/** User-facing timestamps deliberately stop at minutes. */
export function formatDateTime(value: string | Date) {
  return dateTimeFormatter.format(new Date(value))
}

export function formatTime(value: string | Date) {
  return timeFormatter.format(new Date(value))
}
