from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.schemas.candidates import (
    ActivitySlotData, AirportData, DestinationData, FlightData, HotelData,
    NightData, PlanningData,
)
from app.schemas.preferences import TravelPreferences
from app.services.itinerary_planner import ItineraryPlanner, PlannerConfig, rank_key

UTC = timezone.utc
NOW = datetime(2026, 12, 1, tzinfo=UTC)
START = date(2026, 12, 5)


def preferences(**changes):
    values = dict(country="it", month=12, year=2026, departure_airport="mxp",
                  duration_days=4, travelers=2, total_budget=Decimal("1000.00"),
                  activity_preferences=["relax"])
    return TravelPreferences(**(values | changes))


def at(day, hour, minute=0, zone="Europe/Rome"):
    return datetime.combine(day, datetime.min.time(), ZoneInfo(zone)).replace(hour=hour, minute=minute)


def inventory(start=START, duration=4, zone="Europe/Rome"):
    origin = AirportData(1, 11, "Malpensa", "MXP", "Europe/Rome")
    airport = AirportData(2, 1, "Destinazione", "VCE" if zone == "Europe/Rome" else "ATH", zone)
    country = "IT" if zone == "Europe/Rome" else "GR"
    destination = DestinationData(1, "Venezia" if country == "IT" else "Atene", country, zone, (airport,))
    finish = start + timedelta(days=duration - 1)
    flights = (
        FlightData(1, origin, airport, at(start, 7, 30), at(start, 10, zone=zone), Decimal("60.00"), 20),
        FlightData(2, airport, origin, at(finish, 20, zone=zone), at(finish, 23), Decimal("60.00"), 20),
    )
    nights = tuple(NightData(100 + i, start + timedelta(days=i), Decimal("55.00"), 10)
                   for i in range(duration - 1))
    hotel = HotelData(1, 1, "Hotel DEMO", "Hotel per test", 3, 2, nights)
    activities = tuple(ActivitySlotData(
        1000 + i * 10 + j, j + 1, 1, f"Attività {category}", "Descrizione test", category,
        "Adulti", at(start + timedelta(days=i), 16, zone=zone),
        at(start + timedelta(days=i), 17, zone=zone), price, 20,
    ) for i in range(duration) for j, (category, price) in enumerate((
        ("culture", Decimal("20.00")), ("food", Decimal("30.00")), ("relax", Decimal("0.00")),
    )))
    return PlanningData((destination,), flights, (hotel,), activities)


def plan(data=None, prefs=None, **kwargs):
    return ItineraryPlanner().plan(prefs or preferences(), data or inventory(), now=NOW, **kwargs)


def issue(result):
    assert not result.itineraries
    return result.issues[0].code


def test_complete_trip_exact_cost_and_resource_details():
    trip = plan().itineraries[0]
    assert trip.costs.flights == Decimal("240.00")
    assert trip.costs.hotels == Decimal("165.00")
    assert trip.costs.activities == Decimal("0.00")
    assert trip.costs.total == Decimal("405.00")
    assert trip.costs.remaining_budget == Decimal("595.00")
    assert len(trip.hotel.nights) == 3 and len(trip.days) == 4
    assert trip.hotel.rooms == 1 and trip.travelers == 2
    assert trip.relevant_activity_days == 4
    assert trip.outbound_flight.flight_id == 1 and trip.return_flight.flight_id == 2
    assert all(day.activity.availability_id and day.activity.activity_id for day in trip.days)
    assert all(night.availability_id for night in trip.hotel.nights)
    assert trip.model_validate_json(trip.model_dump_json()) == trip


@pytest.mark.parametrize("field,value", [
    ("month", 0), ("month", 13), ("year", 0), ("duration_days", 1),
    ("duration_days", 15), ("travelers", 0), ("total_budget", Decimal("0")),
    ("total_budget", Decimal("NaN")), ("total_budget", Decimal("Infinity")),
    ("country", "ITA"), ("departure_airport", "MX"), ("activity_preferences", ["shopping"]),
])
def test_invalid_preferences(field, value):
    with pytest.raises(ValidationError):
        preferences(**{field: value})


def test_normalization_and_empty_preferences():
    prefs = preferences(country=" it ", departure_airport=" mxp ", activity_preferences=[])
    assert prefs.country == "IT" and prefs.departure_airport == "MXP"
    assert plan(prefs=prefs).itineraries
    assert preferences(activity_preferences=[" CULTURE ", "culture"]).activity_preferences == ["culture"]


def test_insufficient_budget_only_after_complete_inventory_is_checked():
    assert issue(plan(prefs=preferences(total_budget=Decimal("404.99")))) == "budget_insufficient"


