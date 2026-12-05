from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Activity, ActivityAvailability
from app.schemas.candidates import ActivitySlotData


class ActivityRepository:
    def __init__(self, session: Session):
        self.session = session

    def categories(self) -> frozenset[str]:
        return frozenset(self.session.scalars(select(Activity.category).distinct()))

    def candidates(
        self, city_ids: tuple[int, ...], start: datetime, end: datetime, travelers: int,
    ) -> tuple[ActivitySlotData, ...]:
        rows = self.session.execute(select(Activity, ActivityAvailability).join(
            ActivityAvailability, ActivityAvailability.activity_id == Activity.id,
        ).where(
            Activity.city_id.in_(city_ids), ActivityAvailability.start_at >= start,
            ActivityAvailability.start_at < end,
            ActivityAvailability.available_slots >= travelers,
        ).order_by(ActivityAvailability.start_at, ActivityAvailability.id))
        return tuple(ActivitySlotData(
            slot.id, activity.id, activity.city_id, activity.name, activity.description,
            activity.category, activity.target_audience, slot.start_at, slot.end_at,
            slot.price, slot.available_slots,
        ) for activity, slot in rows)
