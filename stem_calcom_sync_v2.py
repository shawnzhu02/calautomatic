import os
import requests
from icalendar import Calendar
from datetime import datetime, timedelta
from dotenv import load_dotenv

# ================================
# CONFIGURATION
# ================================
load_dotenv()

CALCOM_API_KEY = os.getenv("CALCOM_API_KEY")
CALCOM_SCHEDULE_IDS = [
    int(x.strip()) for x in os.getenv("CALCOM_SCHEDULE_IDS", "").split(",") if x.strip()
]

ICS_FILE = "stem_calendar.ics"
ICS_URL = os.getenv("ICS_URL")  # optional remote URL
CALCOM_API_BASE = "https://api.cal.com/v2"
CALCOM_API_VERSION = "2024-06-11"

# Day of week base availability (used for regular weekday scheduling)
# Format: HH:MM in 24-hour format
WEEKDAY_AVAILABILITY = {
    "Monday": [{"startTime": "10:00", "endTime": "12:00"}],
    "Tuesday": [{"startTime": "10:00", "endTime": "12:00"}],
    "Wednesday": [{"startTime": "10:00", "endTime": "12:00"}],
    "Thursday": [{"startTime": "10:00", "endTime": "12:00"}],
    "Friday": [{"startTime": "10:00", "endTime": "12:00"}],
    "Saturday": [],
    "Sunday": [],
}

# STEM_AVAILABILITY supports flexible time slots:
# - None: no availability
# - Single dict: {"start": "HH:MM", "end": "HH:MM"}
# - List of dicts: [{"start": "HH:MM", "end": "HH:MM"}, ...] for multiple slots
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

# Additional availability times that get ADDED to STEM days based on day of week
# These are IN ADDITION to the STEM_AVAILABILITY times above
# Example: If it's A Day on a Monday, you'll have 11:30-12:15 (A Day) + 07:30-08:00 and 15:30-17:00 (Monday extras)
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
    "Saturday": [],  # No additional times on Saturday
    "Sunday": [],  # No additional times on Sunday
}


# ================================
# HELPER FUNCTIONS
# ================================
def load_calendar():
    """Load ICS file either from local or remote URL."""
    if ICS_URL:
        print(f"🌐 Fetching calendar from {ICS_URL}")
        resp = requests.get(ICS_URL)
        resp.raise_for_status()
        return Calendar.from_ical(resp.content)
    else:
        print(f"📁 Loading local calendar: {ICS_FILE}")
        with open(ICS_FILE, "rb") as f:
            return Calendar.from_ical(f.read())


def parse_stem_days(calendar_obj):
    """Return dict of {date: STEM_letter} from ICS."""
    print("📅 Parsing STEM Days...")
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
    
    print(f"✅ Found {len(day_map)} STEM days")
    return day_map


def get_schedule(schedule_id):
    """Fetch current schedule from Cal.com API v2."""
    url = f"{CALCOM_API_BASE}/schedules/{schedule_id}"
    headers = {
        "Authorization": f"Bearer {CALCOM_API_KEY}",
        "cal-api-version": CALCOM_API_VERSION,
    }
    
    response = requests.get(url, headers=headers)
    
    if response.status_code == 200:
        return response.json()["data"]
    else:
        print(f"❌ Error fetching schedule {schedule_id}: {response.status_code}")
        print(f"   Response: {response.text}")
        return None


def build_weekday_availability():
    """Build the base availability array for regular weekdays."""
    # Group consecutive days with same availability
    availability = []
    
    for day, slots in WEEKDAY_AVAILABILITY.items():
        for slot in slots:
            # Check if we can append to existing entry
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
    """
    Build overrides array for STEM days.
    Returns list of override objects with date-specific availability.
    
    For each STEM day, this will include:
    1. The STEM-specific time(s) (supports multiple time slots per day)
    2. Additional day-of-week specific times (e.g., Monday = 07:30-08:00)
    """
    today = datetime.today().date()
    end_date = today + timedelta(days=days_ahead)
    overrides = []
    
    for date_str, day_letter in sorted(stem_days.items()):
        date_obj = datetime.fromisoformat(date_str).date()
        
        # Only process dates within the lookahead window
        if today <= date_obj <= end_date:
            match_key = next((k for k in STEM_AVAILABILITY if k in day_letter), None)
            if match_key:
                settings = STEM_AVAILABILITY[match_key]
                
                # Get the day of week (Monday, Tuesday, etc.)
                day_of_week = date_obj.strftime("%A")
                
                if settings:  # Has STEM availability
                    # Handle both single dict and list of dicts
                    time_slots = settings if isinstance(settings, list) else [settings]
                    
                    # Add all STEM-specific time slots
                    for time_slot in time_slots:
                        overrides.append({
                            "date": date_str,
                            "startTime": time_slot["start"],
                            "endTime": time_slot["end"]
                        })
                        print(f"   📌 Override for {date_str} ({day_letter}, {day_of_week}): {time_slot['start']}-{time_slot['end']}")
                    
                    # Add additional day-of-week specific time slots
                    if day_of_week in STEM_DAY_ADDITIONAL_TIMES:
                        additional_times = STEM_DAY_ADDITIONAL_TIMES[day_of_week]
                        for time_slot in additional_times:
                            overrides.append({
                                "date": date_str,
                                "startTime": time_slot["startTime"],
                                "endTime": time_slot["endTime"]
                            })
                            print(f"      ➕ Additional time: {time_slot['startTime']}-{time_slot['endTime']}")
                    
                else:  # No availability (None)
                    # Even if STEM day has no availability, check if there are day-of-week times
                    if day_of_week in STEM_DAY_ADDITIONAL_TIMES:
                        additional_times = STEM_DAY_ADDITIONAL_TIMES[day_of_week]
                        if additional_times:
                            # Add only the day-of-week times (no STEM time)
                            for time_slot in additional_times:
                                overrides.append({
                                    "date": date_str,
                                    "startTime": time_slot["startTime"],
                                    "endTime": time_slot["endTime"]
                                })
                            print(f"   📌 Override for {date_str} ({day_letter}, {day_of_week}): Day-of-week times only")
                            for time_slot in additional_times:
                                print(f"      ➕ {time_slot['startTime']}-{time_slot['endTime']}")
                        else:
                            print(f"   ⛔ Marking {date_str} ({day_letter}, {day_of_week}) as unavailable (no override)")
                    else:
                        print(f"   ⛔ Marking {date_str} ({day_letter}, {day_of_week}) as unavailable (no override)")
    
    return overrides


