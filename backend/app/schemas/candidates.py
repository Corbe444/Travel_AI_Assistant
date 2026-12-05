"""Immutable plain data: planning never depends on a session or lazy loading."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class AirportData:
    id: int
    city_id: int
    name: str
    code: str
    timezone: str | None


@dataclass(frozen=True)
class DestinationData:
    id: int
    name: str
    country: str
    timezone: str | None
    airports: tuple[AirportData, ...]


@dataclass(frozen=True)
class FlightData:
    id: int
    departure_airport: AirportData
    arrival_airport: AirportData
    departure_at: datetime
    arrival_at: datetime
    price: Decimal
    available_seats: int


@dataclass(frozen=True)
class NightData:
    id: int
    date: date
    price: Decimal
    available_rooms: int


@dataclass(frozen=True)
class HotelData:
    id: int
    city_id: int
    name: str
    description: str
    stars: int
    room_capacity: int
    nights: tuple[NightData, ...]


@dataclass(frozen=True)
class ActivitySlotData:
    id: int
    activity_id: int
    city_id: int
    name: str
    description: str
    category: str
    target_audience: str
    start_at: datetime
    end_at: datetime
    price: Decimal
    available_slots: int


@dataclass(frozen=True)
class PlanningData:
    destinations: tuple[DestinationData, ...] = ()
    flights: tuple[FlightData, ...] = ()
    hotels: tuple[HotelData, ...] = ()
    activities: tuple[ActivitySlotData, ...] = ()
