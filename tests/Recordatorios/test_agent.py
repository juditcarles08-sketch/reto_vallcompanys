import copy
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from Recordatorios.ReminderAgent import ReminderAgent


def reminder_data(
    text="Reunión",
    date="31-12-2999",
    time="15:00",
    tone="tono1",
    reminder_id="",
):
    return {
        "ReminderId": reminder_id,
        "Texto": text,
        "Fecha": date,
        "Hora": time,
        "Tono": tone,
    }


def llm_response(state, reminder):
    return {
        "ModelName": "Recordatorios",
        "ModelParms": {
            "Estado": state,
            "Validado": "Si",
            "Reminder": copy.deepcopy(reminder),
        },
        "Message_text": "",
        "Message_voice": "",
    }


def confirmed_state(reminder, validated="Si"):
    return {
        "ModelName": "Recordatorios",
        "ModelParms": {
            "Estado": "REM_CONFIRM",
            "Validado": validated,
            "Reminder": copy.deepcopy(reminder),
        },
        "Message_text": "Resumen del recordatorio. ¿Lo creo?",
        "Message_voice": "¿Lo creo?",
    }


class FakeReminderBrain:
    def __init__(self):
        self.create_calls = []
        self.cancel_calls = []
        self.list_calls = []
        self.reminders = []
        self.create_error = None
        self.create_result = {
            "reminder": {
                "reminder_id": "rem-123",
                "text": "Reunión",
                "scheduled_at": "2999-12-31T15:00:00",
                "status": "active",
                "tone": "tono1",
            }
        }
        self.cancel_result = {"updated": True}

    def api(self):
        return {
            "create_reminder": self.create_reminder,
            "list_reminders": self.list_reminders,
            "cancel_reminder": self.cancel_reminder,
        }

    def create_reminder(self, **payload):
        self.create_calls.append(copy.deepcopy(payload))
        if self.create_error:
            raise self.create_error
        return copy.deepcopy(self.create_result)

    def list_reminders(self, **params):
        self.list_calls.append(copy.deepcopy(params))
        return {"count": len(self.reminders), "reminders": copy.deepcopy(self.reminders)}

    def cancel_reminder(self, reminder_id):
        self.cancel_calls.append(reminder_id)
        return copy.deepcopy(self.cancel_result)


class ReminderValidationTests(unittest.TestCase):
    def setUp(self):
        self.brain = FakeReminderBrain()
        self.agent = ReminderAgent({"user_text": ""}, self.brain.api())

    def test_accepts_supported_date_formats_and_normalizes_schedule(self):
        for date in ("31-12-2999", "2999-12-31", "31/12/2999"):
            with self.subTest(date=date):
                result = self.agent.validateReminder(
                    reminder_data(date=date, time="15:30")
                )
                self.assertTrue(result["valid"], result)
                self.assertEqual(result["scheduled_at"], "2999-12-31 15:30")

    def test_rejects_impossible_dates_and_times(self):
        for date, time in (
            ("31-02-2999", "15:00"),
            ("2999-13-01", "15:00"),
            ("31-12-2999", "24:00"),
            ("31-12-2999", "15:99"),
        ):
            with self.subTest(date=date, time=time):
                result = self.agent.validateReminder(
                    reminder_data(date=date, time=time)
                )
                self.assertFalse(result["valid"])

    def test_rejects_missing_date_or_time_and_dates_in_the_past(self):
        for data in (
            reminder_data(date=""),
            reminder_data(time=""),
            reminder_data(date="01-01-2000"),
        ):
            with self.subTest(data=data):
                result = self.agent.validateReminder(data)
                self.assertFalse(result["valid"])
                self.assertTrue(result["message"])

    def test_empty_text_is_valid_for_an_alarm(self):
        result = self.agent.validateReminder(reminder_data(text=""))

        self.assertTrue(result["valid"], result)

    def test_uses_only_allowed_tones_and_defaults_invalid_tone(self):
        for tone in ("tono1", "tono2", "tono3"):
            with self.subTest(tone=tone):
                data = reminder_data(tone=tone)
                result = self.agent.validateReminder(data)
                self.assertTrue(result["valid"], result)
                self.assertEqual(data["Tono"], tone)

        data = reminder_data(tone="tono-desconocido")
        result = self.agent.validateReminder(data)
        self.assertTrue(result["valid"], result)
        self.assertEqual(data["Tono"], "tono1")

        data = reminder_data(tone="")
        result = self.agent.validateReminder(data)
        self.assertTrue(result["valid"], result)
        self.assertEqual(data["Tono"], "tono1")


