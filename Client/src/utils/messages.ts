// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

/** The place is booked by someone else in the window - also when the database refuses an overlap. */
export const TAKEN = 'Dieser Platz ist in diesem Zeitraum schon gebucht – bitte einen anderen Zeitraum oder Platz wählen.'
const TAKEN_MESSAGES = new Set(['Time slot not available', 'The requested time slot is not available.'])

// The service answers in English for developers; people get these German texts. A message the
// table does not know falls back to a general text, the original stays for "Technische Details".
const SERVER_TEXT: Record<string, string> = {
  'Time slot not available': TAKEN,
  'The requested time slot is not available.': TAKEN,
  'The place cannot be booked any more.': 'Der Platz ist nicht mehr zur Buchung freigegeben.',
  'A booking cannot start in the past.': 'Eine Buchung kann nicht in der Vergangenheit beginnen.',
  'start_time must be before end_time.': 'Das Ende muss nach dem Beginn liegen.',
  'end_time must be after start_time': 'Das Ende muss nach dem Beginn liegen.',
  'A booking that has ended cannot be cancelled.': 'Eine beendete Buchung kann nicht mehr storniert werden.',
  'Cancelled booking cannot be modified': 'Die Buchung ist bereits storniert.',
  'Not your booking': 'Das ist nicht deine Buchung.',
  'Booking not found': 'Die Buchung gibt es nicht mehr.',
  'Admin access required': 'Dafür sind Administratorrechte nötig.',
  'This room is not bookable.': 'Der Raum ist nicht zur Buchung freigegeben.',
  'This desk is not bookable.': 'Der Arbeitsplatz ist nicht zur Buchung freigegeben.',
  'Open-plan rooms cannot be booked directly. Book a desk instead.':
    'Im Großraum wird ein einzelner Arbeitsplatz gebucht, nicht der ganze Raum.',
  'Desks can only be booked in open-plan rooms.': 'Dieser Raum wird als Ganzes gebucht, nicht pro Arbeitsplatz.',
  'The room no longer exists in the building model.': 'Den Raum gibt es im Gebäudemodell nicht mehr.',
  'The desk no longer exists in the building model.': 'Den Arbeitsplatz gibt es im Gebäudemodell nicht mehr.',
  'The room does not exist.': 'Den Raum gibt es nicht.',
  'The desk does not exist.': 'Den Arbeitsplatz gibt es nicht.',
  'Selected more than once.': 'Mehrfach ausgewählt.',
  'Building not found': 'Das Gebäude gibt es nicht mehr.',
  'Nothing selected': 'Es ist nichts ausgewählt.',
  // Floor plan upload (IMDF archive, admins).
  'Only .zip files accepted': 'Bitte den Grundriss als ZIP-Datei (IMDF) hochladen.',
}

/** Messages with a number in them: the pattern and the German text for it. */
const SERVER_PATTERNS: [RegExp, (n: string) => string][] = [
  [/^(\d+) of the requested places cannot be booked\.$/, (n) => `${n} der ausgewählten Plätze sind nicht buchbar.`],
  [/^The archive is larger than (\d+) MB\.$/, (n) => `Die Datei ist zu groß – erlaubt sind höchstens ${n} MB.`],
  [/^The archive unpacks to more than (\d+) MB\.$/, (n) => `Das Archiv ist entpackt zu groß – erlaubt sind höchstens ${n} MB.`],
  [/^No readable IMDF archive\b/, () => 'Die Datei ist kein lesbarer Grundriss (IMDF-ZIP). Bitte die Datei prüfen.'],
]

/** Field names of the request body, as people read them. */
const FIELD: Record<string, string> = { title: 'Der Titel', notes: 'Die Notiz' }

const statusOf = (error: unknown): number | undefined => {
  const status = (error as { status?: unknown } | null)?.status
  return typeof status === 'number' ? status : undefined
}

const detailOf = (error: unknown): unknown => (error as { detail?: unknown } | null)?.detail

type ValidationItem = { loc?: unknown[]; msg?: string; type?: string; ctx?: { max_length?: number } }

/**
 * A 422 from the request check (a list of { loc, msg, type }) in German: a text that is too long
 * names its field and the limit, anything else asks to check the entries.
 */
function validationText(items: ValidationItem[]): string {
  for (const item of items) {
    const limit = item.ctx?.max_length ?? Number(/at most (\d+) character/.exec(item.msg ?? '')?.[1])
    if (item.type === 'string_too_long' || Number.isFinite(limit)) {
      const field = FIELD[String(item.loc?.[item.loc.length - 1] ?? '')] ?? 'Ein Text'
      return Number.isFinite(limit) ? `${field} ist zu lang – höchstens ${limit} Zeichen.` : `${field} ist zu lang.`
    }
  }
  return 'Eine Eingabe ist ungültig. Bitte die Angaben prüfen.'
}

/** The service's own text of a failed request, for "Technische Details". */
export function technicalMessage(error: unknown): string {
  if (!(error instanceof Error)) return String(error ?? '')
  const status = statusOf(error)
  return status ? `HTTP ${status}: ${error.message}` : error.message
}

/** A German text for a reason the service gives (e.g. per place of a batch booking). */
export function reasonText(reason: string | null | undefined): string | undefined {
  if (!reason) return undefined
  const text = reason.trim()
  if (SERVER_TEXT[text]) return SERVER_TEXT[text]
  for (const [pattern, german] of SERVER_PATTERNS) {
    const match = pattern.exec(text)
    if (match) return german(match[1])
  }
  return undefined
}

/** The reason "booked by someone else" in a list of places. */
export const TAKEN_SHORT = 'schon gebucht'

/** A reason per place, short enough for a list: "schon gebucht", else the German reason without its period. */
export function shortReason(reason: string | null | undefined): string | undefined {
  if (reason && TAKEN_MESSAGES.has(reason.trim())) return TAKEN_SHORT
  return reasonText(reason)?.replace(/\.$/, '')
}

/**
 * Whether a booking failed because someone else has the place in the window: the service's check,
 * or the database refusing an overlap that two bookings at the same moment slipped past (409).
 */
export function isTaken(error: unknown): boolean {
  if (statusOf(error) !== 409) return false
  if (error instanceof Error && TAKEN_MESSAGES.has(error.message.trim())) return true
  const conflicts = (detailOf(error) as { conflicts?: { reason?: string }[] } | undefined)?.conflicts
  return !!conflicts?.length && conflicts.every((c) => TAKEN_MESSAGES.has(c.reason?.trim() ?? ''))
}

/**
 * What to tell people about a failed request: the German text of a known service message,
 * otherwise a text by status - or the fallback, which says what did not work.
 */
export function userMessage(error: unknown, fallback: string): string {
  const status = statusOf(error)
  if (status === undefined) {
    // fetch() itself failed: no network, or the service is down.
    return error instanceof TypeError ? 'Der Raumbuchungs-Dienst ist gerade nicht erreichbar.' : fallback
  }
  if (status === 401) return 'Die Anmeldung ist abgelaufen. Bitte die Seite neu laden.'
  const known = error instanceof Error ? reasonText(error.message) : undefined
  if (known) return known
  const detail = detailOf(error)
  if (status === 422 && Array.isArray(detail)) return validationText(detail as ValidationItem[])
  if (status === 413) return 'Die Datei ist zu groß.'
  if (status === 403) return 'Dafür fehlt die Berechtigung.'
  if (status >= 500) return 'Der Raumbuchungs-Dienst hat einen Fehler gemeldet. Bitte gleich noch einmal versuchen.'
  return fallback
}
