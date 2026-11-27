"""Creates the demo login (student@demo.com / demo123) if it doesn't exist yet."""
from database import SessionLocal, init_db
import models
from auth import hash_password

DEMO_EMAIL = "student@demo.com"
DEMO_PASSWORD = "demo123"


def seed():
    init_db()
    db = SessionLocal()
    try:
        existing = db.query(models.User).filter(models.User.email == DEMO_EMAIL).first()
        if existing:
            print(f"Demo user already exists (id={existing.id}).")
            return existing
        user = models.User(
            email=DEMO_EMAIL,
            hashed_password=hash_password(DEMO_PASSWORD),
            name="Demo Student",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        print(f"Created demo user id={user.id}: {DEMO_EMAIL} / {DEMO_PASSWORD}")
        return user
    finally:
        db.close()


if __name__ == "__main__":
    seed()
