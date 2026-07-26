import os
import requests
from icalendar import Calendar
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

CALCOM_API_KEY = os.getenv("CALCOM_API_KEY")
CALCOM_SCHEDULE_IDS = [
    int(x.strip()) for x in os.getenv("CALCOM_SCHEDULE_IDS", "").split(",") if x.strip()
]

ICS_FILE = "stem_calendar.ics"
ICS_URL = os.getenv("ICS_URL")
CALCOM_API_BASE = "https://api.cal.com/v2"
CALCOM_API_VERSION = "2024-06-11"

#realized that I can't just base my availability off the days of the week

WEEKDAY_AVAILABILITY = {
    "Monday": [],
    "Tuesday": [],
    "Wednesday": [],
    "Thursday": [],
    "Friday": [],
    "Saturday": [],
    "Sunday": [],
}

#set what specific letter days I am available

STEM_AVAILABILITY = {
    "A Day": {"start": "11:30", "end": "12:15"},
    "B Day": None,
    "C Day": {"start": "13:30", "end": "14:30"},
    "D Day": {"start": "11:30", "end": "12:15"},
    "E Day": {"start": "11:30", "end": "12:15"},
    "F Day": {"start": "08:00", "end": "09:30"},
    "G Day": {"start": "13:30", "end": "14:30"},
    "H Day": [
        {"start": "11:30", "end": "12:15"},
        {"start": "08:00", "end": "08:45"}
    ],
    "I Day": [
        {"start": "11:30", "end": "12:15"},
        {"start": "08:00", "end": "08:45"}
    ],
    "J Day": {"start": "08:00", "end": "09:30"},
    "K Day": {"start": "13:30", "end": "14:30"},
    "L Day": [
        {"start": "11:30", "end": "12:15"},
        {"start": "08:00", "end": "08:45"}
    ],
}

#additional times where I can call before school

STEM_DAY_ADDITIONAL_TIMES = {
    "Monday": [
        {"startTime": "07:30", "endTime": "08:00"},
    ],
    "Tuesday": [
        {"startTime": "07:30", "endTime": "08:00"},
    ],
    "Wednesday": [
        {"startTime": "07:30", "endTime": "08:00"},
    ],
    "Thursday": [
        {"startTime": "07:30", "endTime": "08:00"},
    ],
    "Friday": [
        {"startTime": "07:30", "endTime": "08:00"},
    ],
    "Saturday": [],
    "Sunday": [],
}


def load_calendar():
    if ICS_URL:
        resp = requests.get(ICS_URL)
        resp.raise_for_status()
        return Calendar.from_ical(resp.content)
    else:
        with open(ICS_FILE, "rb") as f:
            return Calendar.from_ical(f.read())


def parse_stem_days(calendar_obj):
    day_map = {}
    for component in calendar_obj.walk():
        if component.name == "VEVENT":
            summary = str(component.get("summary")).strip()
            start_date = component.get("dtstart").dt

            if isinstance(start_date, datetime):
                start_date = start_date.date()

            if summary.startswith("STEM "):
                letter = summary.replace("STEM ", "").strip()
                day_map[start_date.isoformat()] = letter

    return day_map


def get_schedule(schedule_id):
    url = f"{CALCOM_API_BASE}/schedules/{schedule_id}"
    headers = {
        "Authorization": f"Bearer {CALCOM_API_KEY}",
        "cal-api-version": CALCOM_API_VERSION,
    }

    response = requests.get(url, headers=headers)

    if response.status_code == 200:
        return response.json()["data"]
    else:
        print(f"failed to fetch schedule {schedule_id}: {response.status_code}")
        print(f"   response: {response.text}")
        return None


def build_weekday_availability():
    availability = []

    for day, slots in WEEKDAY_AVAILABILITY.items():
        for slot in slots:
            added = False
            for avail in availability:
                if avail["startTime"] == slot["startTime"] and avail["endTime"] == slot["endTime"]:
                    if day not in avail["days"]:
                        avail["days"].append(day)
                        added = True
                        break

            if not added:
                availability.append({
                    "days": [day],
                    "startTime": slot["startTime"],
                    "endTime": slot["endTime"]
                })

    return availability


