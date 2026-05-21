"""
payments.py — Stripe subscription payment router.

POST /payments/create-checkout-session  (protected via Supabase JWT)
POST /payments/webhook                  (no auth — Stripe signature verified)

Profile updates hit the Supabase PostgreSQL database directly via the
existing SQLAlchemy connection — no additional client needed.

Required env vars (add to backend/.env if missing):
  STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET,
  STRIPE_PRICE_STARTER, STRIPE_PRICE_PRO, STRIPE_PRICE_ELITE, STRIPE_PRICE_INSTITUTIONAL,
  FRONTEND_URL,
  SUPABASE_URL, SUPABASE_ANON_KEY   ← for token verification
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import httpx
import stripe
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import text

from config import settings
from database import AsyncSessionLocal

logger = logging.getLogger(__name__)

router = APIRouter()

# Initialise the Stripe library once at import time
stripe.api_key = settings.STRIPE_SECRET_KEY

# Plan name → Stripe Price ID
_PLAN_PRICE_MAP: dict[str, str] = {
    "starter":       settings.STRIPE_PRICE_STARTER,
    "pro":           settings.STRIPE_PRICE_PRO,
    "elite":         settings.STRIPE_PRICE_ELITE,
    "institutional": settings.STRIPE_PRICE_INSTITUTIONAL,
}


# ── Auth dependency ───────────────────────────────────────────────────────────

async def _get_user_id(authorization: str | None = Header(default=None)) -> str:
    """
    Verify a Supabase JWT by calling the Supabase auth API.
    Returns the authenticated user's UUID on success.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization.split(" ", 1)[1]

    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(status_code=500, detail="Supabase not configured on this server")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{settings.SUPABASE_URL}/auth/v1/user",
                headers={
                    "Authorization": f"Bearer {token}",
                    "apikey": settings.SUPABASE_ANON_KEY,
                },
            )
        if resp.status_code != 200:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        return str(resp.json()["id"])
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Token verification failed: {exc}")
        raise HTTPException(status_code=401, detail="Token verification error")


# ── Profile helpers (direct SQL via existing SQLAlchemy connection) ────────────

async def _update_profile_by_user_id(user_id: str, fields: dict) -> None:
    """UPDATE profiles … WHERE id = :user_id using raw SQL."""
    set_clause = ", ".join(f"{col} = :{col}" for col in fields)
    sql = text(f"UPDATE public.profiles SET {set_clause} WHERE id = :user_id")
    params = {**fields, "user_id": user_id}
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(sql, params)
            await session.commit()
    except Exception as exc:
        logger.error(f"Profile update (user_id={user_id}) failed: {exc}")


async def _update_profile_by_customer(customer_id: str, fields: dict) -> None:
    """UPDATE profiles … WHERE stripe_customer_id = :customer_id."""
    set_clause = ", ".join(f"{col} = :{col}" for col in fields)
    sql = text(f"UPDATE public.profiles SET {set_clause} WHERE stripe_customer_id = :customer_id")
    params = {**fields, "customer_id": customer_id}
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(sql, params)
            await session.commit()
    except Exception as exc:
        logger.error(f"Profile update (customer_id={customer_id}) failed: {exc}")


# ── Checkout session ──────────────────────────────────────────────────────────

class CheckoutRequest(BaseModel):
    plan: str    # "starter" | "pro" | "elite" | "institutional"
    user_id: str


@router.post("/create-checkout-session")
async def create_checkout_session(
    body: CheckoutRequest,
    authorization: str | None = Header(default=None),
):
    """
    Create a Stripe Checkout Session for the requested subscription plan.
    Requires a valid Supabase JWT in the Authorization header.
    Returns { checkout_url: str }.
    """
    # Verify identity
    verified_user_id = await _get_user_id(authorization)

    # Extra safety: ensure the token belongs to the user making the request
    if verified_user_id != body.user_id:
        raise HTTPException(status_code=403, detail="user_id mismatch")

    plan = body.plan.lower()
    price_id = _PLAN_PRICE_MAP.get(plan)
    if not price_id:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown plan '{plan}'. Valid: {list(_PLAN_PRICE_MAP)}",
        )

    try:
        session = stripe.checkout.Session.create(
            mode="subscription",
            payment_method_types=["card"],
            line_items=[{"price": price_id, "quantity": 1}],
            success_url=f"{settings.FRONTEND_URL}/dashboard?payment=success",
            cancel_url=f"{settings.FRONTEND_URL}/pricing?payment=cancelled",
            client_reference_id=body.user_id,
            metadata={"plan": plan, "user_id": body.user_id},
        )
    except stripe.StripeError as exc:
        logger.error(f"Stripe error creating session: {exc}")
        raise HTTPException(status_code=502, detail=str(exc))

    return {"checkout_url": session.url}


# ── Webhook ───────────────────────────────────────────────────────────────────

@router.post("/webhook")
async def stripe_webhook(request: Request):
    """
    Stripe sends signed events here.  Always returns HTTP 200 so Stripe
    does not retry — errors are logged and swallowed.
    """
    payload   = await request.body()
    sig_header = request.headers.get("stripe-signature", "")

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except stripe.errors.SignatureVerificationError as exc:
        logger.warning(f"Webhook signature invalid: {exc}")
        raise HTTPException(status_code=400, detail="Invalid signature")
    except Exception as exc:
        logger.error(f"Webhook payload error: {exc}")
        raise HTTPException(status_code=400, detail="Bad payload")

    event_type = event["type"]
    obj        = event["data"]["object"]
    logger.info(f"Stripe webhook: {event_type}")

    try:
        if event_type == "checkout.session.completed":
            user_id     = obj.get("client_reference_id")
            customer_id = obj.get("customer")
            plan        = (obj.get("metadata") or {}).get("plan", "")

            if user_id:
                await _update_profile_by_user_id(user_id, {
                    "subscription_status":  "active",
                    "subscription_plan":    plan,
                    "stripe_customer_id":   customer_id,
                    "subscription_start":   datetime.now(timezone.utc).isoformat(),
                })
                logger.info(f"Activated plan '{plan}' for user {user_id}")

        elif event_type == "customer.subscription.deleted":
            customer_id = obj.get("customer")
            if customer_id:
                await _update_profile_by_customer(customer_id, {
                    "subscription_status": "cancelled",
                })
                logger.info(f"Cancelled subscription for customer {customer_id}")

        elif event_type == "invoice.payment_failed":
            customer_id = obj.get("customer")
            if customer_id:
                await _update_profile_by_customer(customer_id, {
                    "subscription_status": "past_due",
                })
                logger.info(f"Payment failed for customer {customer_id}")

    except Exception as exc:
        # Never let an internal error cause Stripe to retry
        logger.error(f"Webhook handler error [{event_type}]: {exc}", exc_info=True)

    return {"received": True}
