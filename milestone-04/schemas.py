from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

class NonBlankModel(StrictModel):
    @field_validator('query', 'book_id', check_fields=False)
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError('Tidak boleh kosong atau hanya spasi')
        return value.strip()

class SearchArgs(NonBlankModel):
    query: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=5, ge=1, le=10)

class RagArgs(NonBlankModel):
    query: str = Field(min_length=1, max_length=500)

class AvailabilityArgs(NonBlankModel):
    book_id: str = Field(min_length=1, max_length=100)

class PlanArgs(StrictModel):
    title_author: StrictBool = False
    context: StrictBool = False
    story: StrictBool = False
    filter: StrictBool = False

class Claim(StrictModel):
    text: str = Field(min_length=1, max_length=1000)
    evidence: list[str] = Field(min_length=1, max_length=10)

class Decision(StrictModel):
    action: Literal["rag_search","search_books","check_availability","plan_search","final","refuse"]
    arguments: dict = Field(default_factory=dict)
    claims: list[Claim] = Field(default_factory=list, max_length=10)
    message: str = Field(default="", max_length=500)