@pytest.mark.parametrize("index", [0, 1])
def test_sold_out_flight(index):
    data = inventory()
    flights = list(data.flights)
    flights[index] = replace(flights[index], available_seats=1)
    assert issue(plan(replace(data, flights=tuple(flights)))) == "flights_unavailable"


@pytest.mark.parametrize("missing", [True, False])
def test_hotel_missing_or_unavailable_for_one_night(missing):
    data = inventory()
    hotel = data.hotels[0]
    nights = hotel.nights[1:] if missing else (replace(hotel.nights[0], available_rooms=0), *hotel.nights[1:])
    assert issue(plan(replace(data, hotels=(replace(hotel, nights=nights),)))) == "hotels_unavailable"


def test_no_daily_activity_has_enough_slots():
    data = inventory()
    activities = tuple(replace(a, available_slots=1) if a.start_at.date() == START else a
                       for a in data.activities)
    assert issue(plan(replace(data, activities=activities))) == "activities_unavailable"


@pytest.mark.parametrize("arrival_day", [True, False])
def test_activity_incompatible_with_flight_buffer(arrival_day):
    data = inventory()
    target = START if arrival_day else START + timedelta(days=3)
    hour = 11 if arrival_day else 18
    activities = tuple(replace(a, start_at=at(target, hour), end_at=at(target, hour + 1))
                       if a.start_at.date() == target else a for a in data.activities)
    assert issue(plan(replace(data, activities=activities))) == "activities_unavailable"


def test_configurable_elapsed_time_buffers():
    data = inventory()
    activities = tuple(replace(a, start_at=at(START, 11), end_at=at(START, 12))
                       if a.start_at.date() == START else a for a in data.activities)
    result = ItineraryPlanner(PlannerConfig(arrival_buffer=timedelta(hours=1))).plan(
        preferences(), replace(data, activities=activities), now=NOW,
    )
    assert result.itineraries


def test_ceiling_rooms_and_prices_for_five_people():
    trip = plan(prefs=preferences(travelers=5, total_budget=Decimal("2000.00"))).itineraries[0]
    assert trip.hotel.rooms == 3
    assert trip.costs.flights == Decimal("600.00")
    assert trip.costs.hotels == Decimal("495.00")
    assert trip.costs.total == Decimal("1095.00")
    assert all(n.rooms == 3 and n.total_price == Decimal("165.00") for n in trip.hotel.nights)


def test_rooms_must_be_available_on_every_night():
    data = inventory()
    hotel = replace(data.hotels[0], nights=tuple(replace(n, available_rooms=2) for n in data.hotels[0].nights))
    assert issue(plan(replace(data, hotels=(hotel,)), preferences(travelers=5))) == "hotels_unavailable"


def test_reserve_remaining_days_before_expensive_preferred_activity():
    data = inventory(duration=2)
    activities = tuple(replace(a, price=(Decimal("40.00") if a.category == "culture" else Decimal("0.00")))
                       if a.start_at.date() == START else replace(a, price=Decimal("30.00"))
                       for a in data.activities if a.category != "food")
    prefs = preferences(duration_days=2, travelers=1, total_budget=Decimal("225.00"),
                        activity_preferences=["culture"])
    trip = plan(replace(data, activities=activities), prefs).itineraries[0]
    assert trip.days[0].activity.category == "relax"
    assert trip.days[1].activity.category == "culture"
    assert trip.costs.total == Decimal("205.00")


def test_preferences_before_variety_and_cost():
    data = inventory()
    cheap = replace(data.hotels[0], id=2, stars=2,
                    nights=tuple(replace(n, id=n.id + 100, price=Decimal("10.00")) for n in data.hotels[0].nights))
    result = plan(replace(data, hotels=(*data.hotels, cheap)),
                  preferences(total_budget=Decimal("500.00"), activity_preferences=["culture"]))
    assert result.itineraries[0].hotel.hotel_id == 2
    assert result.itineraries[0].relevant_activity_days == 4
    assert result.itineraries[1].relevant_activity_days == 2
    assert result.itineraries == sorted(result.itineraries, key=rank_key)


def test_variety_preferred_but_repetitions_allowed():
    trip = plan(prefs=preferences(activity_preferences=[])).itineraries[0]
    assert trip.activity_variety == 3
    data = inventory()
    only_one = replace(data, activities=tuple(a for a in data.activities if a.category == "relax"))
    assert plan(only_one).itineraries[0].activity_variety == 1


