from enum import StrEnum

from pydantic import JsonValue
from sqlalchemy import BigInteger, Enum, ForeignKey, Identity, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class ClaimModality(StrEnum):
    required = "required"
    permitted = "permitted"
    prohibited = "prohibited"


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    fragment_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("document_fragments.id"), index=True)
    entity: Mapped[str] = mapped_column(Text)
    attribute: Mapped[str] = mapped_column(Text)
    value: Mapped[JsonValue] = mapped_column(JSONB(none_as_null=True), nullable=False)
    unit: Mapped[str | None] = mapped_column(Text)
    modality: Mapped[ClaimModality | None] = mapped_column(Enum(ClaimModality, name="claim_modality"))
    conditions: Mapped[str | None] = mapped_column(Text)
    quote: Mapped[str] = mapped_column(Text)
