"""User reads/inserts; transaction ownership stays with AuthService."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User
from app.schemas.auth import normalize_email


class UserRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_by_email(self, email: str) -> User | None:
        # Also recognize legacy ASCII case variants without changing the schema.
        return self.session.scalar(select(User).where(func.lower(User.email) == normalize_email(email)))

    def get_by_id(self, user_id: int) -> User | None:
        return self.session.get(User, user_id)

    def add(self, name: str, email: str, password_hash: str) -> User:
        user = User(name=name, email=normalize_email(email), password_hash=password_hash)
        self.session.add(user)
        self.session.flush()  # Fetches id/created_at; detects concurrent UNIQUE violations.
        return user
