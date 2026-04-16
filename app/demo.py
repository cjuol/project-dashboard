import os

from app.models import User


def demo_username() -> str:
    return os.getenv("DEMO_USERNAME", "demo")


def is_demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "0") == "1"


def is_demo_user(user: User) -> bool:
    return is_demo_mode() and user.username == demo_username()
