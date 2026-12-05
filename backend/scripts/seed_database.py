r"""Seed the development database with fictional, reproducible travel inventory.

Run from backend using the existing root virtual environment::

    ..\.venv\Scripts\python.exe -m scripts.seed_database --seed 42 --start-date 2026-12-05

The interval is [start_date, start_date + 12 calendar months). Flight times are
synthetic schedules, not operational flights. All prices are EUR. Existing
records, including depleted inventory and changed prices, are never updated.
"""

from __future__ import annotations

import argparse
import calendar
import logging
import random
import sys
from collections.abc import Iterable, Iterator
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, insert, inspect, select, tuple_
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal
from app.models import (
    Activity, ActivityAvailability, Airport, City, Country, Flight,
    Hotel, HotelAvailability,
)
from scripts.catalog_data import (
    ACTIVITY_PROFILES, COUNTRIES, DESTINATIONS, HOTEL_PROFILES, ORIGINS,
    Destination, HotelProfile,
)

BATCH_SIZE = 1000
ROME = ZoneInfo("Europe/Rome")
UTC = timezone.utc
CENT = Decimal("0.01")
Row = dict[str, Any]
Key = tuple[Any, ...]


def end_date(start: date) -> date:
    """Twelve calendar months, clamping February 29 to February 28."""
    year = start.year + 1
    return start.replace(year=year, day=min(start.day, calendar.monthrange(year, start.month)[1]))


def days(start: date, end: date) -> Iterator[date]:
    for offset in range((end - start).days):
        yield start + timedelta(days=offset)


def rng_for(seed: int, *parts: object) -> random.Random:
    """Stable substreams independent of row IDs, batching and skipped records."""
    return random.Random(":".join(map(str, (seed, *parts))))


