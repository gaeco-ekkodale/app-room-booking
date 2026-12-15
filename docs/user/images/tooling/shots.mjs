// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

// Takes the screenshots of the user manual (docs/user/images, one folder up) by driving the real
// platform: the PluginHost with RoomBooking installed, the HQ model uploaded, nothing released and
// nothing booked yet. It releases, books and cancels on the way, so run it on a fresh platform
// only. 1600x900, red outlines with numbered badges.

import { mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const HOST = process.env.GAECO_URL ?? 'http://localhost:5000'
const USER = process.env.GAECO_USER ?? 'admin'
const PASSWORD = process.env.GAECO_PASSWORD ?? 'admin'
const BUILDING = process.env.DOCS_BUILDING ?? 'ekkodale Headquarter'
const OUT = join(dirname(fileURLToPath(import.meta.url)), '..')
const HIGHLIGHT = '#e5352b'

// A weekday a week ahead, so the window is always in the future.
const day = new Date(Date.now() + 7 * 864e5)
while ([0, 6].includes(day.getDay())) day.setDate(day.getDate() + 1)
const DATE = day.toISOString().slice(0, 10)

mkdirSync(OUT, { recursive: true })
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, locale: 'de-DE' })
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))

async function mark(locator, label) {
  await locator.first().waitFor({ state: 'visible', timeout: 15_000 })
  await locator.first().evaluate((el, color) => {
    el.style.outline = `3px solid ${color}`
    el.style.outlineOffset = '2px'
    el.dataset.docsMark = 'true'
  }, HIGHLIGHT)
  if (label === undefined) return
  const box = await locator.first().boundingBox()
  await page.evaluate(({ box, label, color }) => {
    const badge = document.createElement('div')
    badge.dataset.docsMark = 'badge'
    Object.assign(badge.style, {
      position: 'absolute', zIndex: 2147483647, width: '26px', height: '26px', borderRadius: '50%',
      background: color, color: '#fff', font: '700 15px/26px system-ui, sans-serif',
      textAlign: 'center', boxShadow: '0 1px 4px rgb(0 0 0 / 0.35)', pointerEvents: 'none',
      left: `${box.x + window.scrollX - 13}px`, top: `${box.y + window.scrollY - 13}px`,
    })
    badge.textContent = String(label)
    document.body.appendChild(badge)
  }, { box, label, color: HIGHLIGHT })
}

async function clearMarks() {
  await page.evaluate(() => {
    document.querySelectorAll('[data-docs-mark="badge"]').forEach((el) => el.remove())
    document.querySelectorAll('[data-docs-mark="true"]').forEach((el) => {
      el.style.outline = ''
      el.style.outlineOffset = ''
      delete el.dataset.docsMark
    })
  })
}

async function shot(name, marks = []) {
  for (const [i, locator] of marks.entries()) await mark(locator, marks.length > 1 ? i + 1 : undefined)
  await page.waitForTimeout(400)
  await page.screenshot({ path: join(OUT, `${name}.png`) })
  await clearMarks()
  console.log('shot', name)
}

const settle = (ms = 1500) => page.waitForTimeout(ms)
const tab = (name) => page.locator('header button, nav button, button').filter({ hasText: new RegExp(`^${name}$`) }).first()
// A storey of the availability list; its heading is a fold button ("▾ Ebene 1").
const levelSection = (name) =>
  page.locator(`xpath=//section[h3/button[normalize-space(text())="${name}"]]`)

// ── Login and the gaeco menu ────────────────────────────────────────────────────────
await page.goto(HOST)
await page.waitForSelector('#username', { timeout: 60_000 })
await shot('01-anmeldung')
await page.fill('#username', USER)
await page.fill('#password', PASSWORD)
await page.click('#kc-login')
await page.waitForURL(new RegExp(`^${HOST}`), { timeout: 60_000 })
await settle(5000)
const ok = page.locator('button:has-text("OK")')
if (await ok.count()) await ok.first().click()
await page.mouse.click(1515, 32) // the applications grid in the PluginHost header
await settle()
await page.getByText('Raumbuchung', { exact: true }).scrollIntoViewIfNeeded()
await shot('02-gaeco-menue', [page.getByText('Raumbuchung', { exact: true }), page.getByText('Navigation', { exact: true })])
await page.keyboard.press('Escape')

// ── Booking app before anything is released ─────────────────────────────────────────
await page.goto(`${HOST}/room-booking`)
await page.waitForSelector('select', { timeout: 60_000 })
await settle()
await page.selectOption('select', { label: BUILDING })
await settle(2500)
await shot('03-raumbuchung-vor-freigabe', [page.locator('select').first(), page.locator('input[aria-label="Datum"]')])

