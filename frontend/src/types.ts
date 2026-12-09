// Tvar dát, ktoré vracia backend (zodpovedá VehicleRead v backend/app/schemas/vehicle.py).
export type Vehicle = {
  id: number
  brand: string
  model: string
  license_plate: string
  stk_valid_until: string | null // posledný deň platnosti STK, napr. "2027-05-31"; null = nezadané
  created_at: string // JSON nepozná dátum, príde ako text, napr. "2026-10-14T08:30:00Z"
}

// Čo posielame pri vytváraní auta (zodpovedá VehicleCreate). id a created_at doplní backend.
export type VehicleInput = {
  brand: string
  model: string
  license_plate: string
  stk_valid_until: string | null
}

// Čísla pre dashboard z GET /vehicles/stats (zodpovedá VehicleStats).
export type VehicleStats = {
  total: number
  stk_expiring: number // STK ešte platí, ale čoskoro skončí
  stk_expired: number // STK už neplatí
}

// Filter zoznamu áut podľa stavu STK (parameter ?stk= na GET /vehicles).
export type StkFilter = 'expiring' | 'expired'

// Servisný záznam auta (zodpovedá ServiceRecordRead v backend/app/schemas/service_record.py).
export type ServiceRecord = {
  id: number
  vehicle_id: number
  description: string
  cost: string // suma príde ako text, napr. "89.90", aby sa nestratila presnosť
  service_date: string // len deň, napr. "2026-11-02"
  created_at: string
}

// Čo posielame pri pridávaní servisu (zodpovedá ServiceRecordCreate).
export type ServiceRecordInput = {
  description: string
  cost: string
  service_date: string
}

// Obsadený termín servisu z GET /bookings (zodpovedá BookingRead v backend/app/schemas/booking.py).
export type Booking = {
  id: number
  booking_date: string // len deň, napr. "2026-11-23"
  hour: number // hodina začiatku: 10 znamená termín od 10:00 do 11:00
  mine: boolean // je to moja rezervácia?
  // Kto si termín rezervoval a čo k nemu napísal, vidí len majiteľ a admin. Ostatným príde null.
  user_email: string | null
  note: string | null
}

// Čo posielame pri rezervácii termínu (zodpovedá BookingCreate).
export type BookingInput = {
  booking_date: string
  hour: number
  note: string
}

// Prihlásený používateľ z GET /auth/me (zodpovedá UserRead).
export type User = {
  id: number
  email: string
  role: 'admin' | 'driver' // rola môže byť len jeden z týchto dvoch textov
  created_at: string
}

// Odpoveď z GET /vehicles (zodpovedá VehiclePage): jedna "stránka" áut + celkový počet.
export type VehiclePage = {
  items: Vehicle[]
  total: number
  skip: number
  limit: number
}

// Čo posielame do skybowu (SharePoint) pri rezervácii servisu. Názvy kľúčov musia sedieť
// s tými, ktoré číta Triggered Action „API - nova rezervacia“ ([[@Variables.data]].meno atď.).
export type SkybowReservationInput = {
  meno: string
  email: string
  telefon: string
  typServisu: string
  termin: string // dátum a čas začiatku, napr. "2026-12-15T09:00:00"
  spz: string
  popis: string
}

// Čo posielame do skybowu pri registrácii: skybow podľa e-mailu založí zákazníka a pošle uvítací mail.
export type SkybowCustomerInput = {
  meno: string
  email: string
  telefon: string
}
