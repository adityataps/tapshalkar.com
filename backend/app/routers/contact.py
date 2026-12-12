import asyncio
import resend
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr

from app.config import settings
from app.resilience.requests import admit, rejected
from app.resilience.coordinator import Rejected

router = APIRouter()
resend.api_key = settings.resend_api_key  # set once at import time


class ContactRequest(BaseModel):
    name: str
    email: EmailStr
    message: str


@router.post("/contact")
async def contact(request: Request, body: ContactRequest):
    try:
        await admit(request, "contact")
    except Rejected as error:
        return rejected(error)
    try:
        await asyncio.to_thread(
            resend.Emails.send,
            {
                "from": "site@tapshalkar.com",
                "to": "aditya@tapshalkar.com",
                "subject": f"Portfolio contact from {body.name}",
                "text": f"From: {body.name} <{body.email}>\n\n{body.message}",
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Failed to send message") from exc
    return {"ok": True}