class ReminderConversationTests(unittest.TestCase):
    def setUp(self):
        self.brain = FakeReminderBrain()

    def make_agent(self, text="", previous=None):
        payload = {"user_text": text}
        if previous is not None:
            payload["previous_state"] = copy.deepcopy(previous)
        return ReminderAgent(payload, self.brain.api())

    def test_valid_capture_shows_summary_without_creating(self):
        agent = self.make_agent("Pon un recordatorio")
        agent.set_llm_response(llm_response("REM_CAPTURE", reminder_data()))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CONFIRM")
        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Validado"], "Si")
        self.assertIn("Confirma", agent.chatGPTResponse["Message_text"])
        self.assertEqual(self.brain.create_calls, [])

    def test_invalid_or_incomplete_capture_does_not_create(self):
        for data in (
            reminder_data(date=""),
            reminder_data(time=""),
            reminder_data(date="31-02-2999"),
            reminder_data(date="01-01-2000"),
        ):
            with self.subTest(data=data):
                agent = self.make_agent("Crea un recordatorio")
                agent.set_llm_response(llm_response("REM_CAPTURE", data))
                agent.validateResponse()
                agent.processResponse()
                self.assertEqual(
                    agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CAPTURE"
                )
                self.assertEqual(self.brain.create_calls, [])

    def test_ignores_llm_validated_flag_and_normalizes_tone(self):
        data = reminder_data(tone="invalid")
        agent = self.make_agent()
        agent.set_llm_response(llm_response("REM_CAPTURE", data))

        agent.validateResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Validado"], "Si")
        self.assertEqual(
            agent.chatGPTResponse["ModelParms"]["Reminder"]["Tono"], "tono1"
        )

    def test_creates_only_after_previous_validated_summary_is_confirmed(self):
        data = reminder_data(text="", tone="tono2")
        previous = confirmed_state(data)
        agent = self.make_agent("Sí, confirmo", previous)
        agent.set_llm_response(llm_response("REM_CREATE", data))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(len(self.brain.create_calls), 1)
        self.assertEqual(
            self.brain.create_calls[0],
            {
                "text": "",
                "scheduled_at": "2999-12-31 15:00",
                "tone": "tono2",
            },
        )
        self.assertEqual(
            agent.chatGPTResponse["ModelParms"]["Reminder"]["ReminderId"],
            "rem-123",
        )
        self.assertTrue(agent.build_result()["delete_conversation"])

    def test_rejects_create_state_without_prior_confirmed_summary(self):
        agent = self.make_agent("Sí")
        agent.set_llm_response(llm_response("REM_CREATE", reminder_data()))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CONFIRM")
        self.assertEqual(self.brain.create_calls, [])

    def test_rejects_create_when_previous_summary_was_not_validated(self):
        data = reminder_data()
        agent = self.make_agent("Sí", confirmed_state(data, validated="No"))
        agent.set_llm_response(llm_response("REM_CREATE", data))

        agent.validateResponse()
        agent.processResponse()

        self.assertNotEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CREATE")
        self.assertEqual(self.brain.create_calls, [])

    def test_rejects_create_when_user_does_not_confirm(self):
        data = reminder_data()
        agent = self.make_agent("No", confirmed_state(data))
        agent.set_llm_response(llm_response("REM_CREATE", data))

        agent.validateResponse()
        agent.processResponse()

        self.assertNotEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CREATE")
        self.assertEqual(self.brain.create_calls, [])

    def test_requires_the_confirmed_summary_to_match_current_data(self):
        previous = reminder_data()
        changed = reminder_data(text="Otro texto")
        agent = self.make_agent("Sí, confirmo", confirmed_state(previous))
        agent.set_llm_response(llm_response("REM_CREATE", changed))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CONFIRM")
        self.assertIn("Otro texto", agent.chatGPTResponse["Message_text"])
        self.assertEqual(self.brain.create_calls, [])

    def test_correction_requires_a_new_confirmation(self):
        data = reminder_data()
        agent = self.make_agent(
            "Sí, pero cámbialo a las 11:00",
            confirmed_state(data),
        )
        agent.set_llm_response(llm_response("REM_CREATE", data))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CONFIRM")
        self.assertEqual(
            agent.chatGPTResponse["ModelParms"]["Reminder"]["Hora"], "11:00"
        )
        self.assertEqual(self.brain.create_calls, [])

    def test_process_response_blocks_create_without_validated_previous_summary(self):
        data = reminder_data()
        agent = self.make_agent("Sí", confirmed_state(data, validated="No"))
        agent.set_llm_response(llm_response("REM_CREATE", data))

        agent.processResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CONFIRM")
        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Validado"], "Si")
        self.assertEqual(self.brain.create_calls, [])

    def test_revalidates_before_create_and_does_not_claim_success_on_api_error(self):
        self.brain.create_error = RuntimeError("Brain unavailable")
        data = reminder_data()
        agent = self.make_agent("Sí", confirmed_state(data))
        agent.set_llm_response(llm_response("REM_CREATE", data))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(len(self.brain.create_calls), 1)
        self.assertIn("No he podido crear", agent.chatGPTResponse["Message_text"])
        self.assertFalse(agent.build_result()["delete_conversation"])

    def test_does_not_claim_success_when_brain_returns_no_created_reminder(self):
        self.brain.create_result = {"updated": False}
        data = reminder_data()
        agent = self.make_agent("Sí", confirmed_state(data))
        agent.set_llm_response(llm_response("REM_CREATE", data))

        agent.validateResponse()
        agent.processResponse()

        self.assertIn(
            "No he recibido confirmacion",
            agent.chatGPTResponse["Message_text"],
        )
        self.assertFalse(agent.build_result()["delete_conversation"])

    def test_exit_ends_conversation(self):
        agent = self.make_agent("salir")
        agent.set_llm_response(llm_response("REM_EXIT", reminder_data()))

        agent.validateResponse()
        agent.processResponse()

        self.assertTrue(agent.build_result()["delete_conversation"])
        self.assertEqual(self.brain.create_calls, [])

    def test_lists_active_reminders_when_optional_query_is_requested(self):
        self.brain.reminders = [
            {
                "reminder_id": "rem-1",
                "text": "Reunión",
                "scheduled_at": "2999-12-31T15:00:00",
                "status": "active",
                "tone": "tono1",
            }
        ]
        agent = self.make_agent("lista mis recordatorios")
        agent.set_llm_response(llm_response("REM_INFO_LIST", reminder_data()))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(self.brain.list_calls, [{"include_closed": False, "limit": 5}])
        self.assertIn("Reunión", agent.chatGPTResponse["Message_text"])

    def test_cancels_only_the_requested_reminder_id_when_optional_cancel_is_used(self):
        data = reminder_data(reminder_id="rem-123")
        agent = self.make_agent("cancela el recordatorio rem-123")
        agent.set_llm_response(llm_response("REM_CANCEL", data))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(self.brain.cancel_calls, ["rem-123"])
        self.assertIn("cancelado", agent.chatGPTResponse["Message_text"])


