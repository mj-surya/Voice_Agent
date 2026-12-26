"""Demo workspace with SIMULATED data. Every simulated row carries is_demo=True and the UI labels it as demo.
Demo rows are excluded from admin financial figures by default. Refuses to run when DEMO_MODE is false."""
import os
import random
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password, utcnow
from app.core.tenancy import bind_admin, bind_workspace
from app.models import (Agent, CallRecord, CallSummary, Conversation, ConversationTranscript, Subscription,
                        SubscriptionPlan, User)
from app.services.auth import create_workspace
from app.services.seed import seed_reference_data

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "DemoAuralink2026")  # demo-only; DEMO_MODE is refused in production

SCRIPT = [("agent", "Namaste! Thank you for calling Sunrise Clinic. How can I help you today?"),
          ("user", "Hi, I'd like to book an appointment with a dermatologist."),
          ("agent", "Of course. We have Dr. Mehta available tomorrow at 11 AM or 4 PM. Which suits you?"),
          ("user", "4 PM works."),
          ("agent", "Done — you're booked for 4 PM tomorrow. You'll receive an SMS confirmation shortly.")]


def seed_demo(db: Session) -> str:
    bind_admin(db)
    if not settings.demo_mode:
        return "DEMO_MODE is false; refusing to create simulated data."
    seed_reference_data(db)
    if db.scalar(select(User.id).where(User.email == DEMO_EMAIL)):
        return f"Demo workspace already exists. Sign in as {DEMO_EMAIL}."
    rnd = random.Random(42)
    user = User(email=DEMO_EMAIL, full_name="Demo Owner", password_hash=hash_password(DEMO_PASSWORD), email_verified_at=utcnow())
    db.add(user)
    db.flush()
    ws = create_workspace(db, user, "Sunrise Clinic (Demo)", industry="Healthcare", timezone="Asia/Kolkata",
                          description="Demonstration workspace with simulated calls.")
    ws.is_demo = True
    ws.onboarding = {"completed_steps": ["profile", "plan"]}
    db.flush()
    bind_workspace(db, ws.id)
    plan = db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.code == "growth"))
    now = utcnow()
    db.add(Subscription(plan_id=plan.id, status="trialing", trial_ends_at=now + timedelta(days=14),
                        current_period_start=now, current_period_end=now + timedelta(days=14)))
    agents = [Agent(name="Front Desk Receptionist", purpose="Appointment booking", template_key="appointment_booking",
                    status="draft", first_message=SCRIPT[0][1], system_prompt="You are the receptionist for Sunrise Clinic."),
              Agent(name="Follow-up Caller", purpose="Feedback collection", template_key="feedback_collection",
                    status="draft", first_message="Hello! This is Sunrise Clinic calling for quick feedback.")]
    db.add_all(agents)
    db.flush()
    for day in range(30):
        for _ in range(rnd.randint(3, 14)):
            start = now - timedelta(days=day, hours=rnd.randint(0, 9), minutes=rnd.randint(0, 59))
            direction = rnd.choice(["inbound", "inbound", "outbound"])
            status = rnd.choices(["completed", "no_answer", "failed", "busy"], [78, 12, 6, 4])[0]
            dur = rnd.randint(40, 420) if status == "completed" else 0
            rec = CallRecord(direction=direction, from_number="+919800000001" if direction == "outbound" else "+919811122233",
                             to_number="+919811122233" if direction == "outbound" else "+919800000001",
                             agent_id=rnd.choice(agents).id, status=status, started_at=start,
                             answered_at=start if status == "completed" else None,
                             ended_at=start + timedelta(seconds=dur), duration_seconds=dur, is_demo=True)
            db.add(rec)
            db.flush()
            if status == "completed" and day < 7:
                conv = Conversation(call_record_id=rec.id, agent_id=rec.agent_id, status="completed", started_at=start,
                                    duration_seconds=dur, outcome=rnd.choice(["appointment_booked", "information_provided", "follow_up"]),
                                    is_demo=True)
                db.add(conv)
                db.flush()
                for i, (role, msg) in enumerate(SCRIPT):
                    db.add(ConversationTranscript(conversation_id=conv.id, seq=i, role=role, message=msg, time_in_call_secs=i * 8.0))
                db.add(CallSummary(conversation_id=conv.id, summary="Caller booked a dermatology appointment for 4 PM tomorrow.",
                                   intent="Book appointment", sentiment="positive"))
    db.commit()
    return f"Demo workspace created. Sign in as {DEMO_EMAIL} (password from DEMO_PASSWORD, default documented in README)."
