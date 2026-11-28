"""Tests del agente Recordatorios (version rama aroa).

No llaman ni a Brain ni al LLM: los dos se simulan aqui.
No crean recordatorios reales.

Ejecutar desde la carpeta del repo (donde esta app.py):
    python -m unittest discover -s tests -v
"""
import copy
import unittest
from datetime import datetime, timedelta
from unittest import mock

from Recordatorios.ReminderAgent import ReminderAgent

FUTURO = (datetime.now() + timedelta(days=30)).strftime("%d-%m-%Y")
FUTURO_ISO = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
PASADO = (datetime.now() - timedelta(days=1)).strftime("%d-%m-%Y")


def respuesta_llm(estado, texto="", fecha="", hora="", tono="tono1", reminder_id=""):
    """Lo que devolveria el LLM. Ponemos Validado=Si a proposito: el agente no debe fiarse."""
    return {
        "ModelName": "Recordatorios",
        "ModelParms": {
            "Estado": estado,
            "Validado": "Si",
            "Reminder": {"ReminderId": reminder_id, "Texto": texto, "Fecha": fecha, "Hora": hora, "Tono": tono},
        },
        "Message_text": "mensaje del llm",
        "Message_voice": "mensaje del llm",
    }


class BrainFalso:
    """Sustituye a Brain: apunta lo que se le pide en vez de llamar a internet."""

    def __init__(self, falla=False):
        self.creados = []
        self.cancelados = []
        self.falla = falla

    def create_reminder(self, text, scheduled_at, tone="tono1", metadata=None):
        if self.falla:
            raise RuntimeError("Brain caido")
        self.creados.append({"text": text, "scheduled_at": scheduled_at, "tone": tone})
        return {"reminder": {"reminder_id": "42", "text": text, "scheduled_at": scheduled_at, "tone": tone}}

    def list_reminders(self, include_closed=False, limit=10):
        return {"count": 1, "reminders": [
            {"reminder_id": "7", "text": "Vacunas", "scheduled_at": "2030-01-02T09:00:00", "status": "pending"},
        ]}

    def cancel_reminder(self, reminder_id):
        self.cancelados.append(str(reminder_id))
        return {"updated": True, "reminder": {"reminder_id": reminder_id}}

    def api(self):
        return {
            "create_reminder": self.create_reminder,
            "list_reminders": self.list_reminders,
            "cancel_reminder": self.cancel_reminder,
        }


def turno(brain, estado_previo, texto_usuario, llm):
    """Hace lo mismo que app.py en cada mensaje del reloj."""
    agente = ReminderAgent({"user_text": texto_usuario, "previous_state": estado_previo}, brain.api())
    agente.set_llm_response(copy.deepcopy(llm))
    agente.validateResponse()
    agente.processResponse()
    return agente.build_result()


def estado(resultado):
    return resultado["agent_state"]["ModelParms"]["Estado"]


