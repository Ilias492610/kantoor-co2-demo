import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, UUID4, field_validator, model_validator

from .db import utc_text

_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+")
Sequence = Annotated[StrictInt, Field(ge=0, le=2147483647)]
Version = Annotated[StrictInt, Field(ge=1, le=9223372036854775806)]
Threshold = Annotated[StrictInt, Field(ge=400, le=2000)]
Temperature = Annotated[StrictFloat, Field(ge=-40, le=85, allow_inf_nan=False)]
CO2 = Annotated[StrictInt, Field(ge=1, le=40000)]


def parse_utc(value: str) -> datetime:
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        raise ValueError("Een UTC-tijd in RFC3339-formaat is verplicht.")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class ApiBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Measurement(ApiBody):
    boot_id: UUID4
    sequence: Sequence
    measured_at: str | None
    sensor_status: Literal["ok", "error"]
    temp_c: Temperature | None
    co2_ppm: CO2 | None
    sensor_error: Literal["READ_FAILED", "OUT_OF_RANGE"] | None
    simulated: StrictBool

    @field_validator("measured_at")
    @classmethod
    def canonical_timestamp(cls, value):
        return utc_text(parse_utc(value)) if value is not None else None

    @model_validator(mode="after")
    def sensor_values_match_status(self):
        if self.sensor_status == "ok":
            if self.temp_c is None or self.co2_ppm is None or self.sensor_error is not None:
                raise ValueError("Geldige waarden met een lege foutcode zijn verplicht.")
        elif self.temp_c is not None or self.co2_ppm is not None or self.sensor_error is None:
            raise ValueError("Een sensorfout bevat alleen de foutcode.")
        return self


class Login(ApiBody):
    email: Annotated[str, Field(min_length=1, max_length=254)]
    password: Annotated[str, Field(min_length=1, max_length=128)]


class UserCreate(Login):
    password: Annotated[str, Field(min_length=12, max_length=128)]
    role: Literal["USER", "ADMIN"]

    @field_validator("email")
    @classmethod
    def clean_email(cls, value):
        email = value.strip().lower()
        if not _EMAIL.fullmatch(email):
            raise ValueError("Vul een geldig e-mailadres in.")
        return email


class DeviceConfigUpdate(ApiBody):
    version: Version
    co2_limit_ppm: Threshold


class DeviceAdminUpdate(ApiBody):
    enabled: StrictBool | None = None
    owner_id: UUID4 | None = None
    name: Annotated[str, Field(min_length=1, max_length=64)] | None = None

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def has_change(self):
        if not self.model_fields_set or any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Geef minstens één geldige wijziging op.")
        return self
