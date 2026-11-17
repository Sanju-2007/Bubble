"""Unit tests for Apple Reminders and Weather integrations."""

import unittest
from unittest.mock import patch
from prixy.actions.base import ActionContext
from prixy.integrations.reminders.actions import (
    CreateReminderAction,
    ListRemindersAction,
    RemindersAdapter,
)
from prixy.integrations.weather.actions import (
    GetWeatherAction,
    fetch_weather_for_location,
)


class TestRemindersAndWeather(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.reminders_adapter = RemindersAdapter(mock_mode=True)
        self.create_reminder_action = CreateReminderAction(self.reminders_adapter)
        self.list_reminders_action = ListRemindersAction(self.reminders_adapter)
        self.weather_action = GetWeatherAction(mock_mode=True)

    async def test_create_reminder(self) -> None:
        ctx = ActionContext()
        res = await self.create_reminder_action.execute({"title": "Submit tax returns"}, ctx)
        self.assertTrue(res.success)
        self.assertIn("Submit tax returns", res.message)

        # Check in list
        list_res = await self.list_reminders_action.execute({}, ctx)
        self.assertTrue(list_res.success)
        self.assertIn("Submit tax returns", list_res.data["reminders"])

    async def test_create_reminder_with_due_date(self) -> None:
        ctx = ActionContext()
        res = await self.create_reminder_action.execute(
            {"title": "Doctor appointment", "due_date": "tomorrow at 5pm"}, ctx
        )
        self.assertTrue(res.success)
        self.assertIn("Doctor appointment", res.message)
        self.assertIn("05:00 PM", res.message)
        self.assertIsNotNone(res.data["due_date"])

    async def test_create_reminder_bare_tomorrow_and_weekday(self) -> None:
        ctx = ActionContext()
        res1 = await self.create_reminder_action.execute({"title": "Pick up dry cleaning", "due_date": "tomorrow"}, ctx)
        self.assertTrue(res1.success)
        self.assertIn("09:00 AM", res1.message)

        res2 = await self.create_reminder_action.execute({"title": "Team sync", "due_date": "on Friday at 3pm"}, ctx)
        self.assertTrue(res2.success)
        self.assertIn("03:00 PM", res2.message)

    async def test_create_reminder_with_out_of_range_time_gives_clear_error(self) -> None:
        ctx = ActionContext()
        res = await self.create_reminder_action.execute({"title": "Meeting", "due_date": "25:00"}, ctx)
        self.assertFalse(res.success)
        self.assertIn("Hours must be between 0 and 23", res.error)

        res_min = await self.create_reminder_action.execute({"title": "Meeting", "due_date": "5:99 pm"}, ctx)
        self.assertFalse(res_min.success)
        self.assertIn("Minutes must be between 0 and 59", res_min.error)

    async def test_create_reminder_with_invalid_due_date_fails(self) -> None:
        ctx = ActionContext()
        res = await self.create_reminder_action.execute(
            {"title": "Buy milk", "due_date": "invalid-time-xyz"}, ctx
        )
        self.assertFalse(res.success)
        self.assertIn("Could not parse due date", res.error)

    async def test_create_empty_reminder_fails(self) -> None:
        ctx = ActionContext()
        res = await self.create_reminder_action.execute({"title": "   "}, ctx)
        self.assertFalse(res.success)
        self.assertIn("cannot be empty", res.error)

    async def test_list_reminders_formatting(self) -> None:
        ctx = ActionContext()
        res = await self.list_reminders_action.execute({}, ctx)
        self.assertTrue(res.success)
        self.assertIn("pending reminder", res.message)

    async def test_get_weather_mock(self) -> None:
        ctx = ActionContext()
        res = await self.weather_action.execute({"location": "San Francisco"}, ctx)
        self.assertTrue(res.success)
        self.assertEqual(res.data["location"], "San Francisco")
        self.assertIn("21.5°C", res.message)

    async def test_weather_ambiguous_location_asks_clarification(self) -> None:
        ctx = ActionContext()
        res = await self.weather_action.execute({"location": "Paris"}, ctx)
        self.assertFalse(res.success)
        self.assertEqual(res.error, "Ambiguous location query")
        self.assertIn("Which one would you like the weather for?", res.message)

    async def test_weather_specified_location_succeeds(self) -> None:
        ctx = ActionContext()
        res = await self.weather_action.execute({"location": "Paris, France"}, ctx)
        self.assertTrue(res.success)
        self.assertEqual(res.data["location"], "Paris, France")

    async def test_weather_unknown_wmo_code_and_missing_temperature(self) -> None:
        geocode_payload = {
            "results": [{"name": "Tokyo", "latitude": 35.68, "longitude": 139.76, "country": "Japan"}]
        }
        unknown_code_payload = {
            "current": {
                "weather_code": 999,
                "temperature_2m": 18.2,
                "apparent_temperature": 17.5,
                "relative_humidity_2m": 60,
                "wind_speed_10m": 5.0,
            }
        }
        missing_temp_payload = {
            "current": {
                "weather_code": 0,
                "apparent_temperature": 17.5,
            }
        }

        # 1. Test unknown WMO code is truthfully preserved as "Unknown condition (code 999)"
        with patch("prixy.integrations.weather.actions._get_json", side_effect=[geocode_payload, unknown_code_payload]):
            data = await fetch_weather_for_location("Tokyo")
            self.assertEqual(data["condition"], "Unknown condition (code 999)")
            self.assertEqual(data["temperature"], 18.2)

        # 2. Test missing temperature raises ValueError and fails safely in action
        with patch("prixy.integrations.weather.actions._get_json", side_effect=[geocode_payload, missing_temp_payload]):
            with self.assertRaises(ValueError) as ctx_err:
                await fetch_weather_for_location("Tokyo")
            self.assertIn("temperature missing", str(ctx_err.exception))

        live_action = GetWeatherAction(mock_mode=False)
        ctx = ActionContext()
        with patch("prixy.integrations.weather.actions._get_json", side_effect=[geocode_payload, missing_temp_payload]):
            res = await live_action.execute({"location": "Tokyo"}, ctx)
            self.assertFalse(res.success)
            self.assertIn("temperature missing", res.error)