// ── Administration ──────────────────────────────────────────────────────────────────
await tab('Verwaltung').click()
await page.waitForSelector('text=Alle Räume automatisch freigeben')
await settle()
await shot('04-verwaltung-uebersicht', [
  page.getByText('Alle Räume automatisch freigeben').locator('xpath=ancestor::label[1]'),
  page.getByText('Möbel am Namen als Arbeitsplatz erkennen', { exact: false }).locator('xpath=ancestor::label[1]'),
  page.locator('xpath=//h3[normalize-space(text())="Ebene 0"]/following-sibling::button[1]'),
])

await page.locator('xpath=//h3[normalize-space(text())="Ebene 0"]/following-sibling::button[1]').click()
await settle(2000)
await page.locator('xpath=//h3[normalize-space(text())="Ebene 1"]/following-sibling::button[1]').click()
await settle(2000)
const room = (name) => page.locator(`xpath=//tr[td/span[contains(@class, "font-medium") and normalize-space(text())="${name}"]]`).first()
await room('3').locator('select').first().selectOption('no')
await settle(1500)
await shot('05-verwaltung-freigabe', [room('1').locator('select').nth(0), room('1').locator('select').nth(1), room('3').locator('select').first()])

await room('1').getByRole('button', { name: 'Möbel anzeigen' }).click()
await settle(1500)
// A desk inside room 1 (indented row), not one of the storey's loose furniture.
const desk = page.locator('tr', { has: page.locator('td.pl-10', { hasText: '(Muster)' }) }).first()
await desk.evaluate((el) => el.scrollIntoView({ block: 'center' }))
await shot('06-verwaltung-moebel', [desk.getByText('(Muster)'), desk.locator('select').first()])

// Several at once: tick rooms or furniture, then one action for all of them.
const loose = page.locator('tr', { has: page.locator('td.pl-10') })
await loose.filter({ hasText: 'Billard' }).first().getByRole('checkbox').check()
await loose.filter({ hasText: '(Muster)' }).nth(0).getByRole('checkbox').check()
await loose.filter({ hasText: '(Muster)' }).nth(1).getByRole('checkbox').check()
await page.evaluate(() => window.scrollTo(0, 0))
await settle()
const bar = page.getByText(/ausgewählt$/).locator('xpath=..')
await shot('07-verwaltung-mehrfachauswahl', [
  page.getByRole('checkbox', { name: /^Alles in Ebene 0/ }),
  bar,
])
await page.getByRole('button', { name: 'Auswahl aufheben' }).click()
await room('1').getByRole('button', { name: 'Möbel ausblenden' }).click()
await page.evaluate(() => window.scrollTo(0, 0))

// ── Availability and booking ────────────────────────────────────────────────────────
await tab('Verfügbarkeit').click()
await page.fill('input[aria-label="Datum"]', DATE)
await page.fill('input[aria-label="Von"]', '09:00')
await page.fill('input[aria-label="Bis"]', '12:00')
await page.evaluate(() => document.activeElement?.blur())
await settle(2500)
await shot('08-verfuegbarkeit', [
  page.locator('input[aria-label="Datum"]'),
  page.locator('input[placeholder="Raum oder Arbeitsplatz suchen…"]'),
  page.getByText('Nur freie anzeigen'),
  page.getByText('Großraum').first(),
])

// The first free room that is booked as a whole (rooms carry the map link, desks do not).
const freeRoom = page.locator('tr').filter({ hasText: 'Auf Karte zeigen' }).filter({ hasText: 'Frei' })
  .filter({ has: page.getByRole('button', { name: 'Buchen' }) }).first()
const bookedRoom = (await freeRoom.locator('td').nth(1).innerText()).replace(/Auf Karte zeigen[\s\S]*/, '').trim()
await freeRoom.getByRole('button', { name: 'Buchen' }).click()
await settle()
// The dialog takes over the window from above; title and times can still be changed.
await page.fill('input[placeholder="z. B. Team-Meeting"]', 'Team-Meeting')
await shot('09-buchungsdialog', [
  page.locator('form input[type="datetime-local"]').first(),
  page.locator('input[placeholder="z. B. Team-Meeting"]'),
  page.locator('form button[type="submit"]'),
])
await page.locator('form button[type="submit"]').click()
await page.getByText('Gebucht', { exact: true }).waitFor()
await page.getByRole('button', { name: 'Schließen' }).click()
await settle(2000)
const bookedRow = page.locator('tr').filter({ hasText: 'Auf Karte zeigen' })
  .filter({ hasText: new RegExp(String.raw`^\s*${bookedRoom}(?!\d)`) }).first()
await bookedRow.evaluate((el) => el.scrollIntoView({ block: 'center' }))
await shot('10-einzelbuchung', [bookedRow.locator('td').nth(1), bookedRow.getByText('Von dir gebucht')])
await page.evaluate(() => window.scrollTo(0, 0))

