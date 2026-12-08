from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Activity, Airport, City, Country, Hotel
from app.schemas.candidates import AirportData, DestinationData
from scripts.catalog_data import DESTINATIONS, ORIGINS

# The seed catalogue is the existing source of timezone information.
CITY_TIMEZONES = {(d.country, d.city): d.timezone for d in DESTINATIONS}
AIRPORT_TIMEZONES = {d.airport: d.timezone for d in DESTINATIONS}
AIRPORT_TIMEZONES.update({
    origin.code: next(d.timezone for d in DESTINATIONS if d.country == "IT")
    for origin in ORIGINS
})


class DestinationRepository:
    def __init__(self, session: Session):
        self.session = session

    def country_id(self, iso_code: str) -> int | None:
        return self.session.scalar(select(Country.id).where(Country.iso_code == iso_code))

    def airport_catalog(self):
        from app.schemas.conversation import AirportOption

        rows = self.session.execute(select(Airport.iata_code, Airport.name, City.name.label("city"))
            .join(City, Airport.city_id == City.id).order_by(Airport.iata_code)).all()
        return [AirportOption(code=row.iata_code, name=row.name, city=row.city) for row in rows]

    def airport(self, code: str) -> AirportData | None:
        airport = self.session.scalar(select(Airport).where(Airport.iata_code == code))
        if airport is None:
            return None
        return AirportData(airport.id, airport.city_id, airport.name,
                           airport.iata_code, AIRPORT_TIMEZONES.get(airport.iata_code))

    def destinations(self, country_id: int, iso_code: str) -> tuple[DestinationData, ...]:
        # Require catalogue resources; stock and dates are checked separately so
        # an empty calendar can be diagnosed as hotels/activities unavailable.
        cities = self.session.scalars(select(City).where(
            City.country_id == country_id,
            select(Hotel.id).where(Hotel.city_id == City.id).exists(),
            select(Activity.id).where(Activity.city_id == City.id).exists(),
        ).order_by(City.id)).all()
        if not cities:
            return ()
        airports: dict[int, list[AirportData]] = defaultdict(list)
        for airport in self.session.scalars(select(Airport).where(
            Airport.city_id.in_([city.id for city in cities]),
        ).order_by(Airport.id)):
            airports[airport.city_id].append(AirportData(
                airport.id, airport.city_id, airport.name, airport.iata_code,
                AIRPORT_TIMEZONES.get(airport.iata_code),
            ))
        return tuple(DestinationData(
            city.id, city.name, iso_code, CITY_TIMEZONES.get((iso_code, city.name)),
            tuple(airports[city.id]),
        ) for city in cities)
