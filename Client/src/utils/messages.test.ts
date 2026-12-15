// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { describe, expect, it } from 'vitest'
import { isTaken, reasonText, shortReason, TAKEN, technicalMessage, userMessage } from './messages'

/** Shaped like ApiError: a message, the HTTP status and what the service said. */
const failed = (status: number, message: string, detail?: unknown) =>
  Object.assign(new Error(message), { status, detail: detail ?? message })

describe('user message', () => {
  it('says known service messages in German', () => {
    expect(userMessage(failed(409, 'Time slot not available'), 'x')).toBe(TAKEN)
    expect(userMessage(failed(422, 'A booking cannot start in the past.'), 'x')).toMatch(/Vergangenheit/)
  })

  it('counts the places of a failed batch', () => {
    expect(userMessage(failed(409, '3 of the requested places cannot be booked.'), 'x')).toBe(
      '3 der ausgewählten Plätze sind nicht buchbar.',
    )
  })

  it('explains an expired sign-in, an unreachable or failing service', () => {
    expect(userMessage(failed(401, 'Not authenticated'), 'x')).toMatch(/Anmeldung/)
    expect(userMessage(new TypeError('Failed to fetch'), 'x')).toMatch(/nicht erreichbar/)
    expect(userMessage(failed(502, 'Bad Gateway'), 'x')).toMatch(/Fehler gemeldet/)
  })

  it('never shows an unknown English message, but what failed', () => {
    expect(userMessage(failed(400, 'Something internal'), 'Buchung fehlgeschlagen.')).toBe('Buchung fehlgeschlagen.')
    expect(userMessage('weird', 'Buchung fehlgeschlagen.')).toBe('Buchung fehlgeschlagen.')
  })
})

describe('reason text', () => {
  it('translates the reason of one place, and stays empty for unknown ones', () => {
    expect(reasonText('This desk is not bookable.')).toBe('Der Arbeitsplatz ist nicht zur Buchung freigegeben.')
    expect(reasonText('new reason')).toBeUndefined()
    expect(reasonText(null)).toBeUndefined()
  })
})

describe('technical message', () => {
  it('keeps the original text with its status for the details', () => {
    expect(technicalMessage(failed(409, 'Time slot not available'))).toBe('HTTP 409: Time slot not available')
    expect(technicalMessage(new Error('boom'))).toBe('boom')
  })
})

describe('a place booked by someone else (409)', () => {
  it('is recognised from the service check and from the database refusing an overlap', () => {
    expect(isTaken(failed(409, 'Time slot not available'))).toBe(true)
    // Batch booking refused by the database: the conflict names no place.
    const batch = failed(409, 'The requested time slot is not available.', {
      message: 'The requested time slot is not available.',
      conflicts: [{ reason: 'The requested time slot is not available.' }],
    })
    expect(isTaken(batch)).toBe(true)
  })

  it('is not a refusal for other reasons', () => {
    expect(isTaken(failed(409, 'The place cannot be booked any more.'))).toBe(false)
    expect(isTaken(failed(422, 'Time slot not available'))).toBe(false)
    expect(isTaken(new Error('Time slot not available'))).toBe(false)
  })

  it('is short in a list of places', () => {
    expect(shortReason('The requested time slot is not available.')).toBe('schon gebucht')
    expect(shortReason('This desk is not bookable.')).toBe('Der Arbeitsplatz ist nicht zur Buchung freigegeben')
    expect(shortReason('unknown')).toBeUndefined()
  })
})

describe('checks of the request (422) and uploads (413, 400)', () => {
  it('names a text that is too long and its limit', () => {
    const tooLong = failed(422, 'String should have at most 255 characters', [
      {
        type: 'string_too_long',
        loc: ['body', 'title'],
        msg: 'String should have at most 255 characters',
        ctx: { max_length: 255 },
      },
    ])
    expect(userMessage(tooLong, 'x')).toBe('Der Titel ist zu lang – höchstens 255 Zeichen.')
    const notes = failed(422, 'String should have at most 2000 characters', [
      { loc: ['body', 'notes'], msg: 'String should have at most 2000 characters' },
    ])
    expect(userMessage(notes, 'x')).toBe('Die Notiz ist zu lang – höchstens 2000 Zeichen.')
  })

  it('asks to check other invalid entries', () => {
    const invalid = failed(422, 'Input should be a valid datetime', [
      { loc: ['body', 'start_time'], msg: 'Input should be a valid datetime' },
    ])
    expect(userMessage(invalid, 'x')).toMatch(/Eingabe ist ungültig/)
  })

  it('explains a floor plan upload that is too big or broken', () => {
    expect(userMessage(failed(413, 'The archive is larger than 50 MB.'), 'x')).toBe(
      'Die Datei ist zu groß – erlaubt sind höchstens 50 MB.',
    )
    expect(userMessage(failed(400, 'The archive unpacks to more than 500 MB.'), 'x')).toMatch(
      /entpackt zu groß – erlaubt sind höchstens 500 MB/,
    )
    expect(userMessage(failed(400, 'No readable IMDF archive: File is not a zip file'), 'x')).toMatch(
      /kein lesbarer Grundriss/,
    )
    expect(userMessage(failed(413, 'Request Entity Too Large'), 'x')).toBe('Die Datei ist zu groß.')
  })
})