def build_stem_overrides(stem_days, days_ahead=7):
    today = datetime.today().date()
    end_date = today + timedelta(days=days_ahead)
    overrides = []

    for date_str, day_letter in sorted(stem_days.items()):
        date_obj = datetime.fromisoformat(date_str).date()

        if today <= date_obj <= end_date:
            match_key = next((k for k in STEM_AVAILABILITY if k in day_letter), None)
            if match_key:
                settings = STEM_AVAILABILITY[match_key]
                day_of_week = date_obj.strftime("%A")

                if settings:
                    time_slots = settings if isinstance(settings, list) else [settings]

                    for time_slot in time_slots:
                        overrides.append({
                            "date": date_str,
                            "startTime": time_slot["start"],
                            "endTime": time_slot["end"]
                        })

                    for time_slot in STEM_DAY_ADDITIONAL_TIMES.get(day_of_week, []):
                        overrides.append({
                            "date": date_str,
                            "startTime": time_slot["startTime"],
                            "endTime": time_slot["endTime"]
                        })

                else:
                    for time_slot in STEM_DAY_ADDITIONAL_TIMES.get(day_of_week, []):
                        overrides.append({
                            "date": date_str,
                            "startTime": time_slot["startTime"],
                            "endTime": time_slot["endTime"]
                        })

    return overrides

#calling the api, periodically check here in case of API errors or changes in API structure

def update_schedule(schedule_id, stem_days, days_ahead=14):
    current_schedule = get_schedule(schedule_id)
    if not current_schedule:
        return False

    availability = build_weekday_availability()
    overrides = build_stem_overrides(stem_days, days_ahead)

    url = f"{CALCOM_API_BASE}/schedules/{schedule_id}"
    headers = {
        "Authorization": f"Bearer {CALCOM_API_KEY}",
        "cal-api-version": CALCOM_API_VERSION,
        "Content-Type": "application/json",
    }

    payload = {
        "availability": availability,
        "overrides": overrides
    }

    response = requests.patch(url, json=payload, headers=headers)

    if response.status_code in [200, 201]:
        return True
    else:
        print(f"failed to update schedule: {response.status_code}")
        print(f"   response: {response.text}")
        return False


def display_schedule_preview(schedule_id, stem_days, days_ahead=14):
    print(f"\n{'='*60}")
    print(f"the changes for schedule: {schedule_id}")
    print(f"{'='*60}")

    print("\nbase weekly availability:")
    for day, slots in WEEKDAY_AVAILABILITY.items():
        for slot in slots:
            print(f"   {day}: {slot['startTime']} - {slot['endTime']}")

    print(f"\nSTEM day overrides (next {days_ahead} days):")
    today = datetime.today().date()
    end_date = today + timedelta(days=days_ahead)

    found_overrides = False
    for date_str, day_letter in sorted(stem_days.items()):
        date_obj = datetime.fromisoformat(date_str).date()

        if today <= date_obj <= end_date:
            found_overrides = True
            day_of_week = date_obj.strftime("%A")

            if day_letter in STEM_AVAILABILITY:
                settings = STEM_AVAILABILITY[day_letter]

                print(f"\n   {date_str} ({day_letter}, {day_of_week}):")

                if settings:
                    time_slots = settings if isinstance(settings, list) else [settings]
                    print(f"      • STEM time(s):")
                    for time_slot in time_slots:
                        print(f"        - {time_slot['start']} - {time_slot['end']}")
                else:
                    print(f"      • STEM time: NONE")

                if day_of_week in STEM_DAY_ADDITIONAL_TIMES:
                    additional_times = STEM_DAY_ADDITIONAL_TIMES[day_of_week]
                    if additional_times:
                        print(f"      • Additional {day_of_week} times:")
                        for time_slot in additional_times:
                            print(f"        - {time_slot['startTime']} - {time_slot['endTime']}")
                    else:
                        print(f"      • No additional times for {day_of_week}")

    if not found_overrides:
        print(f"   (No STEM days in the next {days_ahead} days)")

    print(f"{'='*60}\n")


if __name__ == "__main__":
    if not CALCOM_API_KEY:
        print("failed to initialize: CALCOM_API_KEY not set in environment")
        exit(1)

    if not CALCOM_SCHEDULE_IDS:
        print("failed to initialize: CALCOM_SCHEDULE_IDS not set in environment")
        exit(1)

    gcal = load_calendar()
    stem_days = parse_stem_days(gcal)

    if not stem_days:
        print("no STEM days found in calendar")
        exit(0)

    PREVIEW_ONLY = os.getenv("PREVIEW_ONLY", "false").lower() == "true"
    DAYS_AHEAD = int(os.getenv("DAYS_AHEAD", "7"))

    for schedule_id in CALCOM_SCHEDULE_IDS:
        if PREVIEW_ONLY:
            display_schedule_preview(schedule_id, stem_days, DAYS_AHEAD)
        else:
            success = update_schedule(schedule_id, stem_days, DAYS_AHEAD)
            if not success:
                print(f"failed to update schedule {schedule_id}")
