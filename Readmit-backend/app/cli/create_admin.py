import argparse
from getpass import getpass

from app.core.database import ensure_all_indexes
from app.schemas.auth import UserCreateRequest
from app.services.auth_service import create_staff_account


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Securely bootstrap the initial ReadmitAI admin account."
    )
    parser.add_argument("--name", required=True, help="Staff display name")
    parser.add_argument("--email", required=True, help="Admin email address")
    args = parser.parse_args()

    password = getpass("Enter admin password (min 8 chars): ")
    confirm = getpass("Confirm admin password: ")
    if password != confirm:
        raise SystemExit("Passwords do not match.")

    ensure_all_indexes()
    payload = UserCreateRequest(
        name=args.name,
        email=args.email,
        password=password,
        role="admin",
        is_active=True,
    )
    user = create_staff_account(payload, actor_id="bootstrap_cli")
    print(f"Created admin account: id={user.id}, email={user.email_normalized}, role={user.role}")


if __name__ == "__main__":
    main()