const boxes = page.locator('input[aria-label="Für Sammelbuchung auswählen"]')
for (let i = 0; i < 3; i++) await boxes.nth(i).check()
await boxes.nth(1).evaluate((el) => el.scrollIntoView({ block: 'center' }))
await settle()
await shot('11-sammelbuchung-auswahl', [boxes.nth(0), boxes.nth(1), boxes.nth(2), page.getByRole('button', { name: 'Ausgewählte buchen' })])
await page.getByRole('button', { name: 'Ausgewählte buchen' }).click()
await settle(2500)
await shot('12-sammelbuchung-ergebnis', [page.getByText(/Plätze gebucht/)])

// Storeys fold away.
const ebene0 = page.getByRole('button', { name: /Ebene 0/ }).first()
await ebene0.click()
await settle()
await shot('13-ebene-zugeklappt', [ebene0])
await ebene0.click()

// ── My bookings ─────────────────────────────────────────────────────────────────────
await tab('Meine Buchungen').click()
await page.waitForSelector('.MuiDataGrid-root', { timeout: 30_000 })
await settle(2000)
await shot('14-meine-buchungen', [
  page.locator('.MuiDataGrid-toolbarContainer, [class*="MuiDataGrid-toolbar"]').first(),
  page.locator('.MuiDataGrid-row').getByText('Weg zum Platz').first(),
  page.getByText('Stornieren').first(),
])

// A room that is locked after it was booked: the booking stays, with a note.
await tab('Verwaltung').click()
await page.waitForSelector('text=Alle Räume automatisch freigeben')
await settle()
await room(bookedRoom).locator('select').first().selectOption('no')
await settle(1500)
await tab('Meine Buchungen').click()
await page.waitForSelector('.MuiDataGrid-root')
await settle(2000)
await shot('15-meine-buchungen-hinweis', [page.getByText('Platz gesperrt').first()])
await tab('Verwaltung').click()
await page.waitForSelector('text=Alle Räume automatisch freigeben')
// Released again, as before (the storey was released room by room, not by "auto").
await room(bookedRoom).locator('select').first().selectOption('yes')
await settle(1500)

// ── Navigation ──────────────────────────────────────────────────────────────────────
// The same window as the bookings above, so the map shows them.
await page.goto(`${HOST}/room-navigation?date=${DATE}&from=09:00&to=12:00`)
await page.waitForSelector('select', { timeout: 60_000 })
await settle()
await page.selectOption('select', { label: BUILDING })
await settle(6000)
await shot('16-navigation-grundriss', [
  page.locator('select').first(),
  page.locator('input[aria-label="Datum"]'),
  page.getByRole('button', { name: 'Buchen', exact: true }),
  page.getByText('Frei – anklicken zum Buchen').locator('xpath=..'),
])

// A green desk opens the booking dialog. The pointer turns into a hand over rooms and bookable
// desks, so the search clicks those spots until the dialog of a desk appears.
let deskFound = false
for (let y = 190; y < 860 && !deskFound; y += 12) {
  for (let x = 360; x < 1250 && !deskFound; x += 12) {
    await page.mouse.move(x, y)
    const cursor = await page.evaluate(() => document.querySelector('.maplibregl-canvas')?.style.cursor)
    if (cursor !== 'pointer') continue
    await page.mouse.click(x, y)
    await page.waitForTimeout(600)
    if (await page.getByText('Verfügbarkeit prüfen').count()) deskFound = true
    else if (await page.locator('button:has-text("✕")').count()) await page.locator('button:has-text("✕")').first().click()
  }
}
await settle()
await shot('17-navigation-tisch-buchen')
await page.locator('button:has-text("✕")').first().click()
await settle()

// Booking mode: a click on a room opens its panel.
await page.mouse.click(Number(process.env.DOCS_ROOM_X ?? 440), Number(process.env.DOCS_ROOM_Y ?? 760))
await settle(2500)
await shot('18-navigation-raum-buchen')
await page.keyboard.press('Escape')

// From the availability list straight to a room on the map, then the route to it.
await page.goto(`${HOST}/room-booking`)
await page.waitForSelector('select', { timeout: 60_000 })
await page.selectOption('select', { label: BUILDING })
await page.waitForSelector('text=Ebene 1')
await settle()
const linkRow = levelSection('Ebene 1').getByText('Auf Karte zeigen').first()
await linkRow.evaluate((el) => el.scrollIntoView({ block: 'center' }))
await shot('19-auf-karte-zeigen', [linkRow])
await linkRow.click()
await settle(6000)
await shot('20-navigation-ziel')
await page.getByRole('button', { name: 'Ebene 0', exact: true }).click()
await settle(2500)
await page.mouse.click(Number(process.env.DOCS_START_X ?? 600), Number(process.env.DOCS_START_Y ?? 520))
await settle(3000)
await shot('21-navigation-route', [page.getByText(/Weg: \d+/).first()])

console.log('errors:', JSON.stringify(errors.slice(0, 10)))
await browser.close()
