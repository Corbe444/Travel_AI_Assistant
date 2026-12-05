from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from scripts.catalog_data import ACTIVITY_PROFILES

ACTIVITY_CATEGORIES = frozenset(profile.category for profile in ACTIVITY_PROFILES)


class TravelPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    country: str = Field(pattern=r"^[A-Z]{2}$")
    month: int = Field(ge=1, le=12)
    year: int = Field(ge=1, le=9998)
    departure_airport: str = Field(pattern=r"^[A-Z]{3}$")
    duration_days: int = Field(ge=2, le=14)
    travelers: int = Field(gt=0)
    total_budget: Decimal = Field(gt=0, allow_inf_nan=False, max_digits=12, decimal_places=2)
    activity_preferences: list[str] = Field(default_factory=list)

    @field_validator("country", "departure_airport", mode="before")
    @classmethod
    def normalize_codes(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("activity_preferences")
    @classmethod
    def validate_categories(cls, values: list[str]) -> list[str]:
        normalized = [value.strip().lower() for value in values]
        unknown = set(normalized) - ACTIVITY_CATEGORIES
        if unknown:
            raise ValueError(f"Categorie non presenti nel catalogo: {', '.join(sorted(unknown))}")
        return list(dict.fromkeys(normalized))
