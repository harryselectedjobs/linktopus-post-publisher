# lambda_function.py

import requests
import logging
import json
import os
import boto3
from datetime import datetime
from zoneinfo import ZoneInfo

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger()
logger.setLevel(logging.INFO)

BASE_URL = "http://3.110.136.237:8000"
LOGIN_URL = f"{BASE_URL}/auth/login"
REFRESH_URL = f"{BASE_URL}/auth/refresh"
GET_POSTS_URL = f"{BASE_URL}/share-post/posts"
PUBLISH_URL = f"{BASE_URL}/share-post/publish"
DELETE_HISTORY_URL = f"{BASE_URL}/share-post/posts/history"

SSM_PARAM_NAME = "/linktopus/publisher/tokens"

EMAIL = os.environ.get("API_EMAIL")
PASSWORD = os.environ.get("API_PASSWORD")

ssm = boto3.client("ssm", region_name="ap-south-1")


def save_tokens(access_token: str, refresh_token: str):
    value = json.dumps({"access_token": access_token, "refresh_token": refresh_token})
    ssm.put_parameter(
        Name=SSM_PARAM_NAME,
        Value=value,
        Type="SecureString",
        Overwrite=True
    )


def load_tokens():
    try:
        resp = ssm.get_parameter(Name=SSM_PARAM_NAME, WithDecryption=True)
        return json.loads(resp["Parameter"]["Value"])
    except ssm.exceptions.ParameterNotFound:
        return None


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


def publish_post(post: dict, token: str):
    payload = {"post_text": post["post_text"]}
    resp = requests.post(
        PUBLISH_URL, json=payload,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30
    )
    resp.raise_for_status()
    return resp.json()


def delete_old_posts_history(token: str):
    resp = requests.delete(
        DELETE_HISTORY_URL,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30
    )
    resp.raise_for_status()
    return resp.json() if resp.text else {"status": "deleted"}


def lambda_handler(event, context):
    token = get_valid_token()

    today = get_today_uk_date()
    logger.info(f"Checking for pending posts scheduled on {today}")

    posts = fetch_all_posts(token)
    due_posts = [
        p for p in posts
        if p.get("post_date") == today and is_pending(p)
    ]

    logger.info(f"Found {len(due_posts)} due post(s) for today")

    publish_results = []
    for post in due_posts:
        post_id = post.get("post_id")
        try:
            result = publish_post(post, token)
            logger.info(f"Published post_id={post_id} -> {result}")
            publish_results.append({"post_id": post_id, "status": "success"})
        except Exception as e:
            logger.error(f"Failed to publish post_id={post_id}: {e}")
            publish_results.append({"post_id": post_id, "status": "failed", "error": str(e)})

    try:
        cleanup_result = delete_old_posts_history(token)
        logger.info(f"Deleted old post history -> {cleanup_result}")
    except Exception as e:
        logger.error(f"Failed to delete old post history: {e}")
        cleanup_result = {"error": str(e)}

    return {
        "statusCode": 200,
        "body": json.dumps({
            "date_checked": today,
            "published": publish_results,
            "cleanup": cleanup_result
        })
    }

if __name__ == "__main__":
    result = lambda_handler({}, {})
    print(result)