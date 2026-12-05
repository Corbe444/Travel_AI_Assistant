"""LLM highlight selection plus concise, entirely verified backend wording."""

from app.schemas.semantic import ItineraryPresentation


class ItineraryPresenter:
    def __init__(self, provider):
        self.provider = provider

    def render(self, result):
        if not result.itineraries:
            return None, False
        try:
            # Give a defensive copy: providers cannot mutate official proposals.
            raw = self.provider.present(result.model_copy(deep=True))
            presentation = ItineraryPresentation.model_validate_json(raw.model_dump_json(), strict=True)
            if sorted(item.proposal_index for item in presentation.highlights) != list(range(len(result.itineraries))):
                raise ValueError("Invalid coverage")
            highlights = {}
            for item in sorted(presentation.highlights, key=lambda value: value.proposal_index):
                trip = result.itineraries[item.proposal_index]
                allowed = {day.activity.activity_id: day.activity for day in trip.days}
                if item.activity_id not in allowed:
                    raise ValueError("Ungrounded activity")
                highlights[item.proposal_index] = item.activity_id
            return self.summary(result, highlights), False
        except Exception:
            return self.summary(result), True

    @staticmethod
    def summary(result, highlights=None):
        """No free-form provider content is rendered, including on fallback."""
        highlights = highlights or {}
        lines, seen_sets, seen_activities = [], {}, set()
        for index, trip in enumerate(result.itineraries):
            activities = {day.activity.activity_id: day.activity for day in trip.days}
            signature = frozenset(activities)
            count = len(activities)
            variety = f"{count} attivita distinte" if count != 1 else "una sola attivita"
            text = (f"{index + 1}. {trip.destination.name}, {trip.start_date.isoformat()} - "
                    f"{trip.end_date.isoformat()}: EUR {trip.costs.total:.2f}. "
                    f"Soggiorno presso {trip.hotel.name} ({trip.hotel.stars} stelle), con {variety}.")
            if signature in seen_sets:
                text += f" Stesso insieme di attivita della proposta {seen_sets[signature]}."
            elif activities:
                novel = [key for key in activities if key not in seen_activities]
                preferred = highlights.get(index)
                chosen = preferred if preferred in novel else next(iter(novel or activities))
                text += f" In evidenza: {activities[chosen].name}."
            seen_sets.setdefault(signature, index + 1)
            seen_activities.update(activities)
            lines.append(text)
        return "\n".join(lines)
