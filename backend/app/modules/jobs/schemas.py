"""Контракты обмена между внешними потребителями, браузером и фоновыми задачами."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Document(Input):
    job_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    role: Literal["candidate", "base", "previous", "template", "supplement"]
    name: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1f]+$")


class ContractRequest(Input):
    documents: list[Document] = Field(min_length=1)
    use_llm: bool = False

    @model_validator(mode="after")
    def check_roles(self):
        roles = [d.role for d in self.documents if d.role != "supplement"]
        if "candidate" not in roles or len(set(roles)) != len(roles):
            raise ValueError("Нужен один candidate. Повторять можно только supplement.")
        if len(set(d.job_id for d in self.documents)) != len(self.documents):
            raise ValueError("Один результат распознавания указан дважды")
        return self


class GenerationRequest(Input):
    prompt: str = Field(min_length=1, max_length=32000)


class Job(BaseModel):
    id: str
    kind: Literal["ocr", "contracts", "llm"]
    status: Literal["queued", "running", "succeeded", "failed"]
    stage: str
    created_at: str
    updated_at: str
    error: str | None


class JobList(BaseModel):
    items: list[Job]


class Page(BaseModel):
    # Поля зависят от способа чтения. Сохраняем также данные о повороте, таблицы и рамки OCR.
    model_config = ConfigDict(extra="allow")
    page: int | None
    method: Literal["docx", "text", "ocr"]
    text: str
    review: bool
    review_reasons: list[str]
    words: list[dict] | None = None
    preview: str | None = None


class OcrResult(BaseModel):
    schema_version: str
    sha256: str
    summary: dict[str, int]
    markdown: str
    pages: list[Page]
    needs_review: bool


class Quote(BaseModel):
    role: str
    document: str
    page: int | None
    clause: str
    quote: str


class Finding(Quote):
    kind: str
    level: Literal["review", "warning"]
    message: str
    suggestion: str
    reference: Quote | None = None


class ContractField(Quote):
    kind: str
    label: str
    value: str
    verified: bool


class Source(Document):
    sha256: str
    needs_review: bool


class ContractResult(BaseModel):
    summary: str
    sources: list[Source]
    clauses: list[Quote]
    findings: list[Finding]
    fields: list[ContractField]
    truncated: bool
    needs_review: bool
    warnings: list[str]
    ai_summary: str | None
    model: str | None
    markdown: str


class GenerationResult(BaseModel):
    text: str
    model: str
    markdown: str
