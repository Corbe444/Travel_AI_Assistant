"""Owned booking reads and globally ordered locks; caller owns commit/rollback."""

from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.models import (Activity, ActivityAvailability, Airport, Booking, City, Conversation,
                        Country, Flight, Hotel, HotelAvailability, Itinerary)
from app.repositories.itinerary_repository import graph_options


class BookingRepository:
    def __init__(self, session):
        self.session = session

    def owned(self, user_id):
        return select(Booking).join(Itinerary).join(Conversation).where(
            Booking.user_id == user_id, Itinerary.user_id == user_id, Conversation.user_id == user_id)

    def get_owned(self, user_id, booking_id):
        return self.session.scalar(self.owned(user_id).where(Booking.id == booking_id)
            .options(joinedload(Booking.itinerary).options(*graph_options())))

    def for_conversation(self, user_id, conversation_id):
        return self.session.scalar(self.owned(user_id).where(Itinerary.conversation_id == conversation_id))

    def lock_owned(self, user_id, booking_id):
        # Always after the conversation lock, before itinerary/resource locks.
        return self.session.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user_id)
            .with_for_update().execution_options(populate_existing=True))

    def list_owned(self, user_id, limit, offset):
        query = self.owned(user_id)
        total = self.session.scalar(select(func.count()).select_from(query.subquery()))
        rows = self.session.scalars(query.order_by(Booking.created_at.desc(), Booking.id.desc())
            .limit(limit).offset(offset).options(joinedload(Booking.itinerary)
                .joinedload(Itinerary.city).joinedload(City.country))).all()
        return rows, total

    def lock_itineraries(self, user_id, conversation_id):
        # Conversation CAS lock must precede every call here.
        return self.session.scalars(select(Itinerary).where(Itinerary.user_id == user_id,
            Itinerary.conversation_id == conversation_id).order_by(Itinerary.id).with_for_update()
            .execution_options(populate_existing=True)).all()

    def _lock(self, model, identifiers):
        return {row.id: row for row in self.session.scalars(select(model).where(model.id.in_(sorted(identifiers)))
            .order_by(model.id).with_for_update().execution_options(populate_existing=True))}

    @staticmethod
    def quantities(itinerary):
        quantities = (Counter(), Counter(), Counter())
        for item in itinerary.itinerary_flights:
            quantities[0][item.flight_id] += item.passengers
        for item in itinerary.itinerary_hotels:
            quantities[1][item.availability_id] += item.rooms
        for item in itinerary.itinerary_activities:
            quantities[2][item.availability_id] += item.participants
        return quantities

    def lock_resources(self, itinerary, original=None):
        # Global order, including metadata used for essential consistency checks:
        # Flight -> HotelAvailability -> ActivityAvailability -> Hotel -> Activity
        # -> Airport -> City -> Country. IDs ASC within each type.
        quantities = self.quantities(itinerary)
        old = self.quantities(original) if original is not None else (Counter(), Counter(), Counter())
        identifiers = [set(new) | set(previous) for new, previous in zip(quantities, old)]
        flights = self._lock(Flight, identifiers[0])
        nights = self._lock(HotelAvailability, identifiers[1])
        slots = self._lock(ActivityAvailability, identifiers[2])
        hotels = self._lock(Hotel, {row.hotel_id for row in nights.values()})
        activities = self._lock(Activity, {row.activity_id for row in slots.values()})
        airports = self._lock(Airport, {identifier for row in flights.values()
            for identifier in (row.departure_airport_id, row.arrival_airport_id)})
        cities = self._lock(City, {itinerary.city_id} | ({original.city_id} if original is not None else set()) | {row.city_id for row in
            [*hotels.values(), *activities.values(), *airports.values()]})
        self._lock(Country, {row.country_id for row in cities.values()})
        return quantities, (flights, nights, slots)

    def apply_delta(self, previous, requested, resources):
        # Release/acquire only net quantities. Shared resources are updated once.
        for old, new, rows, attribute in zip(previous, requested, resources,
                ("available_seats", "available_rooms", "available_slots")):
            for identifier in sorted(set(old) | set(new)):
                row = rows[identifier]
                setattr(row, attribute, getattr(row, attribute) + old[identifier] - new[identifier])
        self.session.flush()

    def decrement(self, quantities, resources):
        # All rows already locked and all groups checked before the first write.
        for requested, rows, attribute in zip(quantities, resources,
                ("available_seats", "available_rooms", "available_slots")):
            for identifier in sorted(requested):
                row = rows[identifier]
                setattr(row, attribute, getattr(row, attribute) - requested[identifier])
        self.session.flush()

    def insert(self, user_id, itinerary_id):
        row = Booking(user_id=user_id, itinerary_id=itinerary_id, status="confirmed")
        self.session.add(row)
        self.session.flush()
        return row