class ReminderNaturalLanguageTests(unittest.TestCase):
    timezone = ZoneInfo("Europe/Madrid")

    def setUp(self):
        self.brain = FakeReminderBrain()

    def make_agent(self, text):
        agent = ReminderAgent({"user_text": text}, self.brain.api())
        agent.set_llm_response(llm_response("REM_CAPTURE", reminder_data(date="", time="")))
        return agent

    def test_resolves_tomorrow_at_spoken_hour(self):
        now = datetime(2026, 11, 28, 20, 50, tzinfo=self.timezone)
        agent = self.make_agent("Avísame mañana a las nueve")

        with patch("Recordatorios.ReminderAgent.spain_now", return_value=now):
            agent.validateResponse()

        reminder = agent.chatGPTResponse["ModelParms"]["Reminder"]
        self.assertEqual(reminder["Fecha"], "29-11-2026")
        self.assertEqual(reminder["Hora"], "09:00")
        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CONFIRM")

    def test_resolves_countdown_to_exact_local_time(self):
        now = datetime(2026, 11, 28, 20, 50, 24, tzinfo=self.timezone)
        agent = self.make_agent("Avísame de aquí dos minutos")

        with patch("Recordatorios.ReminderAgent.spain_now", return_value=now):
            agent.validateResponse()

        reminder = agent.chatGPTResponse["ModelParms"]["Reminder"]
        self.assertEqual(reminder["Fecha"], "28-11-2026")
        self.assertEqual(reminder["Hora"], "20:52:24")

    def test_asks_for_time_when_this_afternoon_has_no_specific_hour(self):
        now = datetime(2026, 11, 28, 10, 0, tzinfo=self.timezone)
        agent = self.make_agent("Crea una alarma para esta tarde")

        with patch("Recordatorios.ReminderAgent.spain_now", return_value=now):
            agent.validateResponse()

        self.assertEqual(
            agent.chatGPTResponse["ModelParms"]["Reminder"]["Fecha"],
            "28-11-2026",
        )
        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "REM_CAPTURE")
        self.assertIn("hora", agent.chatGPTResponse["Message_text"].lower())

    def test_resolves_afternoon_hour_to_24_hour_clock(self):
        now = datetime(2026, 11, 28, 10, 0, tzinfo=self.timezone)
        agent = self.make_agent("Avísame esta tarde a las 6")

        with patch("Recordatorios.ReminderAgent.spain_now", return_value=now):
            agent.validateResponse()

        reminder = agent.chatGPTResponse["ModelParms"]["Reminder"]
        self.assertEqual(reminder["Fecha"], "28-11-2026")
        self.assertEqual(reminder["Hora"], "18:00")