def update_schedule(schedule_id, stem_days, days_ahead=14):
    """
    Update an existing schedule with new availability and overrides using PATCH.
    This preserves the schedule ID and doesn't require deletion.
    """
    # Get current schedule
    current_schedule = get_schedule(schedule_id)
    if not current_schedule:
        return False
    
    # Build new availability based on weekday settings
    availability = build_weekday_availability()
    
    # Build overrides for STEM days
    overrides = build_stem_overrides(stem_days, days_ahead)
    
    # Prepare PATCH payload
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
    
    print(f"🔄 Updating schedule {schedule_id}...")
    print(f"   📊 Base availability: {len(availability)} time blocks")
    print(f"   📋 Overrides: {len(overrides)} date-specific changes")
    
    response = requests.patch(url, json=payload, headers=headers)
    
    if response.status_code in [200, 201]:
        print(f"✅ Schedule {schedule_id} updated successfully!")
        return True
    else:
        print(f"❌ Error updating schedule: {response.status_code}")
        print(f"   Response: {response.text}")
        return False


def display_schedule_preview(schedule_id, stem_days, days_ahead=14):
    """
    Display what changes will be made without actually updating.
    """
    print(f"\n{'='*60}")
    print(f"📋 PREVIEW: Changes for schedule {schedule_id}")
    print(f"{'='*60}")
    
    # Show base availability
    print("\n🗓️  BASE WEEKLY AVAILABILITY:")
    for day, slots in WEEKDAY_AVAILABILITY.items():
        for slot in slots:
            print(f"   {day}: {slot['startTime']} - {slot['endTime']}")
    
    # Show upcoming STEM overrides
    print(f"\n📅 STEM DAY OVERRIDES (next {days_ahead} days):")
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
                    # Handle both single dict and list of dicts
                    time_slots = settings if isinstance(settings, list) else [settings]
                    print(f"      • STEM time(s):")
                    for time_slot in time_slots:
                        print(f"        - {time_slot['start']} - {time_slot['end']}")
                else:
                    print(f"      • STEM time: NONE")
                
                # Show additional day-of-week times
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


# ================================
# MAIN LOGIC
# ================================
if __name__ == "__main__":
    print("🔄 Starting STEM availability sync (API v2)...")
    print(f"📍 API Base: {CALCOM_API_BASE}")
    print(f"📍 API Version: {CALCOM_API_VERSION}\n")
    
    if not CALCOM_API_KEY:
        print("❌ Error: CALCOM_API_KEY not set in environment")
        exit(1)
    
    if not CALCOM_SCHEDULE_IDS:
        print("❌ Error: CALCOM_SCHEDULE_IDS not set in environment")
        exit(1)
    
    # Load and parse calendar
    gcal = load_calendar()
    stem_days = parse_stem_days(gcal)
    
    if not stem_days:
        print("⚠️ No STEM days found in calendar")
        exit(0)
    
    # Get configuration
    PREVIEW_ONLY = os.getenv("PREVIEW_ONLY", "false").lower() == "true"
    DAYS_AHEAD = int(os.getenv("DAYS_AHEAD", "7"))
    
    for schedule_id in CALCOM_SCHEDULE_IDS:
        print(f"\n{'='*60}")
        print(f"🗓️ Processing schedule ID: {schedule_id}")
        print(f"{'='*60}")
        
        if PREVIEW_ONLY:
            print("ℹ️ Running in PREVIEW mode (no changes will be made)")
            display_schedule_preview(schedule_id, stem_days, DAYS_AHEAD)
        else:
            success = update_schedule(schedule_id, stem_days, DAYS_AHEAD)
            if success:
                print(f"✅ Schedule {schedule_id} updated successfully!")
            else:
                print(f"❌ Failed to update schedule {schedule_id}")
    
    print("\n" + "="*60)
    if PREVIEW_ONLY:
        print("✅ Preview complete!")
        print("   To apply changes, set PREVIEW_ONLY=false in your .env file")
    else:
        print("✅ Sync complete!")
    print("="*60)