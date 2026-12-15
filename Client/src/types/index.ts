// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

export interface User {
  id: string
  email: string
  name: string
  role: 'user' | 'admin'
  is_active: boolean
  created_at: string
}

export interface UseCase {
  id: string
  name: string
}

/** GET /use-cases/assigned; `graph` is false when the service runs without Kafka. */
export interface AssignedUseCases {
  graph: boolean
  use_cases: UseCase[]
}

export interface Building {
  id: string
  name: string
  address: string | null
  lat: number | null
  lon: number | null
  imdf_data: IMDFData | null
  created_at: string
  graph_node_id?: string | null
  // Whether the navigation can show it (an IMDF floor plan exists)
  has_geometry?: boolean
  /** Floor plan from the IFC model: none / waiting / converting / ready / failed. */
  geometry_status?: string | null
  geometry_error?: string | null
}

export interface IMDFData {
  'manifest.json'?: Record<string, unknown>
  address?: GeoJSONFeatureCollection
  venue?: GeoJSONFeatureCollection
  building?: GeoJSONFeatureCollection
  level?: GeoJSONFeatureCollection
  unit?: GeoJSONFeatureCollection
  opening?: GeoJSONFeatureCollection
  relationship?: GeoJSONFeatureCollection
  /** Furniture footprints; the id is the IFC GlobalId, like a desk's global_id. */
  fixture?: GeoJSONFeatureCollection
}

export interface GeoJSONFeatureCollection {
  type: 'FeatureCollection'
  features: GeoJSONFeature[]
}

export interface GeoJSONFeature {
  type: 'Feature'
  id?: string
  geometry: GeoJSONGeometry | null
  properties: Record<string, unknown>
}

export type GeoJSONGeometry =
  | { type: 'Point'; coordinates: [number, number] }
  | { type: 'Polygon'; coordinates: [number, number][][] }
  | { type: 'MultiPolygon'; coordinates: [number, number][][][] }

export interface Level {
  id: string
  building_id: string
  imdf_id: string | null
  name: string
  short_name: string | null
  ordinal: number
  elevation: number | null
  footprint: GeoJSONGeometry | null
}

export interface Room {
  id: string
  level_id: string
  imdf_id: string | null
  /** The room number (IFC Name). */
  name: string
  /** The room name (IFC LongName). */
  long_name?: string | null
  category: string
  capacity: number | null
  features: string[] | null
  is_open_plan: boolean
  /** Released by an admin; only then can it be booked. */
  is_bookable: boolean
  geometry: GeoJSONGeometry | null
  /** The graph node it was projected from; none for a room entered by hand. */
  graph_node_id?: string | null
  /** The IFC GlobalId of the space. */
  global_id?: string | null
  /** Net floor area in m², if the model has it. */
  area?: number | null
}

export interface Desk {
  id: string
  /** Desks from the graph may hang on their storey only. */
  room_id: string | null
  level_id?: string | null
  global_id?: string | null
  name: string
  is_bookable: boolean
  features: string[] | null
  geometry: GeoJSONGeometry | null
  graph_node_id?: string | null
}

export type BookingStatus = 'confirmed' | 'cancelled'

export interface Booking {
  id: string
  user_id: string
  room_id: string | null
  desk_id: string | null
  start_time: string
  end_time: string
  title: string | null
  notes: string | null
  status: BookingStatus
  created_at: string
  room_name?: string | null
  room_long_name?: string | null
  desk_name?: string | null
  level_name?: string | null
  building_name?: string | null
  building_id?: string | null
  level_id?: string | null
  room_imdf_id?: string | null
  // ok | locked (taken out of booking by an admin) | removed (gone from the building model)
  space_state?: 'ok' | 'locked' | 'removed'
}

export interface BookingCreate {
  room_id?: string
  desk_id?: string
  start_time: string
  end_time: string
  title?: string
  notes?: string
}

// non-bookable categories (navigation, utilities)
export const UNBOOKABLE_CATEGORIES = new Set([
  'corridor', 'stairs', 'elevator', 'restroom', 'unspecified',
])

// map fill color per category
export const CATEGORY_COLOR: Record<string, string> = {
  office: '#C8E6C9',
  'room.conferenceroom': '#BBDEFB',
  room: '#E8EAF6',
  lobby: '#FFF9C4',
  storage: '#F5F5F5',
  corridor: '#E0E0E0',
  stairs: '#E0E0E0',
  elevator: '#E0E0E0',
  restroom: '#E0E0E0',
  unspecified: '#EEEEEE',
}

// GET /buildings/{id}/occupancy - what is free in a time window
/** A place in the chosen window: free, booked by someone else, or booked by me. */
export type PlaceStatus = 'free' | 'busy' | 'mine'

export interface DeskOccupancy {
  id: string
  name: string
  free: boolean
  my_booking_id: string | null
}

export interface RoomOccupancy {
  id: string
  name: string
  long_name: string | null
  area: number | null
  capacity: number | null
  is_open_plan: boolean
  has_geometry: boolean
  free: boolean
  my_booking_id: string | null
  desks: DeskOccupancy[]
}

export interface LevelOccupancy {
  id: string
  name: string
  ordinal: number
  rooms: RoomOccupancy[]
  desks: DeskOccupancy[]
}

export interface BuildingOccupancy {
  building_id: string
  building_name: string
  has_geometry: boolean
  start_time: string
  end_time: string
  levels: LevelOccupancy[]
}

// Admin settings (GET /admin/buildings/{id}) - "auto" follows the building default / name pattern
export type Choice = 'auto' | 'yes' | 'no'

export interface FurnitureSetting {
  id: string
  name: string
  object_type: string | null
  matches_pattern: boolean
  bookable: Choice
  is_bookable: boolean
}

export interface RoomSetting {
  id: string
  name: string
  long_name: string | null
  area: number | null
  bookable: Choice
  is_bookable: boolean
  open_plan: Choice
  is_open_plan: boolean
  furniture: FurnitureSetting[]
}

export interface LevelSetting {
  id: string
  name: string
  ordinal: number
  rooms: RoomSetting[]
  furniture: FurnitureSetting[]
}

export interface BuildingSettings {
  id: string
  name: string
  rooms_bookable_default: boolean
  desks_by_pattern: boolean
  levels: LevelSetting[]
}

/** Why a place cannot be booked (GET /spaces/by-node). */
export type SpaceRefusal = 'not_released' | 'not_desk' | 'open_plan' | 'whole_room' | 'removed'

/** A room or desk found by its graph node - what the node viewer shows. */
export interface SpaceAtNode {
  kind: 'room' | 'desk'
  id: string
  name: string
  room_id: string | null
  room_name: string | null
  room_long_name: string | null
  level_id: string | null
  level_name: string | null
  building_id: string | null
  building_name: string | null
  bookable: boolean
  reason: SpaceRefusal | null
  /** Only with a window. */
  free: boolean | null
  my_booking_id: string | null
}
