// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { api } from './client'
import { Booking, BookingCreate } from '../types'

export const getMyBookings = () => api.get<Booking[]>('/bookings/me')

export const checkAvailability = (params: {
  room_id?: string
  desk_id?: string
  start_time: string
  end_time: string
}) => {
  const q = new URLSearchParams(params as Record<string, string>).toString()
  return api.get<{ available: boolean; start_time: string; end_time: string }>(
    `/bookings/availability?${q}`,
  )
}

export const createBooking = (data: BookingCreate) =>
  api.post<Booking>('/bookings/', data)

export interface BookingTarget {
  room_id?: string
  desk_id?: string
}

/** All or none: a 409 ApiError carries `detail.conflicts` naming each place that failed. */
export const createBookings = (
  items: BookingTarget[],
  start_time: string,
  end_time: string,
  title?: string,
) => api.post<Booking[]>('/bookings/batch', { items, start_time, end_time, title })

export const cancelBooking = (id: string) =>
  api.delete<void>(`/bookings/${id}`)