def money(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(CENT, rounding=ROUND_HALF_UP)


def local_datetime(day: date, hour: int, minute: int, zone: str) -> datetime:
    # All catalogue slots are daytime: no ambiguous/nonexistent DST wall times.
    return datetime.combine(day, time(hour, minute), tzinfo=ZoneInfo(zone))


def hotel_name(destination: Destination, profile: HotelProfile) -> str:
    return f"DEMO {profile.name} {destination.hotel_theme} - {destination.city}"


def activity_name(name: str) -> str:
    return f"DEMO {name}"


def ensure_records(
    session: Session, model: type[Base], rows: list[Row], key_names: tuple[str, ...],
) -> tuple[dict[Key, int], int]:
    """Resolve existing natural keys and bulk-insert only missing static rows."""
    keys = [tuple(row[name] for name in key_names) for row in rows]
    columns = [getattr(model, name) for name in key_names]
    existing: dict[Key, int] = {}
    for row in session.execute(select(model.id, *columns).where(tuple_(*columns).in_(keys))):
        key = tuple(row[1:])
        if key in existing:
            raise ValueError(f"Chiave logica duplicata nella tabella {model.__tablename__}.")
        existing[key] = row[0]
    missing = [row for row, key in zip(rows, keys) if key not in existing]
    if missing:
        for row in session.execute(insert(model).returning(model.id, *columns), missing):
            existing[tuple(row[1:])] = row[0]
    return existing, len(missing)


def seed_countries(session: Session) -> tuple[dict[str, int], int]:
    ids, count = ensure_records(
        session, Country, [{"iso_code": iso, "name": name} for iso, name in COUNTRIES],
        ("iso_code",),
    )
    return {key[0]: value for key, value in ids.items()}, count


def seed_cities(session: Session, countries: dict[str, int]) -> tuple[dict[str, int], int]:
    rows = [{"country_id": countries[d.country], "name": d.city} for d in DESTINATIONS]
    rows.extend({"country_id": countries["IT"], "name": origin.city} for origin in ORIGINS)
    ids, count = ensure_records(session, City, rows, ("country_id", "name"))
    return {key[1]: value for key, value in ids.items()}, count


def seed_airports(session: Session, cities: dict[str, int]) -> tuple[dict[str, int], int]:
    rows = [
        {"city_id": cities[d.city], "iata_code": d.airport, "name": d.airport_name}
        for d in DESTINATIONS
    ]
    rows.extend({"city_id": cities[o.city], "iata_code": o.code, "name": o.name} for o in ORIGINS)
    ids, count = ensure_records(session, Airport, rows, ("iata_code",))
    # An existing IATA code must not silently connect flights to the wrong city.
    expected = {row["iata_code"]: row["city_id"] for row in rows}
    for airport in session.scalars(select(Airport).where(Airport.iata_code.in_(expected))):
        if airport.city_id != expected[airport.iata_code]:
            raise ValueError("Aeroporto esistente associato a una città incompatibile.")
    return {key[0]: value for key, value in ids.items()}, count


def seed_hotels(session: Session, cities: dict[str, int]) -> tuple[dict[Key, int], int]:
    rows = [
        {"city_id": cities[d.city], "name": hotel_name(d, p), "stars": p.stars,
         "room_capacity": p.capacity,
         "description": f"Struttura fittizia del catalogo sintetico, zona {d.district} a {d.city}. {p.description}"}
        for d in DESTINATIONS for p in HOTEL_PROFILES
    ]
    return ensure_records(session, Hotel, rows, ("city_id", "name"))


def seed_activities(session: Session, cities: dict[str, int]) -> tuple[dict[Key, int], int]:
    rows = [
        {"city_id": cities[d.city], "name": activity_name(name),
         "description": f"Esperienza simulata a {d.city}, non un'offerta reale. {description}",
         "category": profile.category, "target_audience": profile.audience}
        for d in DESTINATIONS
        for (name, description), profile in zip(d.activities, ACTIVITY_PROFILES, strict=True)
    ]
    return ensure_records(session, Activity, rows, ("city_id", "name"))


def insert_missing(
    session: Session, model: type[Base], rows: Iterable[Row],
    existing: set[Key], key_names: tuple[str, ...],
) -> int:
    """Stream candidate rows into bounded ORM bulk INSERT batches; no UPDATE."""
    batch: list[Row] = []
    count = 0
    for row in rows:
        key = tuple(row[name] for name in key_names)
        if key in existing:
            continue
        existing.add(key)
        batch.append(row)
        if len(batch) == BATCH_SIZE:
            session.execute(insert(model), batch)
            count += len(batch)
            batch.clear()
    if batch:
        session.execute(insert(model), batch)
        count += len(batch)
    return count


def datetime_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    # Include every destination's local calendar day regardless of DB timezone.
    return (datetime.combine(start, time.min, tzinfo=UTC) - timedelta(days=1),
            datetime.combine(end, time.min, tzinfo=UTC) + timedelta(days=1))


def flight_rows(seed: int, start: date, end: date, airports: dict[str, int]) -> Iterator[Row]:
    for day in days(start, end):
        for destination_index, destination in enumerate(DESTINATIONS):
            for origin_index, origin in enumerate(ORIGINS):
                for returning in (False, True):
                    dep_code, arr_code = ((destination.airport, origin.code) if returning
                                          else (origin.code, destination.airport))
                    rng = rng_for(seed, "flight", day, dep_code, arr_code)
                    minute_of_day = (20 * 60 + origin_index * 5 + destination_index * 3
                                     if returning else 7 * 60 + 30 + destination_index * 10 + origin_index * 5)
                    departure = local_datetime(day, minute_of_day // 60, minute_of_day % 60,
                                               destination.timezone if returning else "Europe/Rome")
                    duration = destination.flight_minutes[origin_index] + rng.choice((-5, 0, 5))
                    arrival = (departure.astimezone(UTC) + timedelta(minutes=duration)).astimezone(
                        ROME if returning else ZoneInfo(destination.timezone)
                    )
                    price = money(rng.randint(4000 + duration * 8, 30000))
                    seats = rng.choices((0, 1, 2, 6, 25, 60, 120), (6, 4, 5, 10, 20, 30, 25))[0]
                    # Explicit reproducible four-day example, independent of seed.
                    if origin.code == "MXP" and destination.airport == "VCE" and (
                        (day == start and not returning) or (day == start + timedelta(days=3) and returning)
                    ):
                        price, seats = Decimal("60.00"), 40
                    yield {"departure_airport_id": airports[dep_code],
                           "arrival_airport_id": airports[arr_code], "departure_at": departure,
                           "arrival_at": arrival, "price": price, "available_seats": seats}


def seed_flights(session: Session, seed: int, start: date, end: date, airports: dict[str, int]) -> int:
    lower, upper = datetime_bounds(start, end)
    existing = {tuple(row) for row in session.execute(select(
        Flight.departure_airport_id, Flight.arrival_airport_id, Flight.departure_at,
    ).where(Flight.departure_airport_id.in_(airports.values()),
            Flight.arrival_airport_id.in_(airports.values()),
            Flight.departure_at >= lower, Flight.departure_at < upper))}
    return insert_missing(session, Flight, flight_rows(seed, start, end, airports), existing,
                          ("departure_airport_id", "arrival_airport_id", "departure_at"))


def hotel_availability_rows(
    seed: int, start: date, end: date, cities: dict[str, int], hotels: dict[Key, int],
) -> Iterator[Row]:
    for day in days(start, end):
        for destination in DESTINATIONS:
            for profile in HOTEL_PROFILES:
                rng = rng_for(seed, "hotel", day, destination.airport, profile.name)
                seasonal = 25 if day.month in (6, 7, 8, 12) else 0
                weekend = 12 if day.weekday() in (4, 5) else 0
                percent = rng.randint(85, 110) + seasonal + weekend
                price = (Decimal(profile.base_price) * percent / 100).quantize(CENT, rounding=ROUND_HALF_UP)
                rooms = rng.choices((0, 1, 2, 4, 8, 15), (8, 12, 15, 25, 25, 15))[0]
                if destination.airport == "VCE" and profile.name == "Nido" and day < start + timedelta(days=3):
                    price, rooms = Decimal("55.00"), 4
                yield {"hotel_id": hotels[(cities[destination.city], hotel_name(destination, profile))],
                       "date": day, "price_per_night": price, "available_rooms": rooms}


def seed_hotel_availability(
    session: Session, seed: int, start: date, end: date, cities: dict[str, int], hotels: dict[Key, int],
) -> int:
    existing = {tuple(row) for row in session.execute(select(HotelAvailability.hotel_id, HotelAvailability.date).where(
        HotelAvailability.hotel_id.in_(hotels.values()), HotelAvailability.date >= start,
        HotelAvailability.date < end,
    ))}
    return insert_missing(session, HotelAvailability,
                          hotel_availability_rows(seed, start, end, cities, hotels),
                          existing, ("hotel_id", "date"))


def activity_availability_rows(
    seed: int, start: date, end: date, cities: dict[str, int], activities: dict[Key, int],
) -> Iterator[Row]:
    for day in days(start, end):
        for destination in DESTINATIONS:
            for (name, _), profile in zip(destination.activities, ACTIVITY_PROFILES, strict=True):
                rng = rng_for(seed, "activity", day, destination.airport, name)
                price = money(rng.randint(profile.min_price * 100, profile.max_price * 100))
                slots = rng.choices((0, 1, 2, 4, 12, 24), (6, 8, 10, 20, 26, 30))[0]
                beginning = local_datetime(day, profile.hour, profile.minute, destination.timezone)
                ending = (beginning.astimezone(UTC) + timedelta(minutes=profile.duration)).astimezone(
                    ZoneInfo(destination.timezone)
                )
                if destination.airport == "VCE" and profile == ACTIVITY_PROFILES[7] and day < start + timedelta(days=4):
                    slots = 24
                yield {"activity_id": activities[(cities[destination.city], activity_name(name))],
                       "start_at": beginning, "end_at": ending, "price": price,
                       "available_slots": slots}


def seed_activity_availability(
    session: Session, seed: int, start: date, end: date, cities: dict[str, int], activities: dict[Key, int],
) -> int:
    lower, upper = datetime_bounds(start, end)
    existing = {tuple(row) for row in session.execute(select(ActivityAvailability.activity_id, ActivityAvailability.start_at).where(
        ActivityAvailability.activity_id.in_(activities.values()),
        ActivityAvailability.start_at >= lower, ActivityAvailability.start_at < upper,
    ))}
    return insert_missing(session, ActivityAvailability,
                          activity_availability_rows(seed, start, end, cities, activities),
                          existing, ("activity_id", "start_at"))


def example_trip(
    session: Session, start: date, cities: dict[str, int], airports: dict[str, int],
    hotels: dict[Key, int], activities: dict[Key, int],
) -> Row | None:
    """Check concrete inventory without creating itineraries or reservations."""
    finish = start + timedelta(days=3)
    destination = DESTINATIONS[0]
    outbound = session.scalar(select(Flight).where(
        Flight.departure_airport_id == airports["MXP"], Flight.arrival_airport_id == airports["VCE"],
        Flight.departure_at == local_datetime(start, 7, 30, "Europe/Rome"),
    ))
    inbound = session.scalar(select(Flight).where(
        Flight.departure_airport_id == airports["VCE"], Flight.arrival_airport_id == airports["MXP"],
        Flight.departure_at == local_datetime(finish, 20, 0, "Europe/Rome"),
    ))
    hotel_id = hotels[(cities[destination.city], hotel_name(destination, HOTEL_PROFILES[0]))]
    hotel = session.get(Hotel, hotel_id)
    nights = session.scalars(select(HotelAvailability).where(
        HotelAvailability.hotel_id == hotel_id, HotelAvailability.date >= start,
        HotelAvailability.date < finish,
    ).order_by(HotelAvailability.date)).all()
    activity_id = activities[(cities[destination.city], activity_name(destination.activities[7][0]))]
    sessions = session.scalars(select(ActivityAvailability).where(
        ActivityAvailability.activity_id == activity_id,
        ActivityAvailability.start_at.in_([
            local_datetime(day, 16, 0, destination.timezone) for day in days(start, finish + timedelta(days=1))
        ]),
    ).order_by(ActivityAvailability.start_at)).all()
    if (outbound is None or inbound is None or hotel is None or hotel.room_capacity < 2
            or min(outbound.available_seats, inbound.available_seats) < 2
            or len(nights) != 3 or any(n.available_rooms < 1 for n in nights)
            or len(sessions) != 4 or any(s.available_slots < 2 for s in sessions)):
        return None
    # Two hours at either end for airport transfers/check-in on travel days.
    if (sessions[0].start_at < outbound.arrival_at + timedelta(hours=2)
            or sessions[-1].end_at > inbound.departure_at - timedelta(hours=2)):
        return None
    flights_total = 2 * (outbound.price + inbound.price)
    hotels_total = sum((n.price_per_night for n in nights), Decimal("0.00"))
    activities_total = 2 * sum((s.price for s in sessions), Decimal("0.00"))
    total = flights_total + hotels_total + activities_total
    if total > Decimal("1000.00"):
        return None
    return {"start": start, "end": finish, "flights": flights_total, "hotels": hotels_total,
            "activities": activities_total, "total": total,
            "outbound_id": outbound.id, "return_id": inbound.id, "hotel_id": hotel_id,
            "activity_id": activity_id}


def seed_database(seed: int, start: date) -> tuple[dict[str, int], dict[str, int], Row | None]:
    end = end_date(start)
    inserted = dict.fromkeys(Base.metadata.tables, 0)
    with SessionLocal.begin() as session:
        # Serialize this seeder: flights, cities, hotels and activities have no
        # database UNIQUE constraints on their logical keys. No schema changes.
        session.execute(select(func.pg_advisory_xact_lock(734625190)))
        missing = set(Base.metadata.tables) - set(inspect(session.connection()).get_table_names())
        if missing:
            raise ValueError("Schema incompleto: applicare prima le migrazioni Alembic.")
        countries, inserted["countries"] = seed_countries(session)
        cities, inserted["cities"] = seed_cities(session, countries)
        airports, inserted["airports"] = seed_airports(session, cities)
        hotels, inserted["hotels"] = seed_hotels(session, cities)
        activities, inserted["activities"] = seed_activities(session, cities)
        inserted["flights"] = seed_flights(session, seed, start, end, airports)
        inserted["hotel_availability"] = seed_hotel_availability(session, seed, start, end, cities, hotels)
        inserted["activity_availability"] = seed_activity_availability(session, seed, start, end, cities, activities)
        example = example_trip(session, start, cities, airports, hotels, activities)
        totals = {name: session.scalar(select(func.count()).select_from(table))
                  for name, table in sorted(Base.metadata.tables.items())}
    return inserted, totals, example


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Catalogo di viaggio DEMO: dati sintetici, nessun servizio reale.")
    parser.add_argument("--seed", type=int, default=42, help="Seed riproducibile (default: 42).")
    parser.add_argument("--start-date", type=date.fromisoformat,
                        default=datetime.now(ROME).date(), metavar="YYYY-MM-DD",
                        help="Primo giorno incluso (default: oggi in Europe/Rome).")
    args = parser.parse_args(argv)
    # Do not let SQLAlchemy log bound parameters or connection diagnostics.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.CRITICAL)
    try:
        inserted, totals, example = seed_database(args.seed, args.start_date)
    except ValueError as exc:
        print(f"Seed annullato; rollback eseguito. {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Database exceptions can include connection details and SQL parameters.
        print(f"Seed annullato; rollback eseguito ({type(exc).__name__}). Dettagli riservati omessi.", file=sys.stderr)
        return 1
    print(f"DEMO: inventario sintetico, non voli o offerte reali. EUR. Seed={args.seed}.")
    print(f"Periodo: [{args.start_date}, {end_date(args.start_date)}) - {(end_date(args.start_date) - args.start_date).days} giorni.")
    print(f"{'Tabella':26} {'Inseriti':>10} {'Totali':>10}")
    for name, total in totals.items():
        print(f"{name:26} {inserted[name]:10} {total:10}")
    if example is None:
        print("Esempio MXP-VCE non disponibile: inventario/prezzi preesistenti preservati; nessun ripristino.")
    else:
        print(f"Esempio DEMO MXP-VCE {example['start']} / {example['end']}: 2 persone, 4 giorni, 3 notti, 4 attività.")
        print(f"Voli EUR {example['flights']}; hotel EUR {example['hotels']}; attività EUR {example['activities']}; totale EUR {example['total']}.")
        print(f"ID voli: {example['outbound_id']}, {example['return_id']}; hotel: {example['hotel_id']}; attività: {example['activity_id']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
