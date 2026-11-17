"""Unit tests for Apple Reminders and Weather integrations."""

import unittest
from prixy.actions.base import ActionContext
from prixy.integrations.reminders.actions import (
    CreateReminderAction,
    ListRemindersAction,
    RemindersAdapter,
)
from prixy.integrations.weather.actions import GetWeatherAction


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
