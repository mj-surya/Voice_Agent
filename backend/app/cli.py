"""Management commands:
    python -m app.cli migrate            # alembic upgrade head + reference data
    python -m app.cli create-admin       # interactive super admin creation
    python -m app.cli seed-demo          # demo workspace with clearly-flagged simulated data
"""
import getpass
import sys

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password, password_problem, utcnow
from app.models import User
from app.services.seed import seed_reference_data


def migrate() -> None:
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config("alembic.ini"), "head")
    with SessionLocal() as db:
        seed_reference_data(db)
    print("Database is up to date.")


def create_admin(email: str | None = None, name: str | None = None, password: str | None = None) -> None:
    email = (email or input("Admin email: ")).strip().lower()
    name = name or input("Full name: ").strip()
    password = password or getpass.getpass("Password: ")
    if problem := password_problem(password):
        sys.exit(problem)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user:
            user.is_super_admin = True
            print("Existing user promoted to platform administrator.")
        else:
            db.add(User(email=email, full_name=name, password_hash=hash_password(password), is_super_admin=True,
                        email_verified_at=utcnow()))
            print("Platform administrator created.")
        db.commit()


def main(argv: list[str]) -> None:
    cmd = argv[1] if len(argv) > 1 else "help"
    if cmd == "migrate":
        migrate()
    elif cmd == "create-admin":
        args = dict(a.split("=", 1) for a in argv[2:] if "=" in a)
        create_admin(args.get("--email"), args.get("--name"), args.get("--password"))
    elif cmd == "seed-demo":
        from app.services.demo import seed_demo
        with SessionLocal() as db:
            print(seed_demo(db))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