def test_cost_before_hotel_quality_and_quality_breaks_equal_cost_ties():
    data = inventory()
    luxury = replace(data.hotels[0], id=2, stars=5)
    assert plan(replace(data, hotels=(*data.hotels, luxury))).itineraries[0].hotel.hotel_id == 2
    luxury = replace(luxury, nights=tuple(replace(n, price=n.price + Decimal("1.00")) for n in luxury.nights))
    assert plan(replace(data, hotels=(*data.hotels, luxury))).itineraries[0].hotel.hotel_id == 1


def test_relevance_hook_can_be_replaced():
    planner = ItineraryPlanner(relevance=lambda activity, prefs: Decimal(int(activity.category == "food")))
    trip = planner.plan(preferences(activity_preferences=[]), inventory(), now=NOW).itineraries[0]
    assert all(day.activity.category == "food" for day in trip.days)


def test_timezone_and_dst_calendar_nights():
    start = date(2027, 3, 27)
    data = inventory(start, zone="Europe/Athens")
    prefs = preferences(country="GR", year=2027, month=3)
    trip = plan(data, prefs).itineraries[0]
    assert trip.start_date == start and trip.end_date == date(2027, 3, 30)
    assert trip.days[0].activity.start_at.utcoffset() == timedelta(hours=2)
    assert trip.days[-1].activity.start_at.utcoffset() == timedelta(hours=3)
    assert len(trip.hotel.nights) == 3


def test_return_can_cross_month_and_year():
    start = date(2026, 12, 30)
    trip = plan(inventory(start)).itineraries[0]
    assert trip.end_date == date(2027, 1, 2)


def test_overnight_outbound_uses_destination_arrival_date():
    start = date(2027, 2, 1)
    data = inventory(start, zone="Europe/Athens")
    outbound = replace(data.flights[0], departure_at=at(date(2027, 1, 31), 23),
                       arrival_at=at(start, 3, zone="Europe/Athens"))
    trip = plan(replace(data, flights=(outbound, data.flights[1])),
                preferences(country="GR", year=2027, month=1)).itineraries[0]
    assert trip.start_date == start and trip.end_date == date(2027, 2, 4)
    assert trip.hotel.nights[0].date == start


def test_already_departed_flights_and_naive_now_rejected():
    data = inventory()
    assert issue(ItineraryPlanner().plan(preferences(), data, now=data.flights[0].departure_at)) == "flights_unavailable"
    with pytest.raises(ValueError, match="timezone"):
        ItineraryPlanner().plan(preferences(), data, now=datetime(2026, 12, 1))


def test_determinism_input_order_and_no_mutation():
    data, prefs = inventory(), preferences(activity_preferences=[])
    before_data, before_preferences = deepcopy(data), prefs.model_dump()
    first = plan(data, prefs)
    reordered = replace(data, flights=data.flights[::-1], activities=data.activities[::-1],
                        hotels=tuple(replace(h, nights=h.nights[::-1]) for h in data.hotels[::-1]))
    assert plan(reordered, prefs).model_dump_json() == first.model_dump_json()
    assert data == before_data and prefs.model_dump() == before_preferences


def test_top_three_and_stable_ties():
    data = inventory()
    hotels = tuple(replace(data.hotels[0], id=i) for i in range(5, 0, -1))
    result = plan(replace(data, hotels=hotels))
    assert [t.hotel.hotel_id for t in result.itineraries] == [1, 2, 3]


def test_search_limit_is_explicit_and_never_reported_as_proven_budget_failure():
    data = inventory()
    data = replace(data, hotels=(*data.hotels, replace(data.hotels[0], id=2)))
    planner = ItineraryPlanner(PlannerConfig(max_hotel_combinations=1))
    result = planner.plan(preferences(total_budget=Decimal("1.00")), data, now=NOW)
    assert issue(result) == "search_limit_reached"
    assert result.diagnostics.combination_limit_reached


def test_flight_pair_limit_and_beam_pruning_are_visible():
    data = inventory()
    extra = replace(data.flights[0], id=3, departure_at=data.flights[0].departure_at + timedelta(minutes=10))
    result = ItineraryPlanner(PlannerConfig(max_flight_pairs=1, activity_beam_width=1)).plan(
        preferences(activity_preferences=[]), replace(data, flights=(*data.flights, extra)), now=NOW,
    )
    assert result.itineraries and result.issues[0].code == "search_limit_reached"
    assert result.diagnostics.flight_pairs_considered == 1
    assert result.diagnostics.activity_search_pruned


def test_no_guessed_budget_cause_when_activities_are_missing():
    assert issue(plan(replace(inventory(), activities=()), preferences(total_budget=Decimal("1.00")))) == "activities_unavailable"


def test_missing_timezone_is_not_silently_assumed():
    data = inventory()
    assert issue(plan(replace(data, destinations=(replace(data.destinations[0], timezone=None),)))) == "timezone_unavailable"
