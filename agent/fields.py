"""Invoice fields and the checks shared by model and human submissions."""

import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(min_length=1, max_length=120)
    evidence_id: str = Field(min_length=1, max_length=80)


class Invoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_number: Fact
    invoice_date: Fact
    total: Fact
    currency: Fact


LABELS = {
    "invoice_number": "Invoice number",
    "invoice_date": "Invoice date",
    "total": "Total",
    "currency": "Currency",
}


def verify(invoice, lines, manual=False):
    for name, fact in invoice:
        if not manual:
            label = re.compile(re.escape(LABELS[name]) + r"\s*:", re.IGNORECASE)
            if sum(bool(label.match(line["text"])) for line in lines.values()) != 1:
                raise ValueError("Ambiguous label")
        value = fact.value
        if value != value.strip() or any(not c.isprintable() for c in value):
            raise ValueError("Invalid text")
        if name == "total" and not re.fullmatch(
            r"(?:0|[1-9][0-9]{0,11})\.[0-9]{2}", value
        ):
            raise ValueError("Expected decimal amount")
        if name == "currency" and not re.fullmatch("[A-Z]{3}", value):
            raise ValueError("Expected currency code")
        if name == "invoice_date" and date.fromisoformat(value).isoformat() != value:
            raise ValueError("Expected ISO date")
        line = lines.get(fact.evidence_id)
        if not line or not re.search(
            r"(?<![\w.,+\-])" + re.escape(value) + r"(?![\w.,\-])", line["text"]
        ):
            raise ValueError("Missing evidence")
        if not manual and (
            line["confidence"] < 90
            or not re.fullmatch(
                re.escape(LABELS[name]) + r"\s*:\s*" + re.escape(value),
                line["text"],
                re.IGNORECASE,
            )
        ):
            raise ValueError("Low confidence or ambiguous label")
    return invoice.model_dump()
