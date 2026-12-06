"""Konten anlegen und Rollen auflösen."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.auth.passwords import hash_password
from feldblick.db.models import Account, AccountRole, Role

ROLE_NAMES: dict[str, Role] = {
    "erfassung": Role.CONTRIBUTOR,
    "begutachtung": Role.REVIEWER,
    "projektleitung": Role.MANAGER,
    "administration": Role.ADMIN,
    "contributor": Role.CONTRIBUTOR,
    "reviewer": Role.REVIEWER,
    "manager": Role.MANAGER,
    "admin": Role.ADMIN,
}

ROLE_LABELS: dict[Role, dict[str, str]] = {
    Role.CONTRIBUTOR: {"de": "Erfassung", "en": "Data entry"},
    Role.REVIEWER: {"de": "Begutachtung", "en": "Review"},
    Role.MANAGER: {"de": "Projektleitung", "en": "Project management"},
    Role.ADMIN: {"de": "Administration", "en": "Administration"},
}

# Jede Rolle schließt die Rechte der vorigen ein.
ROLE_ORDER = [Role.CONTRIBUTOR, Role.REVIEWER, Role.MANAGER, Role.ADMIN]


def parse_role(name: str) -> Role:
    key = name.strip().lower()
    if key in ROLE_NAMES:
        return ROLE_NAMES[key]
    raise ValueError(
        "Unbekannte Rolle. Erlaubt sind erfassung, begutachtung, projektleitung und administration."
    )


def implied_roles(role: Role) -> set[Role]:
    """Die Rolle und alle Rollen mit weniger Rechten."""
    return set(ROLE_ORDER[: ROLE_ORDER.index(role) + 1])


def highest_role(roles: set[Role]) -> Role | None:
    for role in reversed(ROLE_ORDER):
        if role in roles:
            return role
    return None


def normalize_email(email: str) -> str:
    value = email.strip().lower()
    local, _, domain = value.partition("@")
    if not local or not domain or " " in value or value.count("@") != 1:
        raise ValueError("Die E-Mail-Adresse ist ungültig.")
    return value


async def roles_of(session: AsyncSession, account_id: object) -> set[Role]:
    rows = await session.scalars(
        select(AccountRole.role).where(AccountRole.account_id == account_id)
    )
    return set(rows.all())


async def set_role(session: AsyncSession, account: Account, role: Role) -> None:
    """Setzt die höchste Rolle eines Kontos. Niedrigere Rollen kommen hinzu."""
    for existing in await session.scalars(
        select(AccountRole).where(AccountRole.account_id == account.id)
    ):
        await session.delete(existing)
    await session.flush()
    for implied in sorted(implied_roles(role)):
        session.add(AccountRole(account_id=account.id, role=implied))
    await session.flush()


async def create_account(
    session: AsyncSession, email: str, display_name: str, password: str, role: Role
) -> Account:
    address = normalize_email(email)
    exists = await session.scalar(select(Account.id).where(Account.email == address))
    if exists is not None:
        raise ValueError("Ein Konto mit dieser E-Mail-Adresse besteht bereits.")
    account = Account(
        email=address,
        display_name=display_name.strip() or address,
        password_hash=hash_password(password),
    )
    session.add(account)
    await session.flush()
    await set_role(session, account, role)
    return account
