# daily_post_publisher.py

import requests
import logging
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the same folder as this script
load_dotenv(dotenv_path=Path(__file__).parent / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

BASE_URL = "https://linktopus-api.selected.jobs"
LOGIN_URL = f"{BASE_URL}/auth/login"
REFRESH_URL = f"{BASE_URL}/auth/refresh"
GET_POSTS_URL = f"{BASE_URL}/share-post/posts"
PUBLISH_URL = f"{BASE_URL}/share-post/publish"
PUBLISH_PAGE_URL = f"{BASE_URL}/share-post/page"
DELETE_HISTORY_URL = f"{BASE_URL}/share-post/posts/history"

TOKEN_FILE = Path(__file__).parent / ".token_cache.json"

EMAIL = os.environ.get("API_EMAIL")
PASSWORD = os.environ.get("API_PASSWORD")


def save_tokens(access_token: str, refresh_token: str):
    with open(TOKEN_FILE, "w") as f:
        json.dump({"access_token": access_token, "refresh_token": refresh_token}, f)


def load_tokens():
    if not TOKEN_FILE.exists():
        return None
    with open(TOKEN_FILE, "r") as f:
        return json.load(f)


def login() -> dict:
    logger.info("Logging in fresh (no cached token found)")
    resp = requests.post(LOGIN_URL, json={"email": EMAIL, "password": PASSWORD}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    save_tokens(data["access_token"], data["refresh_token"])
    return data


def refresh(refresh_token: str) -> dict:
    logger.info("Refreshing access token")
    resp = requests.post(REFRESH_URL, json={"refresh_token": refresh_token}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    save_tokens(data["access_token"], data.get("refresh_token", refresh_token))
    return data


def get_valid_token() -> str:
    tokens = load_tokens()

    if not tokens:
        tokens = login()
        return tokens["access_token"]

    test_resp = requests.get(
        f"{BASE_URL}/auth/profile",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        timeout=15
    )

    if test_resp.status_code == 200:
        return tokens["access_token"]

    try:
        new_tokens = refresh(tokens["refresh_token"])
        return new_tokens["access_token"]
    except Exception as e:
        logger.warning(f"Refresh failed ({e}), doing full re-login")
        tokens = login()
        return tokens["access_token"]


def get_today_uk_date() -> str:
    uk_now = datetime.now(ZoneInfo("Europe/London"))
    return uk_now.date().isoformat()


def fetch_all_posts(token: str):
    resp = requests.get(GET_POSTS_URL, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def is_pending(post: dict) -> bool:
    status = post.get("status", "PENDING")
    return status not in ("PUBLISHED", "POSTED", "SUCCESS")


def publish_account_post(post: dict, token: str):
    """Publish a post for accountType == 'Account'"""
    payload = {"post_text": post["post_text"]}
    resp = requests.post(
        PUBLISH_URL, json=payload,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30
    )
    resp.raise_for_status()
    return resp.json()


def publish_page_post(post: dict, token: str):
    """Publish a post for accountType == 'Page'"""
    payload = {"text": post["post_text"]}
    resp = requests.post(
        PUBLISH_PAGE_URL, json=payload,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30
    )
    resp.raise_for_status()
    return resp.json() if resp.text else {"status": "published"}


def publish_post(post: dict, token: str):
    """Route to the correct publish endpoint based on accountType."""
    account_type = post.get("accountType")

    if account_type == "Page":
        return publish_page_post(post, token)
    elif account_type == "Account":
        return publish_account_post(post, token)
    else:
        raise ValueError(f"Unknown accountType '{account_type}' for post_id={post.get('post_id')}")


def delete_old_posts_history(token: str):
    resp = requests.delete(
        DELETE_HISTORY_URL,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30
    )
    resp.raise_for_status()
    return resp.json() if resp.text else {"status": "deleted"}


def run():
    token = get_valid_token()

    today = get_today_uk_date()
    logger.info(f"Checking for pending posts scheduled on {today}")

    posts = fetch_all_posts(token)
    due_posts = [
        p for p in posts
        if p.get("post_date") == today and is_pending(p)
    ]

    logger.info(f"Found {len(due_posts)} due post(s) for today")

    for post in due_posts:
        post_id = post.get("post_id")
        try:
            result = publish_post(post, token)
            logger.info(f"Published post_id={post_id} (accountType={post.get('accountType')}) -> {result}")
        except Exception as e:
            logger.error(f"Failed to publish post_id={post_id}: {e}")

    try:
        cleanup_result = delete_old_posts_history(token)
        logger.info(f"Deleted old post history -> {cleanup_result}")
    except Exception as e:
        logger.error(f"Failed to delete old post history: {e}")


if __name__ == "__main__":
    run()