from datetime import datetime
import re


class ReminderAgent:
    """Gestiona el ciclo conversacional y las acciones de recordatorios en Brain."""

    AGENT_NAME = "Recordatorios"
    EXIT_STATES = {"REM_EXIT"}
    INFO_STATES = {"REM_INFO_LIST"}
    VALID_STATES = {
        "REM_WAITING_REQUEST",
        "REM_CAPTURE",
        "REM_CONFIRM",
        "REM_CREATE",
        "REM_INFO_LIST",
        "REM_CANCEL",
        "REM_EXIT",
    }
    VALID_TONES = {"tono1", "tono2", "tono3"}

    def __init__(self, payload, brain_api, logger=None):
        """Carga el mensaje actual y recupera el estado previo de la conversación."""
        self.payload = payload or {}
        self.brain_api = brain_api
        self.logger = logger

        self.userMessageText = (self.payload.get("user_text") or "").strip()
        self.prevState = self.load_previous_state()
        self.chatGPTResponse = self.prevState
        self.delete_conversation_requested = False

    def end_conversation(self):
        """Solicita a Brain que elimine el contexto al terminar esta respuesta."""
        self.delete_conversation_requested = True

    def build_default_reminder(self):
        """Crea un recordatorio vacío con el tono predeterminado."""
        return {
            "ReminderId": "",
            "Texto": "",
            "Fecha": "",
            "Hora": "",
            "Tono": "tono1",
        }

    def build_default_state(self):
        """Prepara el estado inicial cuando no hay conversación previa válida."""
        return {
            "ModelName": self.AGENT_NAME,
            "ModelParms": {
                "Estado": "REM_WAITING_REQUEST",
                "Validado": "No",
                "Reminder": self.build_default_reminder(),
            },
            "Message_text": "Hola. Dime que recordatorio quieres crear o consultar.",
            "Message_voice": "Hola. Dime que recordatorio quieres crear o consultar.",
        }

    def load_previous_state(self):
        """Reutiliza el estado anterior solo si pertenece al agente Recordatorios."""
        previous_state = self.payload.get("previous_state")
        if not isinstance(previous_state, dict):
            return self.build_default_state()

        if str(previous_state.get("ModelName") or "").strip() != self.AGENT_NAME:
            return self.build_default_state()

        return previous_state

    def set_llm_response(self, llm_response):
        self.chatGPTResponse = llm_response

    def validateResponse(self):
        """Normaliza la propuesta del LLM y decide si falta información o confirmación."""
        if not isinstance(self.chatGPTResponse, dict):
            self.chatGPTResponse = self.build_default_state()

        self.chatGPTResponse["ModelName"] = self.AGENT_NAME
        model_parms = self.chatGPTResponse.get("ModelParms")
        if not isinstance(model_parms, dict):
            model_parms = {}
            self.chatGPTResponse["ModelParms"] = model_parms

        previous_params = (
            self.prevState.get("ModelParms", {})
            if isinstance(self.prevState, dict)
            else {}
        )
        if not isinstance(previous_params, dict):
            previous_params = {}
        previous_reminder = previous_params.get("Reminder")
        if not isinstance(previous_reminder, dict):
            previous_reminder = self.build_default_reminder()

        reminder = model_parms.get("Reminder")
        if not isinstance(reminder, dict):
            reminder = {}

        # Combina los datos previos con los cambios del turno actual para no perderlos.
        normalized = previous_reminder.copy()
        normalized.update({
            key: reminder[key]
            for key in ("ReminderId", "Texto", "Fecha", "Hora", "Tono")
            if key in reminder
        })
        normalized["Texto"] = "" if normalized.get("Texto") is None else str(normalized.get("Texto")).strip()
        normalized["ReminderId"] = "" if normalized.get("ReminderId") is None else str(normalized.get("ReminderId")).strip()
        normalized["Fecha"] = "" if normalized.get("Fecha") is None else str(normalized.get("Fecha")).strip()
        normalized["Hora"] = "" if normalized.get("Hora") is None else str(normalized.get("Hora")).strip()
        normalized["Tono"] = str(normalized.get("Tono") or "tono1").strip()
        model_parms["Reminder"] = normalized

        state = str(model_parms.get("Estado") or "").strip()
        if state not in self.VALID_STATES:
            state = "REM_WAITING_REQUEST"
        model_parms["Estado"] = state
        model_parms["Validado"] = "No"

        previous_params = (
            self.prevState.get("ModelParms", {})
            if isinstance(self.prevState, dict)
            else {}
        )
        if not isinstance(previous_params, dict):
            previous_params = {}
        # Acepta una corrección de hora dentro de una confirmación afirmativa
        # sin pedir al usuario que confirme el resumen una segunda vez.
        if (
            previous_params.get("Estado") == "REM_CONFIRM"
            and re.search(r"\b(?:si|sí)\b", self.userMessageText, re.IGNORECASE)
            and re.search(r"\b(?:pero|cambi[a-z]*|pon[a-z]*|ajust[a-z]*)\b", self.userMessageText, re.IGNORECASE)
        ):
            corrected_time = self.extract_corrected_time(self.userMessageText)
            if corrected_time:
                normalized["Hora"] = corrected_time
                model_parms["Estado"] = "REM_CREATE"
                state = "REM_CREATE"

        if state == "REM_EXIT":
            self.set_message(
                "De acuerdo. Hemos salido del agente Recordatorios.",
                "De acuerdo. Hemos salido.",
            )
            return

        if state in {"REM_INFO_LIST", "REM_CANCEL", "REM_WAITING_REQUEST"}:
            if state == "REM_WAITING_REQUEST":
                self.chatGPTResponse.setdefault("Message_text", "")
                self.chatGPTResponse.setdefault("Message_voice", "")
                if not str(self.chatGPTResponse["Message_text"] or "").strip():
                    self.set_message(
                        "Indica si quieres crear, consultar o cancelar un recordatorio.",
                        "Indica si quieres crear, consultar o cancelar un recordatorio.",
                    )
            return

        # El estado "Validado" del LLM no es de confianza: se recalcula aquí.
        if state in {"REM_CAPTURE", "REM_CONFIRM", "REM_CREATE"}:
            result = self.validateReminder(normalized)
            if not result["valid"]:
                model_parms["Estado"] = "REM_CAPTURE"
                model_parms["Validado"] = "No"
                self.set_message(result["message"], result["voice"])
                return

            model_parms["Validado"] = "Si"
            if state == "REM_CREATE":
                previous_params = (
                    self.prevState.get("ModelParms", {})
                    if isinstance(self.prevState, dict)
                    else {}
                )
                if not isinstance(previous_params, dict):
                    previous_params = {}
                if previous_params.get("Estado") != "REM_CONFIRM":
                    model_parms["Estado"] = "REM_CONFIRM"
                    model_parms["Validado"] = "Si"
                    scheduled_text = result["scheduled_at"]
                    text = normalized["Texto"] or "Alarma sin texto"
                    self.set_message(
                        f"Resumen: {text}. Fecha y hora: {scheduled_text}. "
                        f"Tono: {normalized['Tono']}. Confirma para crearlo.",
                        f"{text}. El {scheduled_text}. Confirma para crearlo.",
                    )
            elif state == "REM_CONFIRM":
                scheduled_text = result["scheduled_at"]
                text = normalized["Texto"] or "Alarma sin texto"
                self.set_message(
                    f"Resumen: {text}. Fecha y hora: {scheduled_text}. "
                    f"Tono: {normalized['Tono']}. Confirma para crearlo.",
                    f"{text}. El {scheduled_text}. Confirma para crearlo.",
                )
            else:
                model_parms["Estado"] = "REM_CONFIRM"
                scheduled_text = result["scheduled_at"]
                text = normalized["Texto"] or "Alarma sin texto"
                self.set_message(
                    f"Resumen: {text}. Fecha y hora: {scheduled_text}. "
                    f"Tono: {normalized['Tono']}. Confirma para continuar.",
                )

    def processResponse(self):
        """Ejecuta la acción correspondiente al estado ya validado."""
        model_parms = self.chatGPTResponse.get("ModelParms")
        if not isinstance(model_parms, dict):
            self.chatGPTResponse = self.build_default_state()
            return

        state = model_parms.get("Estado")
        if state == "REM_EXIT":
            self.end_conversation()
            return
        if state == "REM_INFO_LIST":
            self.handle_info_state()
            return
        if state == "REM_CANCEL":
            self.handle_cancel_state()
            return
        if state == "REM_CREATE":
            # La creación queda bloqueada si la validación previa no fue satisfactoria.
            if model_parms.get("Validado") != "Si":
                model_parms["Estado"] = "REM_CAPTURE"
                self.set_message(
                    "No puedo crear el recordatorio porque los datos no estan validados.",
                    "Los datos no estan validados.",
                )
                return
            reminder = model_parms.get("Reminder")
            if not isinstance(reminder, dict):
                model_parms["Estado"] = "REM_CAPTURE"
                model_parms["Validado"] = "No"
                self.set_message("Faltan los datos del recordatorio.")
                return
            self.createReminder(reminder)

    def validateReminder(self, reminder):
        """Comprueba fecha y hora reales, futuro y tono; devuelve la fecha normalizada."""
        if not isinstance(reminder, dict):
            return {
                "valid": False,
                "message": "Faltan los datos del recordatorio.",
                "voice": "Faltan los datos del recordatorio.",
            }

        fecha = str(reminder.get("Fecha") or "").strip()
        hora = str(reminder.get("Hora") or "").strip()
        if not fecha:
            return self._validation_error("Indica la fecha del recordatorio.")
        if not hora:
            return self._validation_error("Indica la hora del recordatorio.")

        parsed_date = None
        for date_format in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                parsed_date = datetime.strptime(fecha, date_format)
                break
            except ValueError:
                pass
        if parsed_date is None:
            return self._validation_error(
                "La fecha no es valida. Usa el formato DD-MM-AAAA."
            )

        parsed_time = None
        for time_format in ("%H:%M", "%H:%M:%S"):
            try:
                parsed_time = datetime.strptime(hora, time_format).time()
                break
            except ValueError:
                pass
        if parsed_time is None:
            return self._validation_error(
                "La hora no es valida. Usa el formato HH:MM."
            )

        scheduled = datetime(
            parsed_date.year,
            parsed_date.month,
            parsed_date.day,
            parsed_time.hour,
            parsed_time.minute,
            parsed_time.second,
        )
        if scheduled <= datetime.now():
            return self._validation_error(
                "La fecha y hora deben quedar en el futuro."
            )

        normalized_tone = str(reminder.get("Tono") or "").strip()
        if normalized_tone not in self.VALID_TONES:
            normalized_tone = "tono1"
        reminder["Tono"] = normalized_tone
        reminder["Fecha"] = scheduled.strftime("%d-%m-%Y")
        reminder["Hora"] = scheduled.strftime("%H:%M:%S" if parsed_time.second else "%H:%M")

        return {
            "valid": True,
            "scheduled_at": scheduled.strftime("%Y-%m-%d %H:%M"),
            "datetime": scheduled,
        }

    def _validation_error(self, message):
        return {"valid": False, "message": message, "voice": message}

    def extract_corrected_time(self, text):
        """Extrae una hora de frases afirmativas como «sí, pero a las 11»."""
        match = re.search(
            r"\b(?:a\s+las|las)\s*(\d{1,2})(?:[:.]([0-5]\d))?\b",
            text or "",
            re.IGNORECASE,
        )
        if not match:
            match = re.search(r"\b(\d{1,2}):([0-5]\d)\b", text or "")
        if not match:
            return ""

        hour = int(match.group(1))
        minutes = int(match.group(2) or 0)
        if hour > 23:
            return ""
        return f"{hour:02d}:{minutes:02d}"

    def handle_info_state(self):
        """Consulta los recordatorios activos y prepara un resumen para el usuario."""
        model_parms = self.chatGPTResponse["ModelParms"]
        model_parms["Validado"] = "No"
        model_parms["Estado"] = "REM_CAPTURE"

        try:
            result = self.brain_api["list_reminders"](include_closed=False, limit=5)
            reminders = result.get("reminders", []) if isinstance(result, dict) else []
        except Exception as exc:
            if self.logger:
                self.logger.error("Error consultando recordatorios: %s", exc)
            self.set_message("No he podido consultar los recordatorios.")
            return

        if not reminders:
            self.set_message("No tienes recordatorios activos.")
            return

        lines = []
        for index, item in enumerate(reminders, start=1):
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "Alarma").strip()
            scheduled = str(item.get("scheduled_at") or "").strip()
            reminder_id = str(item.get("reminder_id") or "").strip()
            lines.append(f"{index}. {text}, {scheduled}, ID {reminder_id}")
        self.set_message(
            "Recordatorios activos: " + " ".join(lines),
            "Tus recordatorios activos son: " + " ".join(lines),
        )

    def createReminder(self, reminder):
        """Vuelve a validar y crea el recordatorio; solo confirma el éxito si Brain responde."""
        validation = self.validateReminder(reminder)
        if not validation["valid"]:
            model_parms = self.chatGPTResponse["ModelParms"]
            model_parms["Estado"] = "REM_CAPTURE"
            model_parms["Validado"] = "No"
            self.set_message(validation["message"], validation["voice"])
            return None

        try:
            result = self.brain_api["create_reminder"](
                text=str(reminder.get("Texto") or ""),
                scheduled_at=validation["scheduled_at"],
                tone=reminder["Tono"],
            )
        except Exception as exc:
            if self.logger:
                self.logger.error("Error creando recordatorio: %s", exc)
            model_parms = self.chatGPTResponse["ModelParms"]
            model_parms["Estado"] = "REM_CAPTURE"
            model_parms["Validado"] = "No"
            self.set_message("No he podido crear el recordatorio. Intentalo de nuevo.")
            return None

        created = result.get("reminder") if isinstance(result, dict) else None
        if not isinstance(created, dict):
            model_parms = self.chatGPTResponse["ModelParms"]
            model_parms["Estado"] = "REM_CAPTURE"
            model_parms["Validado"] = "No"
            self.set_message("No he recibido confirmacion de Brain para el recordatorio.")
            return None

        reminder["ReminderId"] = str(created.get("reminder_id") or "")
        self.set_message("Recordatorio creado.", "Recordatorio creado.")
        if self.should_end_conversation_after_create(result):
            self.end_conversation()
        return result

    def handle_cancel_state(self):
        """Cancela por ID explícito; si falta, pide el identificador en lugar de adivinarlo."""
        model_parms = self.chatGPTResponse["ModelParms"]
        model_parms["Validado"] = "No"
        model_parms["Estado"] = "REM_CAPTURE"

        reminder = model_parms.get("Reminder") or {}
        reminder_id = str(reminder.get("ReminderId") or "").strip()
        if not reminder_id:
            match = re.search(
                r"\b(?:id|identificador|n[uú]mero)\s*[:=]?\s*"
                r"(?:[A-Za-z0-9_-]{8,}|[0-9]+)\b",
                self.userMessageText,
                re.IGNORECASE,
            )
            if match:
                reminder_id = re.search(
                    r"(?:[A-Za-z0-9_-]{8,}|[0-9]+)\s*$",
                    match.group(0),
                ).group(0)
        if not reminder_id:
            self.set_message("Indica el ID del recordatorio que quieres cancelar.")
            return

        try:
            result = self.brain_api["cancel_reminder"](reminder_id)
            updated = result.get("updated") if isinstance(result, dict) else False
        except Exception as exc:
            if self.logger:
                self.logger.error("Error cancelando recordatorio: %s", exc)
            self.set_message("No he podido cancelar el recordatorio.")
            return

        if updated:
            self.set_message("Recordatorio cancelado.", "Recordatorio cancelado.")
        else:
            self.set_message("No se ha encontrado ese recordatorio.")

    def should_end_conversation_after_create(self, created_result):
        """Indica si se cierra la conversación tras una creación satisfactoria."""
        return True

    def set_message(self, text, voice_text=None):
        """Actualiza en el estado los mensajes de pantalla y voz."""
        message_text = (text or "").strip() or "Indicame que necesitas."
        message_voice = (voice_text or message_text).strip() or message_text
        self.chatGPTResponse["Message_text"] = message_text
        self.chatGPTResponse["Message_voice"] = message_voice

    def build_result(self):
        """Devuelve la respuesta final, el estado persistido y si debe cerrarse la conversación."""
        reply = (self.chatGPTResponse.get("Message_text") or "").strip()
        voice_reply = (self.chatGPTResponse.get("Message_voice") or reply).strip() or reply
        return {
            "reply": reply,
            "voice_reply": voice_reply,
            "delete_conversation": self.delete_conversation_requested,
            "agent_state": self.chatGPTResponse,
        }
