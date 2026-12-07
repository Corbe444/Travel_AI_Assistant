"""Owned itinerary graphs and snapshot inserts. Caller owns the transaction."""

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.models import (
    ActivityAvailability, City, Conversation, Flight, HotelAvailability, Itinerary,
    ItineraryActivity, ItineraryFlight, ItineraryHotel,
)


def graph_options():
    return (
        joinedload(Itinerary.city).joinedload(City.country),
        selectinload(Itinerary.itinerary_flights).joinedload(ItineraryFlight.flight).joinedload(Flight.departure_airport),
        selectinload(Itinerary.itinerary_flights).joinedload(ItineraryFlight.flight).joinedload(Flight.arrival_airport),
        selectinload(Itinerary.itinerary_hotels).joinedload(ItineraryHotel.availability).joinedload(HotelAvailability.hotel),
        selectinload(Itinerary.itinerary_activities).joinedload(ItineraryActivity.availability).joinedload(ActivityAvailability.activity),
    )


class ItineraryRepository:
    def __init__(self, session):
        self.session = session

    def owned(self, user_id):
        return select(Itinerary).join(Conversation).where(
            Itinerary.user_id == user_id, Conversation.user_id == user_id)

    def get_owned(self, user_id, itinerary_id):
        return self.session.scalar(self.owned(user_id).where(Itinerary.id == itinerary_id).options(*graph_options()))

    def linked(self, user_id, conversation_id, identifiers):
        if not identifiers:
            return []
        return list(self.session.scalars(self.owned(user_id).where(
            Itinerary.conversation_id == conversation_id, Itinerary.id.in_(identifiers)).options(*graph_options())))

    def list_owned(self, user_id, limit, offset, conversation_id=None, status=None):
        query = self.owned(user_id)
        if conversation_id is not None:
            query = query.where(Itinerary.conversation_id == conversation_id)
        if status is not None:
            query = query.where(Itinerary.status == status)
        total = self.session.scalar(select(func.count()).select_from(query.subquery()))
        rows = self.session.scalars(query.options(joinedload(Itinerary.city).joinedload(City.country))
            .order_by(Itinerary.id.desc()).limit(limit).offset(offset)).all()
        return rows, total

    def supersede_proposed(self, user_id, conversation_id):
        # Called only AFTER conversation CAS. Keep a single lock order for
        # future booking code: conversation -> itinerary IDs ascending -> resources.
        rows = self.session.scalars(select(Itinerary).where(
            Itinerary.user_id == user_id, Itinerary.conversation_id == conversation_id,
            Itinerary.status == "proposed").order_by(Itinerary.id).with_for_update()).all()
        for row in rows:
            row.status = "superseded"
        self.session.flush()

    def catalog(self, proposals):
        cities = {p.destination.city_id for p in proposals}
        flights = {f.flight_id for p in proposals for f in (p.outbound_flight, p.return_flight)}
        nights = {n.availability_id for p in proposals for n in p.hotel.nights}
        activities = {d.activity.availability_id for p in proposals for d in p.days}
        def mapped(model, identifiers, *options):
            return {row.id: row for row in self.session.scalars(select(model).where(model.id.in_(identifiers)).options(*options))}
        return (mapped(City, cities, joinedload(City.country)),
            mapped(Flight, flights, joinedload(Flight.departure_airport), joinedload(Flight.arrival_airport)),
            mapped(HotelAvailability, nights, joinedload(HotelAvailability.hotel)),
            mapped(ActivityAvailability, activities, joinedload(ActivityAvailability.activity)))

    def protect_resources(self, proposals):
        # FK inserts take implicit KEY SHARE locks. Take them explicitly in the
        # booking resource order first, avoiding an opposite-order FK deadlock
        # with a booking of another conversation. This reserves no inventory.
        resources = (
            (Flight, {f.flight_id for p in proposals for f in (p.outbound_flight, p.return_flight)}),
            (HotelAvailability, {n.availability_id for p in proposals for n in p.hotel.nights}),
            (ActivityAvailability, {d.activity.availability_id for p in proposals for d in p.days}),
        )
        for model, identifiers in resources:
            self.session.scalars(select(model.id).where(model.id.in_(sorted(identifiers)))
                .order_by(model.id).with_for_update(read=True, key_share=True)).all()

    def insert(self, user_id, conversation_id, proposal):
        row = Itinerary(user_id=user_id, conversation_id=conversation_id, city_id=proposal.destination.city_id,
            start_date=proposal.start_date, end_date=proposal.end_date, travelers=proposal.travelers,
            total_price=proposal.costs.total, status="proposed")
        self.session.add(row)
        self.session.flush()
        for direction, flight in (("outbound", proposal.outbound_flight), ("return", proposal.return_flight)):
            self.session.add(ItineraryFlight(itinerary_id=row.id, flight_id=flight.flight_id,
                passengers=flight.passengers, price_snapshot=flight.price_per_passenger, direction=direction))
        for night in proposal.hotel.nights:
            self.session.add(ItineraryHotel(itinerary_id=row.id, availability_id=night.availability_id,
                rooms=night.rooms, price_snapshot=night.price_per_room))
        for day in proposal.days:
            activity = day.activity
            self.session.add(ItineraryActivity(itinerary_id=row.id, availability_id=activity.availability_id,
                participants=activity.participants, price_snapshot=activity.price_per_participant))
        self.session.flush()
        return row.id