# ----------------------------------------------------------------------
# Reglas obligatorias 1-4: datos del recordatorio
# ----------------------------------------------------------------------
class ValidarRecordatorio(unittest.TestCase):
    def validar(self, **campos):
        agente = ReminderAgent({}, BrainFalso().api())
        reminder = agente.build_default_reminder()
        reminder.update(campos)
        return agente.validateReminder(reminder), reminder

    def test_fecha_y_hora_validas(self):
        r, _ = self.validar(Fecha=FUTURO, Hora="10:00")
        self.assertTrue(r["valid"])
        self.assertEqual(r["scheduled_at"], f"{FUTURO_ISO} 10:00")

    def test_formato_iso_tambien_vale(self):
        r, reminder = self.validar(Fecha=FUTURO_ISO, Hora="10:00")
        self.assertTrue(r["valid"])
        self.assertEqual(reminder["Fecha"], FUTURO)

    def test_falta_fecha(self):
        r, _ = self.validar(Hora="10:00")
        self.assertFalse(r["valid"])

    def test_falta_hora(self):
        r, _ = self.validar(Fecha=FUTURO)
        self.assertFalse(r["valid"])

    def test_fecha_que_no_existe(self):
        for fecha in ("31-02-2030", "32-01-2030", "00-05-2030", "hola"):
            r, _ = self.validar(Fecha=fecha, Hora="10:00")
            self.assertFalse(r["valid"], fecha)

    def test_hora_que_no_existe(self):
        for hora in ("25:00", "10:75", "diez"):
            r, _ = self.validar(Fecha=FUTURO, Hora=hora)
            self.assertFalse(r["valid"], hora)

    def test_pasado_no_vale(self):
        r, _ = self.validar(Fecha=PASADO, Hora="10:00")
        self.assertFalse(r["valid"])

    def test_hace_un_minuto_no_vale(self):
        hace_un_minuto = datetime.now() - timedelta(minutes=1)
        r, _ = self.validar(Fecha=hace_un_minuto.strftime("%d-%m-%Y"), Hora=hace_un_minuto.strftime("%H:%M"))
        self.assertFalse(r["valid"])

    def test_texto_vacio_vale(self):
        r, _ = self.validar(Fecha=FUTURO, Hora="10:00", Texto="")
        self.assertTrue(r["valid"])

    def test_tonos_validos_se_mantienen(self):
        for tono in ("tono1", "tono2", "tono3"):
            _, reminder = self.validar(Fecha=FUTURO, Hora="10:00", Tono=tono)
            self.assertEqual(reminder["Tono"], tono)

    def test_tono_invalido_o_vacio_es_tono1(self):
        for tono in ("", "tono7", "campana", None):
            _, reminder = self.validar(Fecha=FUTURO, Hora="10:00", Tono=tono)
            self.assertEqual(reminder["Tono"], "tono1", tono)


# ----------------------------------------------------------------------
# Reglas obligatorias 5-6: conversacion completa
# ----------------------------------------------------------------------
class Conversacion(unittest.TestCase):
    def test_flujo_completo_resumen_confirmacion_y_creacion(self):
        brain = BrainFalso()
        r1 = turno(brain, None, f"avisame el {FUTURO} a las 10:00", respuesta_llm("REM_CAPTURE", "", FUTURO, "10:00"))
        self.assertEqual(estado(r1), "REM_CONFIRM")
        self.assertIn("Resumen", r1["reply"])
        self.assertEqual(brain.creados, [], "No debe crear nada antes de confirmar")
        self.assertFalse(r1["delete_conversation"])

        r2 = turno(brain, r1["agent_state"], "si", respuesta_llm("REM_CREATE", "", FUTURO, "10:00"))
        self.assertEqual(brain.creados, [{"text": "", "scheduled_at": f"{FUTURO_ISO} 10:00", "tone": "tono1"}])
        self.assertEqual(r2["agent_state"]["ModelParms"]["Reminder"]["ReminderId"], "42")
        self.assertTrue(r2["delete_conversation"])

    def test_no_crea_si_el_llm_salta_la_confirmacion(self):
        brain = BrainFalso()
        r = turno(brain, None, "crea ya", respuesta_llm("REM_CREATE", "Pienso", FUTURO, "10:00"))
        self.assertEqual(brain.creados, [])
        self.assertEqual(estado(r), "REM_CONFIRM")

    def test_no_crea_si_cambia_un_dato_al_confirmar(self):
        # «si, pero a las 11»: el resumen que vio decia 10:00, asi que hay que volver a confirmar.
        brain = BrainFalso()
        r1 = turno(brain, None, "x", respuesta_llm("REM_CAPTURE", "Pienso", FUTURO, "10:00"))
        r2 = turno(brain, r1["agent_state"], "si, pero a las 11", respuesta_llm("REM_CREATE", "Pienso", FUTURO, "11:00"))
        self.assertEqual(brain.creados, [], "Ha creado un recordatorio que el usuario no ha visto en el resumen")
        self.assertEqual(estado(r2), "REM_CONFIRM")

    def test_fecha_pasada_se_queda_en_captura(self):
        brain = BrainFalso()
        r = turno(brain, None, "ayer a las 10", respuesta_llm("REM_CONFIRM", "", PASADO, "10:00"))
        self.assertEqual(estado(r), "REM_CAPTURE")
        self.assertEqual(r["agent_state"]["ModelParms"]["Validado"], "No")

    def test_salir_en_cualquier_momento(self):
        brain = BrainFalso()
        r1 = turno(brain, None, "x", respuesta_llm("REM_CAPTURE", "Pienso", FUTURO, "10:00"))
        r2 = turno(brain, r1["agent_state"], "salir", respuesta_llm("REM_EXIT", "Pienso", FUTURO, "10:00"))
        self.assertTrue(r2["delete_conversation"])
        self.assertEqual(brain.creados, [])

    def test_error_de_brain_no_dice_creado(self):
        brain = BrainFalso(falla=True)
        r1 = turno(brain, None, "x", respuesta_llm("REM_CAPTURE", "Pienso", FUTURO, "10:00"))
        r2 = turno(brain, r1["agent_state"], "si", respuesta_llm("REM_CREATE", "Pienso", FUTURO, "10:00"))
        self.assertNotIn("creado", r2["reply"].lower().replace("no he podido crear", ""))
        self.assertFalse(r2["delete_conversation"])

    def test_json_roto_del_llm_no_peta(self):
        r = turno(BrainFalso(), None, "hola", {"basura": True})
        self.assertEqual(r["agent_state"]["ModelName"], "Recordatorios")
        self.assertTrue(r["reply"])


