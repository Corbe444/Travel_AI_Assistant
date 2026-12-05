import json

import httpx

from app.services.itinerary_presenter import ItineraryPresenter
from test_groq_provider import envelope, provider
from test_itinerary_planner import plan


def test_presentation_request_contains_only_validated_offers_and_retrieved_documents():
    result = plan()
    trip = result.itineraries[0]
    activity = trip.days[0].activity
    requests = []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=envelope(json.dumps({"highlights": [{
            "proposal_index": 0, "activity_id": activity.activity_id,
        }]})))

    with provider(handler) as client:
        text, fallback = ItineraryPresenter(client).render(result)
    assert not fallback and "EUR 405.00" in text
    body = requests[0]
    content = json.loads(body["messages"][1]["content"])
    assert set(content) == {"proposals", "retrieved_activities"}
    assert content["proposals"] == [trip.model_dump(mode="json")]
    schema = body["response_format"]["json_schema"]
    assert schema["strict"] is True
    properties = schema["schema"]["$defs"]["ActivityHighlight"]["properties"]
    assert set(properties) == {"proposal_index", "activity_id"}
    assert properties["activity_id"]["enum"] == [activity.activity_id]
