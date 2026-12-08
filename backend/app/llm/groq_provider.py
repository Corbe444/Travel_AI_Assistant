"""Groq transport with strict JSON schema, bounded SDK retries and safe errors."""

import logging

from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq, RateLimitError
from pydantic import SecretStr, ValidationError

from app.llm.client import PreferenceProvider, PresentationProvider, ProviderError
from app.llm.prompts import extraction_messages, presentation_messages, wording_messages
from app.schemas.conversation import ConversationalWording, ExtractionContext, PreferenceExtraction
from app.schemas.semantic import ItineraryPresentation


class _NoSDKDiagnostics(logging.Filter):
    def filter(self, record):
        return False


# The SDK's debug request dump contains messages; its error diagnostics may
# contain provider bodies. Suppress these at source even if GROQ_LOG=debug.
for _logger_name in ("groq._base_client", "groq._response"):
    logging.getLogger(_logger_name).addFilter(_NoSDKDiagnostics())


class GroqProvider(PreferenceProvider, PresentationProvider):
    def __init__(
        self, api_key: SecretStr | None = None, *, model: str = "openai/gpt-oss-20b",
        timeout_seconds: float = 30.0, sdk_client: Groq | None = None,
    ):
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._client = sdk_client

    @classmethod
    def from_settings(cls, settings):
        # Explicit composition only: importing the app never constructs an LLM client.
        return cls(settings.groq_api_key, model=settings.groq_model,
                   timeout_seconds=settings.llm_timeout_seconds)

    def extract(self, message: str, context: ExtractionContext) -> PreferenceExtraction:
        return self._complete(extraction_messages(message, context), PreferenceExtraction,
                              "travel_preference_extraction")

    def word(self, message, context, questions):
        return self._complete(wording_messages(message, context, questions), ConversationalWording,
                              "conversational_wording")

    def present(self, result):
        schema = ItineraryPresentation.model_json_schema()
        activity_schema = schema["$defs"]["ActivityHighlight"]["properties"]
        activity_schema["proposal_index"]["enum"] = list(range(len(result.itineraries)))
        activity_schema["activity_id"]["enum"] = sorted({
            day.activity.activity_id for trip in result.itineraries for day in trip.days})
        return self._complete(presentation_messages(result), ItineraryPresentation,
                              "validated_itinerary_presentation", schema=schema)

    def _complete(self, messages, response_type, name, *, schema=None):
        if self._client is None:
            if self._api_key is None or not self._api_key.get_secret_value().strip():
                raise ProviderError("not_configured")
        try:
            if self._client is None:
                self._client = Groq(api_key=self._api_key.get_secret_value(),
                                    timeout=self.timeout_seconds, max_retries=2)
            response = self._client.with_options(
                timeout=self.timeout_seconds, max_retries=2,
            ).chat.completions.create(
                model=self.model,
                messages=messages,
                response_format={"type": "json_schema", "json_schema": {
                    "name": name, "strict": True,
                    "schema": schema or response_type.model_json_schema(),
                }},
                temperature=0,
                max_completion_tokens=2048,
            )
            choice = response.choices[0]
            if choice.finish_reason != "stop" or not choice.message.content:
                raise ProviderError("invalid_response")
            return response_type.model_validate_json(choice.message.content, strict=True)
        except APITimeoutError:
            raise ProviderError("timeout") from None
        except RateLimitError:
            raise ProviderError("rate_limit") from None
        except (APIConnectionError, APIStatusError):
            raise ProviderError("provider_error") from None
        except (ValidationError, ValueError, IndexError, AttributeError, TypeError):
            raise ProviderError("invalid_response") from None
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("provider_error") from None

    def close(self):
        if self._client is not None:
            self._client.close()
            self._client = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
