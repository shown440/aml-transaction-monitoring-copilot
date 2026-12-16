"""Users and KYC customer records.

Two separate concepts that beginners merge: a **user** is a bank employee
who operates this system; a **customer** is the account holder being
screened. They share no table, no id space and no lifecycle.
"""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from src.auth.constants import UserRole
from src.database import Base, TimestampColumn, TimestampMixin, uuid_pk


class User(Base, TimestampMixin):
    """A bank employee operating the system.

    Separation of duties lives in ``role``; see
    :class:`src.constants.UserRole` for why the four levels exist
    and what each may do.
    """

    __tablename__ = "users"
    __table_args__ = (
        # Case-insensitive uniqueness. Without it, "Analyst@bank.com" and
        # "analyst@bank.com" become two accounts for one person — two
        # audit identities, and a deactivation that misses one of them.
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
        Index("ix_users_role_active", "role", "is_active"),
        CheckConstraint("length(email) >= 3", name="email_min_length"),
        CheckConstraint("failed_login_count >= 0", name="failed_login_non_negative"),
    )

    id: Mapped[str] = uuid_pk()
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)

    #: Argon2id PHC string — salt and cost parameters are embedded in it,
    #: so raising the cost later does not invalidate existing passwords.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    role: Mapped[UserRole] = mapped_column(
        ENUM(
            UserRole,
            name="user_role",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=UserRole.ANALYST,
    )

    #: Deactivation, never deletion. An analyst who leaves still authored
    #: historical dispositions and filings, and a deleted user would leave
    #: those records pointing at nothing — a hole in the audit trail.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    #: True while the account holds a credential somebody else has seen —
    #: the generated password handed out at creation, or one an admin set
    #: during a reset. While it is true the session may do nothing but read
    #: its own profile, change the password, and log out. See migration
    #: ``0002`` for why that window has to be closed explicitly.
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    last_login_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    #: Mirrors the Redis throttle so a lockout survives a cache flush.
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[TimestampColumn | None] = mapped_column(nullable=True)
    password_changed_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)

    @property
    def is_locked(self) -> bool:
        from src.common.clock import utc_now

        return self.locked_until is not None and self.locked_until > utc_now()
