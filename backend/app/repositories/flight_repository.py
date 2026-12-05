from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import Flight
from app.schemas.candidates import AirportData, DestinationData, FlightData


class FlightRepository:
    def __init__(self, session: Session):
        self.session = session

    def candidates(
        self, origin: AirportData, destinations: tuple[DestinationData, ...],
        departure_start: datetime, departure_end: datetime, return_end: datetime,
        travelers: int, now: datetime,
    ) -> tuple[FlightData, ...]:
        airports = {a.id: a for d in destinations for a in d.airports}
        destination_ids = tuple(airports)
        airports[origin.id] = origin
        flights = self.session.scalars(select(Flight).where(
            Flight.available_seats >= travelers,
            Flight.departure_at > now,
            or_(
                and_(Flight.departure_airport_id == origin.id,
                     Flight.arrival_airport_id.in_(destination_ids),
                     Flight.departure_at >= departure_start,
                     Flight.departure_at < departure_end),
                and_(Flight.departure_airport_id.in_(destination_ids),
                     Flight.arrival_airport_id == origin.id,
                     Flight.departure_at >= departure_start,
                     Flight.departure_at < return_end),
            ),
        ).order_by(Flight.departure_at, Flight.id))
        return tuple(FlightData(
            f.id, airports[f.departure_airport_id], airports[f.arrival_airport_id],
            f.departure_at, f.arrival_at, f.price, f.available_seats,
        ) for f in flights)
