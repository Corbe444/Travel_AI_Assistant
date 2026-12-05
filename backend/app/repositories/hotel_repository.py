from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Hotel, HotelAvailability
from app.schemas.candidates import HotelData, NightData


class HotelRepository:
    def __init__(self, session: Session):
        self.session = session

    def candidates(self, city_ids: tuple[int, ...], start: date, end: date) -> tuple[HotelData, ...]:
        nights: dict[int, list[NightData]] = defaultdict(list)
        hotels: dict[int, Hotel] = {}
        rows = self.session.execute(select(Hotel, HotelAvailability).join(
            HotelAvailability, HotelAvailability.hotel_id == Hotel.id,
        ).where(
            Hotel.city_id.in_(city_ids), HotelAvailability.date >= start,
            HotelAvailability.date < end, HotelAvailability.available_rooms > 0,
        ).order_by(Hotel.id, HotelAvailability.date))
        for hotel, availability in rows:
            hotels[hotel.id] = hotel
            nights[hotel.id].append(NightData(
                availability.id, availability.date,
                availability.price_per_night, availability.available_rooms,
            ))
        return tuple(HotelData(
            h.id, h.city_id, h.name, h.description, h.stars,
            h.room_capacity, tuple(nights[h.id]),
        ) for h in hotels.values())
