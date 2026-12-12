from app.db import LeaveBalance, SessionLocal, User, init_db
from app.security import hash_password

DEMO_USERS = [
    {
        "username": "alice",
        "password": "alice-demo-password",
        "role": "employee",
        "full_name": "Alice Patel",
        "balances": {"casual": 12, "sick": 10, "annual": 15},
    },
    {
        "username": "bob",
        "password": "bob-demo-password",
        "role": "manager",
        "full_name": "Bob Chen",
        "balances": {"casual": 12, "sick": 10, "annual": 15},
    },
]


def seed() -> None:
    """Create one employee and one manager demo account with initial leave balances."""
    init_db()
    with SessionLocal() as db:
        for entry in DEMO_USERS:
            user = db.query(User).filter(User.username == entry["username"]).first()
            if user is None:
                user = User(
                    username=entry["username"],
                    password_hash=hash_password(entry["password"]),
                    role=entry["role"],
                    full_name=entry["full_name"],
                )
                db.add(user)
                db.flush()

            for leave_type, days in entry["balances"].items():
                bal = (
                    db.query(LeaveBalance)
                    .filter(
                        LeaveBalance.user_id == user.id,
                        LeaveBalance.leave_type == leave_type,
                    )
                    .first()
                )
                if bal is None:
                    db.add(
                        LeaveBalance(
                            user_id=user.id,
                            leave_type=leave_type,
                            balance_days=days,
                        )
                    )
        db.commit()

        users = db.query(User).order_by(User.id).all()
        print("Seeded users:", [(u.username, u.role) for u in users])


if __name__ == "__main__":
    seed()
