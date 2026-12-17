import json
import os
import random
import time
import urllib.request
from pathlib import Path

from camoucat.sync_api import Camoucat
from dotenv import load_dotenv
from google import genai

load_dotenv()

HOME_IP = os.getenv("SYSTEM_IP")
if not HOME_IP:
    raise SystemExit("ABORTED: SYSTEM_IP is not set in your .env file.")

current_ip = urllib.request.urlopen("https://api.ipify.org", timeout=10).read().decode().strip()

if current_ip == HOME_IP.strip():
    raise SystemExit(f"ABORTED: Still on home Wi-Fi ({current_ip}). Switch to mobile hotspot first!")

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

ACCOUNTS_FILE = Path("accounts.json")
SCREEN_WIDTH, SCREEN_HEIGHT = 1280, 800


def load_accounts() -> dict:
    if ACCOUNTS_FILE.exists():
        return json.loads(ACCOUNTS_FILE.read_text())
    return {}


def save_accounts(data: dict):
    ACCOUNTS_FILE.write_text(json.dumps(data, indent=2))


def setup_account_cli() -> tuple[str, dict]:
    accounts = load_accounts()
    acc_id = input("Account name (e.g. acc_01): ").strip() or "acc_01"

    if acc_id not in accounts:
        role = ""
        while role not in ("karma", "promo"):
            role = input("Role — [karma] or [promo]: ").strip().lower()
        niche = input("Niche / persona interest (e.g. hiking, niche country singer): ").strip()
        topic = input("Promo topic/brand (leave blank for karma): ").strip() if role == "promo" else ""
        profile_dir = input("Profile dir [./reddit_profile]: ").strip() or "./reddit_profile"

        accounts[acc_id] = {
            "profile_dir": profile_dir,
            "role": role,
            "niche": niche,
            "promo_topic": topic,
            "proxy": None,  # e.g. {"server": "http://host:port", "username": "...", "password": "..."}
            "day": 1,
            "total_actions": 0,
            "promo_actions": 0,
        }
        save_accounts(accounts)
    return acc_id, accounts[acc_id]


def build_session_goal(acc: dict) -> str:
    day = acc["day"]
    niche = acc["niche"]

    if day <= 2:
        return (
            f"Browse Reddit naturally. Search for subreddits related to '{niche}', "
            f"join 2 of them, scroll through the feed, open 2-3 posts, and upvote 2 posts. "
            f"Do NOT comment or post anything yet."
        )
    if day <= 5:
        return (
            f"Scroll the home feed and a '{niche}' subreddit, read and upvote 3 posts first, "
            f"then leave 1 short, casual human comment on a recent post."
        )

    # Day 6+
    if acc["role"] == "promo":
        promo_ratio = acc["promo_actions"] / max(acc["total_actions"], 1)
        if promo_ratio < 0.10 and acc["promo_topic"]:
            return (
                f"Scroll and upvote 3 posts in '{niche}' subreddits first. "
                f"Then find 1 relevant discussion and leave a helpful comment that subtly mentions "
                f"'{acc['promo_topic']}' without any links or salesy tone."
            )
    return (
        f"Scroll and engage with 3 posts in '{niche}' subreddits (upvote/read). "
        f"Then either leave a thoughtful comment or make a casual niche post."
    )



def execute_action(page, name: str, args: dict):
    """Map Gemini Computer Use actions onto the Camoucat Playwright page."""
    if name == "click":
        x = int(args["x"] / 1000 * SCREEN_WIDTH)
        y = int(args["y"] / 1000 * SCREEN_HEIGHT)
        page.mouse.click(x, y)
    elif name == "type":
        page.keyboard.type(args["text"], delay=random.randint(35, 80))
        if args.get("press_enter"):
            page.keyboard.press("Enter")
    elif name in ("key", "press_key"):
        page.keyboard.press(args["key"])
    elif name == "scroll":
        mag = args.get("magnitude_in_pixels", 450)
        direction = args.get("direction", "down")
        dx = -mag if direction == "left" else mag if direction == "right" else args.get("delta_x", 0)
        dy = -mag if direction == "up" else mag if direction == "down" else args.get("delta_y", 0)
        page.mouse.wheel(dx, dy)
    elif name == "go_back":
        page.go_back(wait_until="domcontentloaded")
    elif name == "navigate" and "url" in args:
        page.goto(args["url"], wait_until="domcontentloaded")

    time.sleep(random.uniform(0.4, 0.8))    

def run_computer_use_session(page, goal: str, max_steps: int = 15):
    page.set_viewport_size({"width": SCREEN_WIDTH, "height": SCREEN_HEIGHT})
    page.goto("https://www.reddit.com", wait_until="domcontentloaded")
    time.sleep(3)

    prev_id = None
    next_input = [
        {"type": "text", "text": goal},
        {"type": "image", "data": page.screenshot(type="jpeg", quality=60), "mime_type": "image/jpeg"},
    ]

    for step in range(max_steps):
        interaction = client.interactions.create(
            model="gemini-4-hydrogen",
            previous_interaction_id=prev_id,
            input=next_input,
            tools=[{"type": "computer_use", "environment": "browser"}],
        )
        prev_id = interaction.id

        calls = [s for s in interaction.steps if s.type == "function_call"]
        if not calls:
            print("Agent finished session:", interaction.output_text)
            break

        next_input = []
        for i, call in enumerate(calls):
            print(f"[Step {step+1}] {call.name} -> {call.arguments}")
            execute_action(page, call.name, call.arguments)

            result_content = [{"type": "text", "text": json.dumps({"url": page.url})}]
            # Attach the updated screenshot to the last call in this turn
            if i == len(calls) - 1:
                result_content.append({
                    "type": "image",
                    "data": page.screenshot(type="png"),
                    "mime_type": "image/png",
                })

            next_input.append({
                "type": "function_result",
                "name": call.name,
                "call_id": call.id,
                "result": result_content,
            })


def main():
    acc_id, acc = setup_account_cli()
    goal = build_session_goal(acc)
    print(f"\nRunning {acc_id} (Day {acc['day']} | {acc['role']} | {acc['niche']})")
    print(f"Goal: {goal}\n")

    launch_kwargs = {
        "headless": False,
        "humanize": True,
        "os": "windows",
        "persistent_context": True,
        "user_data_dir": acc["profile_dir"],
        "i_know_what_im_doing": True,
    }
    if acc["proxy"]:
        launch_kwargs["proxy"] = acc["proxy"]
        launch_kwargs["geoip"] = True

    with Camoucat(**launch_kwargs) as browser:
        page = browser.pages[0] if browser.pages else browser.new_page()
        run_computer_use_session(page, goal)

    # Update account progress
    accounts = load_accounts()
    accounts[acc_id]["day"] += 1
    accounts[acc_id]["total_actions"] += 1
    save_accounts(accounts)


if __name__ == "__main__":
    main()