"""Run against the local Compose stack with requirements-dev installed."""

import os
import time
import uuid

import httpx
from fpdf import FPDF


def invoice(total="125.00", extra=""):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(
        0,
        9,
        f"Invoice number: INV-42\nInvoice date: 2026-01-10\nTotal: {total}\nCurrency: USD\n{extra}",
    )
    return bytes(pdf.output())


if __name__ == "__main__":
    with httpx.Client(
        base_url="http://127.0.0.1:8010",
        headers={
            "Authorization": "Bearer " + os.getenv("DOCUMENT_KEY", "demo-user"),
            "X-Tenant": "acme",
            "X-Actor": "alice",
        },
        trust_env=False,
    ) as client:
        upload = client.post(
            "/documents",
            content=invoice(),
            headers={
                "Content-Type": "application/pdf",
                "Idempotency-Key": str(uuid.uuid4()),
            },
        )
        upload.raise_for_status()
        url = "/documents/" + upload.json()["id"]
        for _ in range(60):
            status = client.get(url).raise_for_status().json()
            if status["status"] in ("completed", "review", "failed"):
                break
            time.sleep(1)
        assert status["status"] == "completed", status
        result = client.get(url + "/result").raise_for_status().json()
        assert result["total"]["value"] == "125.00"
        print(result)