# ----------------------------------------------------------------------
# Opcionales: consultar y cancelar
# ----------------------------------------------------------------------
class Opcionales(unittest.TestCase):
    def test_consultar(self):
        r = turno(BrainFalso(), None, "que recordatorios tengo", respuesta_llm("REM_INFO_LIST"))
        self.assertIn("Vacunas", r["reply"])

    def test_cancelar_por_id(self):
        brain = BrainFalso()
        r = turno(brain, None, "cancela el 7", respuesta_llm("REM_CANCEL", reminder_id="7"))
        self.assertEqual(brain.cancelados, ["7"])
        self.assertIn("cancelado", r["reply"].lower())

    def test_cancelar_sin_id_no_inventa_uno(self):
        brain = BrainFalso()
        turno(brain, None, "cancela el recordatorio de manana", respuesta_llm("REM_CANCEL"))
        self.assertEqual(brain.cancelados, [], "Ha usado una palabra del mensaje como si fuera un ID")


# ----------------------------------------------------------------------
# app.py de punta a punta (endpoint /agent), con LLM y Brain simulados
# ----------------------------------------------------------------------
class EndpointAgent(unittest.TestCase):
    def test_agent_endpoint(self):
        import app as app_module

        brain = BrainFalso()
        cliente = app_module.app.test_client()
        with mock.patch.object(app_module, "call_llm_json") as llm, \
             mock.patch.object(app_module, "create_reminder", side_effect=brain.create_reminder):
            llm.return_value = respuesta_llm("REM_CAPTURE", "Agua", FUTURO, "07:30")
            r1 = cliente.post("/agent", json={"selected_agent": "Recordatorios", "user_text": "agua"}).get_json()
            llm.return_value = respuesta_llm("REM_CREATE", "Agua", FUTURO, "07:30")
            r2 = cliente.post("/agent", json={
                "selected_agent": "Recordatorios", "user_text": "si", "previous_state": r1["agent_state"],
            }).get_json()
        self.assertEqual(len(brain.creados), 1)
        self.assertTrue(r2["delete_conversation"])


if __name__ == "__main__":
    unittest.main()
