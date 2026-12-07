import base64
import json
import logging

import httpx
import pytest
from groq import Groq
from pydantic import SecretStr

from app.llm.vision_provider import GroqVisionProvider, VisionError, VISION_PROMPT
from app.schemas.vision import ImageSuggestions
from app.services.image_validation import normalize_image
from test_image_validation import image_bytes


def suggestions(**changes):
    return dict(description="Un giardino con sentieri.", activity_categories=["nature"],
        qualitative_preferences=["giardini tranquilli"], uncertainties=["Non sono verificabili le disponibilita."],
        travel_relevant=True) | changes


def response(payload=None, finish="stop", tool_calls=None):
    return {"id": "test-vision", "object": "chat.completion", "created": 0, "model": "qwen/qwen3.8-27b",
        "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant",
            "content": json.dumps(suggestions()) if payload is None else payload, "tool_calls": tool_calls}}]}


def provider(handler):
    sdk = Groq(api_key="placeholder-vision-key", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    return GroqVisionProvider(sdk_client=sdk, timeout_seconds=2)


def test_installed_sdk_contract_json_mode_base64_no_tools_and_lifetime(caplog):
    caplog.set_level(logging.DEBUG)
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=response())
    image = normalize_image(image_bytes())
    client = provider(handler)
    with client:
        result = client.analyze(image)
    assert result == ImageSuggestions(**suggestions()) and client._client is None
    assert len(requests) == 1
    body = json.loads(requests[0].content)
    assert body["model"] == "qwen/qwen3.8-27b" and body["response_format"] == {"type": "json_object"}
    assert body["reasoning_effort"] == "none" and body["max_completion_tokens"] == 1200
    assert "tools" not in body and "tool_choice" not in body
    assert body["messages"][0]["role"] == "system" and VISION_PROMPT in body["messages"][0]["content"]
    url = body["messages"][1]["content"][1]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,") and base64.b64decode(url.split(",")[1]) == image.data
    assert requests[0].extensions["timeout"]["read"] == 2
    assert "base64," not in caplog.text and "placeholder-vision-key" not in caplog.text and VISION_PROMPT not in caplog.text


@pytest.mark.parametrize("payload", ["not-json", "{}", json.dumps(suggestions(budget=1000)),
    json.dumps(suggestions(activity_categories=["execute_sql"])), json.dumps(suggestions(travel_relevant="true")),
    json.dumps(suggestions(qualitative_preferences=["x" * 161])), json.dumps(suggestions(description="")),
    json.dumps(suggestions(booking={"itinerary_id": 1})), json.dumps(suggestions(travel_relevant=False))])
def test_invalid_or_injected_output_is_rejected(payload):
    with provider(lambda request: httpx.Response(200, json=response(payload))) as client, pytest.raises(VisionError) as error:
        client.analyze(normalize_image(image_bytes()))
    assert error.value.code == "invalid_response"


@pytest.mark.parametrize("status,code", [(429, "rate_limit"), (404, "model_unavailable"), (403, "model_unavailable"),
    (401, "provider_error"), (500, "provider_error"), (400, "provider_error")])
def test_provider_failures_are_safe_and_not_retried(status, code, caplog):
    caplog.set_level(logging.DEBUG)
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"error": {"message": "PRIVATE_PROVIDER_RESPONSE"}})
    with provider(handler) as client, pytest.raises(VisionError) as error:
        client.analyze(normalize_image(image_bytes()))
    assert error.value.code == code and len(calls) == 1
    assert "PRIVATE_PROVIDER_RESPONSE" not in caplog.text and "base64," not in caplog.text


def test_timeout_and_absent_configuration_never_leak_details(monkeypatch):
    def timeout(request):
        raise httpx.ReadTimeout("PRIVATE_TIMEOUT", request=request)
    with provider(timeout) as client, pytest.raises(VisionError) as error:
        client.analyze(normalize_image(image_bytes()))
    assert str(error.value) == "timeout"
    monkeypatch.setattr("app.llm.vision_provider.Groq", lambda **kwargs: pytest.fail("No client without an explicit key"))
    for key in (None, SecretStr(""), SecretStr(" ")):
        with pytest.raises(VisionError) as error:
            GroqVisionProvider(key).analyze(normalize_image(image_bytes()))
        assert error.value.code == "not_configured"


def test_non_travel_output_is_valid_and_has_no_applicable_suggestions():
    payload = suggestions(travel_relevant=False, activity_categories=[], qualitative_preferences=[])
    with provider(lambda request: httpx.Response(200, json=response(json.dumps(payload)))) as client:
        assert client.analyze(normalize_image(image_bytes())).travel_relevant is False
