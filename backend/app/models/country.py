from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CHAR, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .city import City


class Country(Base):
    __tablename__ = "countries"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    iso_code: Mapped[str] = mapped_column(CHAR(2), unique=True)

    cities: Mapped[list[City]] = relationship(
        back_populates="country", passive_deletes="all"
    )
