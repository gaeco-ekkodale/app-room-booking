// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useQuery, useQueryClient } from '@tanstack/react-query'
import { DataGrid, GridColDef } from '@mui/x-data-grid'
import { deDE } from '@mui/x-data-grid/locales'
import { Chip, ThemeProvider } from '@mui/material'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { getMyBookings, cancelBooking } from '../api/bookings'
import { notify } from '../features/progress/progressBoard'
import { createHostTheme } from '../shared/hostTheme'
import { ConfirmBar, ErrorNote, Intro } from '../shared/components'
import { navigationLink } from '../shared/routing'
import { fromIsoRange } from '../utils/timeWindow'
import { Booking } from '../types'
import { bookingSubject, formatWindow } from '../utils/labels'
import { technicalMessage, userMessage } from '../utils/messages'

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' })
}
function formatTime(iso: string) {
  return new Date(iso).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' })
}

// The grid in German, with an empty state that says how to get a first booking.
const LOCALE_TEXT = {
  ...deDE.components.MuiDataGrid.defaultProps.localeText,
  noRowsLabel: 'Noch keine Buchungen – Räume und Arbeitsplätze bucht man unter „Verfügbarkeit“ oder im Grundriss.',
}

/** "Meine Buchungen": every own booking across buildings, with the way there and cancelling. */
export function AllBookings() {
  const qc = useQueryClient()
  const [theme] = useState(createHostTheme)
  // The booking whose cancellation is being confirmed, in the bar above the table.
  const [confirming, setConfirming] = useState<Booking | null>(null)
  const [cancelling, setCancelling] = useState(false)
  const { data: bookings = [], isLoading, error } = useQuery({
    queryKey: ['my-bookings'],
    queryFn: getMyBookings,
  })

  async function handleCancel(booking: Booking) {
    setCancelling(true)
    try {
      await cancelBooking(booking.id)
      notify({ severity: 'success', title: `Buchung storniert – ${bookingSubject(booking)} ist wieder frei.` })
    } catch (e) {
      notify({ severity: 'error', title: userMessage(e, 'Die Buchung konnte nicht storniert werden.') })
      return
    } finally {
      setCancelling(false)
      setConfirming(null)
    }
    await qc.invalidateQueries({ queryKey: ['my-bookings'] })
    // The availability tab caches the place as taken by this booking.
    await qc.invalidateQueries({ queryKey: ['occupancy'] })
  }

  const rows = bookings.map((b) => ({
    id: b.id,
    status: b.status,
    building: b.building_name ?? '—',
    level: b.level_name ?? '—',
    subject: bookingSubject(b),
    title: b.title ?? '',
    note:
      b.space_state === 'removed'
        ? 'Platz existiert nicht mehr'
        : b.space_state === 'locked'
          ? 'Platz gesperrt'
          : '',
    date: b.start_time,
    timeFrom: b.start_time,
    timeTo: b.end_time,
    _booking: b,
  }))

  const columns: GridColDef[] = [
    {
      field: 'status',
      headerName: 'Status',
      width: 110,
      type: 'singleSelect',
      valueOptions: [
        { value: 'confirmed', label: 'Aktiv' },
        { value: 'cancelled', label: 'Storniert' },
      ],
      renderCell: ({ value }) => (
        <Chip
          label={value === 'confirmed' ? 'Aktiv' : 'Storniert'}
          color={value === 'confirmed' ? 'success' : 'default'}
          size="small"
          variant="outlined"
        />
      ),
    },
    { field: 'building', headerName: 'Gebäude', width: 160 },
    { field: 'level', headerName: 'Geschoss', width: 110 },
    { field: 'subject', headerName: 'Raum / Arbeitsplatz', width: 220 },
    { field: 'title', headerName: 'Titel', flex: 1, minWidth: 140 },
    {
      field: 'note',
      headerName: 'Hinweis',
      width: 180,
      renderCell: ({ value }) =>
        value ? <span className="text-xs font-medium text-amber-700">{value}</span> : null,
    },
    {
      field: 'date',
      headerName: 'Datum',
      width: 110,
      valueGetter: (v: string) => new Date(v),
      renderCell: ({ row }) => formatDate(row.date),
      type: 'date',
    },
    {
      field: 'timeFrom',
      headerName: 'Von',
      width: 70,
      sortable: false,
      filterable: false,
      renderCell: ({ value }) => formatTime(value as string),
    },
    {
      field: 'timeTo',
      headerName: 'Bis',
      width: 70,
      sortable: false,
      filterable: false,
      renderCell: ({ value }) => formatTime(value as string),
    },
    {
      field: 'map',
      headerName: '',
      width: 130,
      sortable: false,
      filterable: false,
      disableExport: true,
      // Only places on a floor plan; the navigation opens with the booking's place as destination.
      renderCell: ({ row }) =>
        row._booking.building_id && row._booking.room_imdf_id && row.status === 'confirmed' ? (
          <Link
            to={navigationLink({
              buildingId: row._booking.building_id,
              roomId: row._booking.desk_id ? undefined : (row._booking.room_id ?? undefined),
              deskId: row._booking.desk_id ?? undefined,
              window: fromIsoRange(row._booking.start_time, row._booking.end_time),
            })}
            className="text-xs font-medium text-primary hover:underline"
          >
            Weg zum Platz
          </Link>
        ) : null,
    },
    {
      field: 'actions',
      headerName: '',
      width: 100,
      sortable: false,
      filterable: false,
      disableExport: true,
      renderCell: ({ row }) =>
        row.status === 'confirmed' ? (
          <button
            onClick={() => setConfirming(row._booking)}
            className="text-xs text-red-600 hover:text-red-800"
          >
            Stornieren
          </button>
        ) : null,
    },
  ]

  return (
    <div className="flex-1 flex flex-col px-4 py-5 sm:px-6 overflow-hidden">
      <h2 className="text-lg font-semibold text-gray-900 mb-1">Meine Buchungen</h2>
      <Intro>
        Deine Buchungen in allen Gebäuden. „Weg zum Platz“ öffnet die Navigation mit dem gebuchten Raum oder
        Arbeitsplatz als Ziel – auch über mehrere Geschosse.
      </Intro>
      {confirming && (
        <div className="mb-3">
          <ConfirmBar
            text={`Buchung ${bookingSubject(confirming)}, ${formatWindow(confirming.start_time, confirming.end_time)} stornieren? Der Platz wird wieder frei.`}
            action="Stornieren"
            busyLabel="Wird storniert…"
            busy={cancelling}
            onConfirm={() => void handleCancel(confirming)}
            onCancel={() => setConfirming(null)}
          />
        </div>
      )}
      {error ? (
        <ErrorNote
          text={userMessage(error, 'Deine Buchungen konnten nicht geladen werden. Bitte gleich noch einmal versuchen.')}
          detail={technicalMessage(error)}
        />
      ) : (
        <div className="flex-1 min-h-0">
          <ThemeProvider theme={theme}>
            <DataGrid
              rows={rows}
              columns={columns}
              loading={isLoading}
              localeText={LOCALE_TEXT}
              showToolbar
              initialState={{
                sorting: { sortModel: [{ field: 'date', sort: 'asc' }] },
                filter: {
                  filterModel: {
                    items: [{ field: 'status', operator: 'is', value: 'confirmed' }],
                  },
                },
              }}
              pageSizeOptions={[25, 50, 100]}
              disableRowSelectionOnClick
              sx={{
                border: 'none',
                bgcolor: 'white',
                borderRadius: 2,
                '& .MuiDataGrid-cell': { fontSize: 13 },
                '& .MuiDataGrid-columnHeader': { bgcolor: '#f9fafb', fontSize: 13 },
              }}
            />
          </ThemeProvider>
        </div>
      )}
    </div>
  )
}
