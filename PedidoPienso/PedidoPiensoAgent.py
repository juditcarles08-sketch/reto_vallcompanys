import copy
import math
import re
import unicodedata
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_CEILING
from difflib import SequenceMatcher

from time_utils import spain_now


class PedidoPiensoAgent:
    AGENT_NAME = "PedidoPienso"
    EXIT_STATES = {"PP_EXIT"}
    INFO_STATES = {
        "PP_INFO_FARMS",
        "PP_INFO_FEEDS",
        "PP_INFO_SILOS",
        "PP_INFO_PROGRAM",
        "PP_INFO_PEDIDO",
    }
    VALID_STATES = {
        "PP_WAITING_REQUEST",
        "PP_CAPTURE",
        "PP_CONFIRM",
        "PP_CREATE",
        "PP_INFO_FARMS",
        "PP_INFO_FEEDS",
        "PP_INFO_SILOS",
        "PP_INFO_PROGRAM",
        "PP_INFO_PEDIDO",
        "PP_EXIT",
    }

    def __init__(self, payload, brain_api, logger=None):
        self.payload = payload or {}
        self.brain_api = brain_api
        self.logger = logger

        self.userMessageText = (self.payload.get("user_text") or "").strip()
        self.prevState = self.load_previous_state()
        self.chatGPTResponse = self.prevState
        self.delete_conversation_requested = False
        self.last_farm_summary = ""

    def run(self):
        raise NotImplementedError("app.py debe orquestar el flujo del agente.")

    def end_conversation(self):
        """Solicita a Brain que elimine el contexto al terminar esta respuesta."""
        self.delete_conversation_requested = True

    def build_default_pedido(self):
        return {
            "Granja": "",
            "FechaPedido": "",
            "LoteGranja": "",
            "Lineas": [],
            "Observaciones": "",
        }

    def build_default_state(self):
        return {
            "ModelName": self.AGENT_NAME,
            "ModelParms": {
                "Pedido": [],
                "Estado": "PP_WAITING_REQUEST",
                "Validado": "No",
            },
            "Message_text": "Hola. Indicame que quieres hacer con el pedido de pienso.",
            "Message_voice": "Hola. Indicame que quieres hacer con el pedido de pienso.",
        }

    def load_previous_state(self):
        previous_state = self.payload.get("previous_state")
        if not isinstance(previous_state, dict):
            return self.build_default_state()

        if str(previous_state.get("ModelName") or "").strip() != self.AGENT_NAME:
            return self.build_default_state()

        return previous_state

    def set_llm_response(self, llm_response):
        self.chatGPTResponse = llm_response

    @classmethod
    def _is_reminder_request(cls, text):
        normalized_text = cls._normalise_match_text(text)
        return any(
            keyword in normalized_text
            for keyword in ("recordatorio", "alarma", "avisame", "recuerdame")
        )

    def validateResponse(self):
        response = self.chatGPTResponse

        def restore_state(message):
            restored = copy.deepcopy(self.prevState)
            model_parms = restored.get("ModelParms")
            if not isinstance(model_parms, dict):
                restored = self.build_default_state()
                model_parms = restored["ModelParms"]
            previous_orders = model_parms.get("Pedido")
            has_order = isinstance(previous_orders, list) and bool(previous_orders)
            model_parms["Estado"] = "PP_CAPTURE" if has_order else "PP_WAITING_REQUEST"
            model_parms["Validado"] = "No"
            self.chatGPTResponse = restored
            self.set_message(message)

        if not isinstance(response, dict):
            restore_state("No he podido interpretar la respuesta. Repitamos el último dato.")
            return

        model_parms = response.get("ModelParms")
        if not isinstance(model_parms, dict):
            restore_state("La respuesta no tiene el formato esperado. Repitamos el último dato.")
            return

        orders = model_parms.get("Pedido")
        if not isinstance(orders, list) or any(
            not isinstance(order, dict) for order in orders
        ):
            restore_state("No he podido leer los datos del pedido. Repitamos el último dato.")
            return

        estado = model_parms.get("Estado")
        if estado not in self.VALID_STATES:
            estado = "PP_CAPTURE" if orders else "PP_WAITING_REQUEST"
        model_parms["Estado"] = estado
        model_parms["Validado"] = "No"
        response["ModelName"] = self.AGENT_NAME
        if not isinstance(response.get("Message_text"), str):
            response["Message_text"] = ""
        if not isinstance(response.get("Message_voice"), str):
            response["Message_voice"] = response["Message_text"]
        self.chatGPTResponse = response
        previous_params = self.prevState.get("ModelParms", {})
        if not isinstance(previous_params, dict):
            previous_params = {}

        if estado in self.EXIT_STATES:
            return

        if self._is_reminder_request(self.userMessageText):
            restore_state(
                "Sigues en PedidoPienso. Para crear un recordatorio, di "
                "«salir» y después pídelo."
            )
            return

        if estado in self.INFO_STATES:
            return

        if not orders and estado in {"PP_CAPTURE", "PP_CONFIRM", "PP_CREATE"}:
            previous_orders = previous_params.get("Pedido")
            if (
                previous_params.get("Estado") in {"PP_CAPTURE", "PP_CONFIRM"}
                and isinstance(previous_orders, list)
                and previous_orders
                and all(isinstance(order, dict) for order in previous_orders)
            ):
                orders = copy.deepcopy(previous_orders)
                model_parms["Pedido"] = orders

        if not orders:
            if estado in {"PP_CONFIRM", "PP_CREATE"}:
                model_parms["Estado"] = "PP_CAPTURE"
                self.set_message("Aún no hay un pedido para confirmar. ¿Qué datos quieres indicar?")
            return

        if estado == "PP_CREATE":
            previous_orders = previous_params.get("Pedido")
            if (
                previous_params.get("Estado") == "PP_CONFIRM"
                and previous_params.get("Validado") == "Si"
                and isinstance(previous_orders, list)
                and self._orders_list_equal(orders, previous_orders)
            ):
                model_parms["Validado"] = "Si"
                return

        requested_total = self._orders_total(orders)
        if len(orders) == 1:
            pedido = orders[0]
            allow_large = requested_total is not None and requested_total > 27000
            valid, message = self.validatePedido(pedido, allow_large=allow_large)
            if valid and allow_large:
                split_orders = self._split_pedido(pedido)
                if not split_orders:
                    valid, message = False, (
                        "No puedo dividir el pedido en pedidos que respeten "
                        "los mínimos y la capacidad de los silos."
                    )
                else:
                    for split_order in split_orders:
                        valid, message = self.validatePedido(split_order)
                        if not valid:
                            break
                if valid:
                    orders = split_orders
        else:
            aggregate = self._merge_orders(orders)
            if aggregate is None:
                valid, message = False, (
                    "Solo se admite un pedido: los pedidos agrupados deben tener "
                    "la misma granja, fecha, lote y observaciones."
                )
            else:
                aggregate_total = self._orders_total([aggregate])
                if aggregate_total is not None and aggregate_total <= 27000:
                    valid, message = self.validatePedido(aggregate)
                    if valid:
                        orders = [aggregate]
                else:
                    valid, message = self.validatePedido(
                        aggregate,
                        allow_large=True,
                    )
                    if valid:
                        split_orders = self._split_pedido(aggregate)
                        if not split_orders:
                            valid, message = False, (
                                "No puedo dividir el pedido en pedidos que "
                                "respeten los mínimos y la capacidad de los silos."
                            )
                        else:
                            orders = split_orders
                            for pedido in orders:
                                valid, message = self.validatePedido(pedido)
                                if not valid:
                                    break

        if not valid:
            model_parms["Estado"] = "PP_CAPTURE"
            model_parms["Validado"] = "No"
            self.set_message(self._with_farm_summary(message))
            return

        model_parms["Pedido"] = orders
        model_parms["Estado"] = "PP_CONFIRM"
        model_parms["Validado"] = "Si"
        self._set_pedido_confirmation_message(orders)

    def processResponse(self):
        model_parms = self.chatGPTResponse["ModelParms"]
        estado = model_parms["Estado"]

        if estado in self.EXIT_STATES:
            self.end_conversation()
            return

        if estado in self.INFO_STATES:
            self.handle_info_state(estado)
            return

        if estado != "PP_CREATE":
            return

        pedidos = model_parms.get("Pedido")
        if not isinstance(pedidos, list) or not pedidos:
            model_parms["Estado"] = "PP_CAPTURE"
            model_parms["Validado"] = "No"
            self.set_message("No hay pedidos validados para crear.")
            return

        previous_parms = self.prevState.get("ModelParms", {})
        if not isinstance(previous_parms, dict):
            previous_parms = {}
        previous_pedidos = previous_parms.get("Pedido")
        pedido_confirmado = (
            previous_parms.get("Estado") == "PP_CONFIRM"
            and previous_parms.get("Validado") == "Si"
            and model_parms.get("Validado") == "Si"
            and self._is_explicit_confirmation(self.userMessageText)
            and isinstance(previous_pedidos, list)
            and self._orders_list_equal(pedidos, previous_pedidos)
        )

        if not pedido_confirmado:
            resumen_pendiente = (
                previous_parms.get("Estado") == "PP_CONFIRM"
                and previous_parms.get("Validado") == "Si"
                and model_parms.get("Validado") == "Si"
                and isinstance(previous_pedidos, list)
                and self._orders_list_equal(pedidos, previous_pedidos)
            )
            if resumen_pendiente and not self._is_explicit_confirmation(
                self.userMessageText
            ):
                model_parms["Estado"] = "PP_CONFIRM"
                self.set_message("El pedido sigue pendiente. ¿Confirmas el pedido?")
                return
            model_parms["Estado"] = "PP_CAPTURE"
            model_parms["Validado"] = "No"
            self.set_message(
                "No puedo crear el pedido sin validar y confirmar el resumen. "
                "Revisemos los datos."
            )
            return

        created_ids = []
        for index, pedido in enumerate(pedidos, start=1):
            try:
                created_result = self.createPedido(pedido)
                created = (
                    created_result.get("pedido")
                    if isinstance(created_result, dict)
                    else None
                )
                pedido_id = (
                    created.get("pedido_id")
                    if isinstance(created, dict)
                    else None
                )
                if pedido_id is None:
                    raise ValueError("Brain no devolvió el pedido_id.")
                created_ids.append(str(pedido_id))
            except Exception as exc:
                if self.logger:
                    self.logger.error(
                        "Error creando pedido %s de %s: %s",
                        index,
                        len(pedidos),
                        exc,
                    )
                ids_text = ", ".join(created_ids)
                if ids_text:
                    message = (
                        f"Se crearon los pedidos {ids_text}, pero no pude confirmar "
                        f"el pedido {index} de {len(pedidos)}. No volveré a enviarlos "
                        "automáticamente para evitar duplicados. Comprueba el historial."
                    )
                else:
                    message = (
                        f"No pude confirmar la creación del pedido {index}. Brain "
                        "podría haberlo recibido; no lo reenviaré automáticamente "
                        "para evitar duplicados. Comprueba el historial."
                    )
                model_parms["Estado"] = "PP_WAITING_REQUEST"
                model_parms["Validado"] = "No"
                self.set_message(message)
                self.end_conversation()
                return

        if len(created_ids) == 1:
            self.set_message(
                f"Pedido {created_ids[0]} creado.",
                "Pedido creado.",
            )
        else:
            self.set_message(
                f"Se crearon {len(created_ids)} pedidos: "
                f"{', '.join(created_ids)}.",
                f"Se crearon {len(created_ids)} pedidos.",
            )

        if self.should_end_conversation_after_create(created_result):
            self.end_conversation()
            return

        model_parms["Pedido"] = []
        model_parms["Estado"] = "PP_WAITING_REQUEST"
        model_parms["Validado"] = "No"

    @staticmethod
    def _orders_total(orders):
        total = 0.0
        for order in orders:
            if not isinstance(order, dict):
                return None
            lines = order.get("Lineas")
            if not isinstance(lines, list):
                return None
            for group in lines:
                if not isinstance(group, dict):
                    return None
                feed_lines = group.get("LineasPienso")
                if not isinstance(feed_lines, list):
                    return None
                for line in feed_lines:
                    if not isinstance(line, dict):
                        return None
                    kilos = PedidoPiensoAgent._as_number(line.get("Kilos"))
                    if kilos is None:
                        return None
                    total += kilos
        return total

    @classmethod
    def _orders_list_equal(cls, first, second):
        return (
            isinstance(first, list)
            and isinstance(second, list)
            and len(first) == len(second)
            and all(cls._orders_equal(left, right) for left, right in zip(first, second))
        )

    @staticmethod
    def _merge_orders(orders):
        if not orders:
            return None
        merged = copy.deepcopy(orders[0])
        merged["Lineas"] = []
        shared_fields = ("Granja", "FechaPedido", "LoteGranja", "Observaciones")
        for order in orders:
            if any(order.get(field) != merged.get(field) for field in shared_fields):
                return None
            lines = order.get("Lineas")
            if not isinstance(lines, list):
                return None
            merged["Lineas"].extend(copy.deepcopy(lines))
        return merged

    @staticmethod
    def _pedido_total_decimal(pedido):
        return sum(
            (
                Decimal(str(line["Kilos"]))
                for group in pedido.get("Lineas", [])
                for line in group.get("LineasPienso", [])
            ),
            Decimal("0"),
        )

    def _minimum_split_count(self, pedido):
        total = self._pedido_total_decimal(pedido)
        count = int(
            (total / Decimal("27000")).to_integral_value(rounding=ROUND_CEILING)
        )
        kilos_by_silo = {}
        for group in pedido.get("Lineas", []):
            for line in group.get("LineasPienso", []):
                silo = str(line["Silo"])
                kilos_by_silo[silo] = (
                    kilos_by_silo.get(silo, Decimal("0"))
                    + Decimal(str(line["Kilos"]))
                )
        silos = self.brain_api["get_farm_silos"](pedido["Granja"]).get("silos", [])
        silo_by_code = {str(silo.get("Silo")): silo for silo in silos}
        for silo_code, kilos in kilos_by_silo.items():
            silo = silo_by_code.get(silo_code)
            capacity = self._as_number(silo.get("Capacidad")) if silo else None
            if capacity is None or capacity <= 0:
                return None
            count = max(
                count,
                int(
                    (
                        kilos / Decimal(str(capacity))
                    ).to_integral_value(rounding=ROUND_CEILING)
                ),
            )
        if total < Decimal(count * 5000):
            return None
        return count

    @staticmethod
    def _quantity_from_decimal(value):
        if value == value.to_integral_value():
            return int(value)
        return float(value)

    def _split_pedido(self, pedido):
        count = self._minimum_split_count(pedido)
        if count is None:
            return []
        if count <= 1:
            return [copy.deepcopy(pedido)]

        orders = []
        for _ in range(count):
            child = copy.deepcopy(pedido)
            child["Lineas"] = []
            orders.append(child)

        for group in pedido["Lineas"]:
            for line in group["LineasPienso"]:
                quantity = Decimal(str(line["Kilos"]))
                share = quantity / count
                allocated = Decimal("0")
                for order_index, child in enumerate(orders):
                    amount = (
                        quantity - allocated
                        if order_index == count - 1
                        else share
                    )
                    allocated += amount
                    if amount <= 0:
                        continue
                    child_group = next(
                        (
                            item for item in child["Lineas"]
                            if item.get("Pienso") == group.get("Pienso")
                        ),
                        None,
                    )
                    if child_group is None:
                        child_group = {
                            "Pienso": group["Pienso"],
                            "LineasPienso": [],
                        }
                        child["Lineas"].append(child_group)
                    child_group["LineasPienso"].append({
                        "Kilos": self._quantity_from_decimal(amount),
                        "Silo": line["Silo"],
                    })

        return orders

    @staticmethod
    def _format_kilos(value):
        if float(value).is_integer():
            return f"{int(value):,}".replace(",", ".")
        return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def _with_farm_summary(self, message):
        if not self.last_farm_summary:
            return message
        return f"{message} {self.last_farm_summary}"

    def _set_pedido_confirmation_message(self, orders):
        total = self._orders_total(orders) or 0
        farm_code = orders[0].get("Granja", "")
        summary = self.last_farm_summary
        if len(orders) == 1:
            text = (
                f"Pedido validado para la granja {farm_code}: "
                f"{self._format_kilos(total)} kg."
            )
            voice = f"Pedido validado: {self._format_kilos(total)} kilos."
        else:
            per_order = "; ".join(
                f"pedido {index}: {self._format_kilos(self._orders_total([order]) or 0)} kg"
                for index, order in enumerate(orders, start=1)
            )
            text = (
                f"Pedido validado para la granja {farm_code}. He dividido el total "
                f"de {self._format_kilos(total)} kg en {len(orders)} pedidos: "
                f"{per_order}."
            )
            voice = (
                f"He dividido {self._format_kilos(total)} kilos en "
                f"{len(orders)} pedidos."
            )
        if summary:
            text = f"{summary} {text}"
        self.set_message(
            f"{text} ¿Confirmas {'todos los pedidos' if len(orders) > 1 else 'el pedido'}?",
            f"{voice} ¿Confirmas?",
        )

    @classmethod
    def _parse_day_number(cls, value):
        normalized = cls._normalise_match_text(value)
        match = re.fullmatch(r"(?:dia|eldia)?(\d{1,2})", normalized)
        if match:
            day = int(match.group(1))
            return day if 1 <= day <= 31 else None
        return None

    @classmethod
    def _requested_delivery_date(cls, date_text, user_text, today):
        candidate = str(date_text or "").strip()
        for date_format in ("%Y%m%d", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(candidate, date_format).date()
            except ValueError:
                pass

        normalized_user = unicodedata.normalize("NFKD", str(user_text or "").casefold())
        normalized_user = "".join(
            char for char in normalized_user if not unicodedata.combining(char)
        )
        normalized_candidate = cls._normalise_match_text(candidate)
        if normalized_candidate not in {"hoy", "manana", "pasadomanana"}:
            if re.search(r"\bpasado\s+manana\b", normalized_user):
                normalized_candidate = "pasadomanana"
            elif re.search(r"\bmanana\b", normalized_user):
                normalized_candidate = "manana"
            elif re.search(r"\bhoy\b", normalized_user):
                normalized_candidate = "hoy"
        if normalized_candidate in {"hoy", "manana"}:
            return today + timedelta(days=1 if normalized_candidate == "manana" else 0)
        if normalized_candidate == "pasadomanana":
            return today + timedelta(days=2)

        day = cls._parse_day_number(candidate)
        if day is None:
            match = re.search(
                r"\b(?:para\s+)?(?:el\s+)?dia\s+(\d{1,2})\b",
                normalized_user,
            )
            if match:
                day = int(match.group(1))
        if day is None or day < 1 or day > 31:
            return None

        year, month = today.year, today.month
        while True:
            try:
                result = datetime(year, month, day).date()
            except ValueError:
                result = None
            if result is not None and result >= today:
                return result
            month += 1
            if month == 13:
                month = 1
                year += 1

    @classmethod
    def calculate_delivery_date(cls, date_text="", user_text="", now=None):
        now = now or spain_now()
        today = now.date()
        before_cutoff = now.timetz().replace(tzinfo=None) < time(13, 0)
        requested = cls._requested_delivery_date(date_text, user_text, today)

        if not requested:
            if str(date_text or "").strip():
                normalized = cls._normalise_match_text(date_text)
                if normalized not in {"hoy", "manana", "pasadomanana"}:
                    raise ValueError(
                        "La fecha del pedido no tiene un formato válido "
                        "(AAAAMMDD)."
                    )
            if cls._parse_day_number(date_text) is None:
                normalized_user = unicodedata.normalize(
                    "NFKD", str(user_text or "").casefold()
                )
                normalized_user = "".join(
                    char for char in normalized_user
                    if not unicodedata.combining(char)
                )
                if re.search(r"\bdia\s+\d{1,2}\b", normalized_user):
                    raise ValueError("El día indicado no es una fecha válida.")

        if requested is None:
            if today.weekday() == 4:
                requested = today + timedelta(days=3 if before_cutoff else 4)
            else:
                requested = today + timedelta(days=1 if before_cutoff else 2)
                while requested.weekday() >= 5:
                    requested += timedelta(days=1)
            return requested

        if requested.weekday() >= 5:
            next_monday = requested + timedelta(days=7 - requested.weekday())
            requested = next_monday + timedelta(days=0 if before_cutoff else 1)
        return requested

    def _farm_program_summary(self, farm_code, program_type, rows, feeds):
        if program_type != "ENGORDE":
            return ""
        stages = sorted(
            {
                stage for stage in (self._as_int(row.get("Etapa")) for row in rows)
                if stage is not None
            }
        )
        if not stages:
            return ""
        rows_by_stage = {
            stage: [row for row in rows if self._as_int(row.get("Etapa")) == stage]
            for stage in stages
        }
        current_stage = max(
            (
                stage for stage, stage_rows in rows_by_stage.items()
                if any((self._as_number(row.get("Real")) or 0) > 0 for row in stage_rows)
            ),
            default=stages[0],
        )
        feed_by_code = {str(feed.get("Pienso")): feed for feed in feeds}
        primary_rows = [
            row for row in rows_by_stage.get(current_stage, [])
            if feed_by_code.get(str(row.get("Pienso")), {}).get("Principal") is not False
        ]
        if not primary_rows:
            return f"Granja {farm_code}: etapa actual {current_stage}."
        row = primary_rows[0]
        planned = self._as_number(row.get("Prevista"))
        real = self._as_number(row.get("Real"))
        pending = max(0.0, planned - real) if planned is not None and real is not None else None
        result = (
            f"Granja {farm_code}: etapa actual {current_stage}, "
            f"pienso principal {row.get('Pienso')}."
        )
        if pending is not None:
            result += f" Pendiente: {self._format_kilos(pending)} kg."
        return result

    def validatePedido(self, pedido, allow_large=False):
        self.last_farm_summary = ""
        if not isinstance(pedido, dict):
            return False, "No he podido leer el pedido. Indica de nuevo los datos."

        farm_input = pedido.get("Granja")
        if not isinstance(farm_input, str) or not farm_input.strip():
            return False, "¿De qué granja quieres hacer el pedido?"

        farm_records = self.brain_api["get_farms"]().get("farms", [])
        farm_matches = self._find_matches(
            farm_input, farm_records, ("Granja", "Nombre", "Localidad")
        )
        if len(farm_matches) != 1:
            if farm_matches:
                options = ", ".join(
                    f"{farm['Granja']} ({farm['Nombre']})" for farm in farm_matches
                )
                return False, f"He encontrado varias granjas: {options}. ¿Cuál eliges?"
            return False, "No encuentro esa granja. Indica su código o nombre."

        farm_code = str(farm_matches[0]["Granja"])
        pedido["Granja"] = farm_code
        farm = self.brain_api["get_farm"](farm_code).get("farm")
        if not isinstance(farm, dict) or farm.get("Vigente") is not True:
            return False, "La granja no existe o no está vigente. Indica otra granja."

        program = self.brain_api["get_farm_program"](farm_code).get("program", {})
        program_type = str(
            program.get("program_type") or farm.get("TipoGranja") or ""
        ).strip().upper()
        program_rows = program.get("rows", [])
        feeds = self.brain_api["get_piensos"]().get("piensos", [])
        if program_type not in {"MADRES", "ENGORDE"} or not program_rows:
            return False, "No he podido obtener un programa válido para esta granja."
        self.last_farm_summary = self._farm_program_summary(
            farm_code, program_type, program_rows, feeds
        )

        date_text = pedido.get("FechaPedido")
        try:
            pedido["FechaPedido"] = self.calculate_delivery_date(
                date_text,
                self.userMessageText,
            ).strftime("%Y%m%d")
        except ValueError as exc:
            return False, str(exc)

        lots = self.brain_api["get_farm_lots"](farm_code).get("lots", [])
        active_lots = [lot for lot in lots if lot.get("Estado") is True]
        if not active_lots:
            return False, "La granja no tiene lotes activos para hacer el pedido."
        lot_input = str(pedido.get("LoteGranja") or "").strip()
        if not lot_input and len(active_lots) == 1:
            selected_lot = active_lots[0]
        else:
            lot_matches = self._find_matches(lot_input, active_lots, ("Lote",))
            if len(lot_matches) != 1:
                choices = ", ".join(str(lot["Lote"]) for lot in active_lots)
                return False, f"Elige un lote activo de la granja: {choices}."
            selected_lot = lot_matches[0]
        pedido["LoteGranja"] = str(selected_lot["Lote"])

        silos = self.brain_api["get_farm_silos"](farm_code).get("silos", [])

        order_lines = pedido.get("Lineas")
        if not isinstance(order_lines, list) or not order_lines:
            return False, "¿Qué tipo de pienso quieres pedir? Indica su nombre o código."

        kilos_by_silo = {}
        kilos_by_stage = {}
        secondary_kilos_by_feed = {}
        secondary_rows_by_feed = {}
        total_kilos = 0.0
        feeds_by_code = {str(feed.get("Pienso")): feed for feed in feeds}
        for feed_group in order_lines:
            if not isinstance(feed_group, dict):
                return False, "No he podido leer una línea del pedido. Revísala."
            feed_input = feed_group.get("Pienso")
            if not isinstance(feed_input, str) or not feed_input.strip():
                return False, "¿Qué tipo de pienso quieres incluir? Indica su nombre o código."
            feed_matches = self._find_matches(
                feed_input, feeds, ("Pienso", "Descripcion")
            )
            if len(feed_matches) != 1:
                if feed_matches:
                    options = ", ".join(
                        f"{feed['Pienso']} ({feed['Descripcion']})"
                        for feed in feed_matches
                    )
                    return False, f"Hay varios piensos posibles: {options}. ¿Cuál eliges?"
                return False, "No encuentro ese pienso en el catálogo. Indica otro."
            feed = feed_matches[0]
            feed_code = str(feed["Pienso"])
            feed_group["Pienso"] = feed_code
            is_secondary = feed.get("Principal") is False

            feed_stage = feed.get("Etapa")
            matching_rows = [
                row for row in program_rows
                if str(row.get("Pienso")) == feed_code
            ]
            if program_type == "MADRES" and feed_stage is not None:
                return False, "Este pienso no está disponible en una granja de madres."
            if program_type == "MADRES" and is_secondary:
                return False, "Los piensos secundarios no están disponibles en granjas de madres."
            if program_type == "ENGORDE":
                feed_stage = self._as_int(feed_stage)
                if feed_stage is None:
                    return False, "Este pienso no está disponible en una granja de engorde."
                matching_rows = [
                    row for row in matching_rows
                    if self._as_int(row.get("Etapa")) == feed_stage
                ]
                if not matching_rows:
                    return False, (
                        f"El pienso {feed_code} no está permitido "
                        f"en la etapa {feed_stage}."
                    )
                if is_secondary:
                    secondary_rows_by_feed[feed_code] = matching_rows

            feed_lines = feed_group.get("LineasPienso")
            if not isinstance(feed_lines, list) or not feed_lines:
                return False, f"Indica los kilos y el silo para el pienso {feed_code}."
            for line in feed_lines:
                if not isinstance(line, dict):
                    return False, "No he podido leer una línea de silo. Revísala."
                kilos_value = line.get("Kilos")
                if isinstance(kilos_value, bool):
                    return False, "Indica una cantidad válida de kilos."
                kilos = self._as_number(kilos_value)
                if kilos is None or kilos <= 0:
                    return False, "Cada línea debe tener una cantidad de kilos mayor que cero."

                silo_matches = self._find_matches(
                    line.get("Silo"), silos, ("Silo",)
                )
                if len(silo_matches) != 1:
                    if silo_matches:
                        choices = ", ".join(str(silo["Silo"]) for silo in silo_matches)
                        return False, f"Hay varios silos posibles: {choices}. ¿Cuál eliges?"
                    return False, "El silo indicado no pertenece a esta granja."
                silo = silo_matches[0]
                if str(silo.get("Granja")) != farm_code:
                    return False, "El silo indicado no pertenece a la granja del pedido."

                silo_code = str(silo["Silo"])
                line["Silo"] = silo_code
                line["Kilos"] = int(kilos) if kilos.is_integer() else kilos
                total_kilos += kilos
                kilos_by_silo[silo_code] = kilos_by_silo.get(silo_code, 0.0) + kilos
                if program_type == "MADRES":
                    if not any(
                        str(row.get("Silo")) == silo_code for row in matching_rows
                    ):
                        return False, (
                            f"El pienso {feed_code} no está permitido "
                            f"en el silo {silo_code}."
                        )
                else:
                    kilos_by_stage[feed_stage] = (
                        kilos_by_stage.get(feed_stage, 0.0) + kilos
                    )
                    if is_secondary:
                        secondary_kilos_by_feed[feed_code] = (
                            secondary_kilos_by_feed.get(feed_code, 0.0) + kilos
                        )

        if total_kilos < 5000 or (total_kilos > 27000 and not allow_large):
            return False, "El pedido debe tener entre 5.000 y 27.000 kg en total."

        if not allow_large:
            silos_by_code = {str(silo.get("Silo")): silo for silo in silos}
            for silo_code, kilos in kilos_by_silo.items():
                capacity = self._as_number(silos_by_code[silo_code].get("Capacidad"))
                if capacity is None or kilos > capacity:
                    return False, f"El pedido supera la capacidad del silo {silo_code}."

        for feed_code, kilos in secondary_kilos_by_feed.items():
            rows = secondary_rows_by_feed[feed_code]
            pending = 0.0
            for row in rows:
                planned = self._as_number(row.get("Prevista"))
                real = self._as_number(row.get("Real"))
                if planned is None or real is None:
                    return False, (
                        f"Faltan datos de consumo para el pienso secundario {feed_code}."
                    )
                pending += max(0.0, planned - real)
            if kilos > pending:
                return False, (
                    f"El pienso secundario {feed_code} supera los "
                    f"{pending:g} kg pendientes de su etapa."
                )

        if program_type == "ENGORDE":
            stages = sorted(
                {
                    stage for stage in
                    (self._as_int(row.get("Etapa")) for row in program_rows)
                    if stage is not None
                }
            )
            if not stages:
                return False, "El programa de engorde no tiene etapas válidas."
            rows_by_stage = {
                stage: [
                    row for row in program_rows
                    if self._as_int(row.get("Etapa")) == stage
                ]
                for stage in stages
            }
            primary_rows_by_stage = {
                stage: [
                    row for row in rows_by_stage[stage]
                    if feeds_by_code.get(str(row.get("Pienso")), {}).get("Principal")
                    is not False
                ] or rows_by_stage[stage]
                for stage in stages
            }
            current_stage = max(
                (
                    stage for stage, rows in rows_by_stage.items()
                    if any(
                        (self._as_number(row.get("Real")) or 0) > 0
                        for row in rows
                    )
                ),
                default=stages[0],
            )
            last_stage = stages[-1]
            for feed_group in order_lines:
                feed = next(
                    record for record in feeds
                    if str(record.get("Pienso")) == str(feed_group["Pienso"])
                )
                if (
                    self._as_int(feed.get("Etapa")) == last_stage
                    and feed.get("Medicado") is True
                ):
                    return False, "No se permite pienso medicado en la última etapa."

            for stage, kilos in kilos_by_stage.items():
                if stage < current_stage:
                    return False, (
                        f"No se puede pedir pienso de la etapa {stage}; "
                        f"la granja está en la etapa {current_stage}."
                    )
                rows = primary_rows_by_stage.get(stage, [])
                if not rows:
                    return False, f"No hay datos de programa para la etapa {stage}."
                row = rows[0]
                real = self._as_number(row.get("Real"))
                planned = self._as_number(row.get("Prevista"))
                deviation = self._as_number(row.get("Desvio"))
                if real is None or planned is None or deviation is None:
                    return False, f"Faltan datos de validación para la etapa {stage}."
                maximum = planned * (1 + deviation / 100)
                if real + kilos > maximum:
                    return False, f"Los kilos superan el máximo permitido de la etapa {stage}."

            final_requested_stage = max(kilos_by_stage, default=current_stage)
            for stage in range(current_stage + 1, final_requested_stage + 1):
                previous_rows = primary_rows_by_stage.get(stage - 1, [])
                if not previous_rows:
                    return False, f"No hay datos de programa para la etapa {stage - 1}."
                previous = previous_rows[0]
                real = self._as_number(previous.get("Real"))
                planned = self._as_number(previous.get("Prevista"))
                lower_deviation = self._as_number(previous.get("DesvioInf"))
                if real is None or planned is None or lower_deviation is None:
                    return False, f"Faltan datos de validación para la etapa {stage - 1}."
                minimum = planned * (1 - lower_deviation / 100)
                if real + kilos_by_stage.get(stage - 1, 0.0) < minimum:
                    return False, (
                        f"Para pedir pienso de la etapa {stage}, deben alcanzarse "
                        f"{minimum:g} kg en la etapa {stage - 1}."
                    )

        if total_kilos.is_integer():
            total_kilos = int(total_kilos)
        return True, ""

    @classmethod
    def _orders_equal(cls, first, second):
        def normalise(order):
            if not isinstance(order, dict) or not isinstance(order.get("Lineas"), list):
                return None

            grouped_lines = {}
            for feed_group in order["Lineas"]:
                if not isinstance(feed_group, dict):
                    return None
                feed_code = str(feed_group.get("Pienso") or "").strip()
                lines = feed_group.get("LineasPienso")
                if not feed_code or not isinstance(lines, list):
                    return None
                for line in lines:
                    if not isinstance(line, dict):
                        return None
                    kilos = cls._as_number(line.get("Kilos"))
                    silo = str(line.get("Silo") or "").strip()
                    if kilos is None or not silo:
                        return None
                    key = (feed_code, silo)
                    grouped_lines[key] = grouped_lines.get(key, 0.0) + kilos

            return (
                str(order.get("Granja") or "").strip(),
                str(order.get("FechaPedido") or "").strip(),
                str(order.get("LoteGranja") or "").strip(),
                str(order.get("Observaciones") or "").strip(),
                tuple(sorted(grouped_lines.items())),
            )

        normalized_first = normalise(first)
        return normalized_first is not None and normalized_first == normalise(second)

    @staticmethod
    def _parse_date(value):
        try:
            return datetime.strptime(value, "%Y%m%d")
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _is_explicit_confirmation(text):
        normalized = unicodedata.normalize("NFKD", str(text or "").casefold())
        normalized = "".join(
            char for char in normalized if not unicodedata.combining(char)
        )
        normalized = " ".join(
            "".join(char if char.isalnum() else " " for char in normalized).split()
        )
        return normalized in {
            "si",
            "si confirmo",
            "si confirmo el pedido",
            "si adelante",
            "si hazlo",
            "si correcto",
            "si perfecto",
            "si por favor",
            "si esta bien",
            "vale",
            "vale adelante",
            "de acuerdo",
            "de acuerdo confirmo",
            "confirmo",
            "confirmado",
            "adelante",
            "correcto",
            "perfecto",
            "claro",
            "claro que si",
            "ok",
            "okay",
            "hazlo",
            "confirmar",
            "por supuesto",
        }

    @staticmethod
    def _normalise_match_text(value):
        text = unicodedata.normalize("NFKD", str(value or ""))
        text = "".join(char for char in text if not unicodedata.combining(char))
        text = "".join(char for char in text.casefold() if char.isalnum())
        for prefix in ("granja", "pienso", "silo", "lote"):
            if text.startswith(prefix):
                return text[len(prefix):]
        return text

    @classmethod
    def _find_matches(cls, query, records, fields):
        normalized_query = cls._normalise_match_text(query)
        if not normalized_query:
            return []

        exact_matches = []
        scored_matches = []
        for record in records:
            aliases = [
                cls._normalise_match_text(record.get(field))
                for field in fields
                if record.get(field) is not None
            ]
            if normalized_query in aliases:
                exact_matches.append(record)
                continue
            if normalized_query.isdigit() and any(
                alias.isdigit() and int(alias) == int(normalized_query)
                for alias in aliases
            ):
                exact_matches.append(record)
                continue
            score = max(
                (SequenceMatcher(None, normalized_query, alias).ratio() for alias in aliases),
                default=0.0,
            )
            scored_matches.append((score, record))

        if exact_matches:
            return exact_matches
        scored_matches.sort(key=lambda result: result[0], reverse=True)
        if not scored_matches or scored_matches[0][0] < 0.86:
            return []
        highest_score = scored_matches[0][0]
        return [
            record for score, record in scored_matches
            if highest_score - score < 0.05
        ]

    @staticmethod
    def _as_number(value):
        if isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    @classmethod
    def _as_int(cls, value):
        number = cls._as_number(value)
        return int(number) if number is not None and number.is_integer() else None
        

    def handle_info_state(self, estado):
        model_parms = self.chatGPTResponse["ModelParms"]
        orders = model_parms.get("Pedido")
        pedido = orders[0] if isinstance(orders, list) and orders else None
        previous_parms = self.prevState.get("ModelParms", {})
        previous_orders = (
            previous_parms.get("Pedido")
            if isinstance(previous_parms, dict)
            else None
        )
        previous_pedido = (
            previous_orders[0]
            if isinstance(previous_orders, list)
            and previous_orders
            and isinstance(previous_orders[0], dict)
            else None
        )
        if not isinstance(pedido, dict) and previous_pedido is not None:
            pedido = copy.deepcopy(previous_pedido)
            model_parms["Pedido"] = [pedido]
        elif isinstance(pedido, dict) and previous_pedido is not None:
            for field in (
                "Granja",
                "FechaPedido",
                "LoteGranja",
                "Lineas",
                "Observaciones",
            ):
                if not pedido.get(field) and previous_pedido.get(field):
                    pedido[field] = copy.deepcopy(previous_pedido[field])

        model_parms["Validado"] = "No"
        model_parms["Estado"] = "PP_CAPTURE" if isinstance(pedido, dict) else "PP_WAITING_REQUEST"

        if estado == "PP_INFO_FARMS":
            farms = self.brain_api["get_farms"]().get("farms", [])
            if not farms:
                self.set_message("No hay granjas vigentes disponibles.")
                return
            displayed_farms = farms[:5]
            farm_names = [
                f"{farm.get('Granja', '')}: {farm.get('Nombre', '')}".strip(": ")
                for farm in displayed_farms
            ]
            message = "Granjas disponibles: " + "; ".join(farm_names)
            if len(farms) > len(displayed_farms):
                message += f". Hay {len(farms)} en total."
            self.set_message(message, f"Hay {len(farms)} granjas disponibles.")
            return

        if estado == "PP_INFO_FEEDS":
            feeds = self.brain_api["get_piensos"]().get("piensos", [])
            if not feeds:
                self.set_message("No hay piensos disponibles en el catálogo.")
                return
            descriptions = []
            for feed in feeds[:5]:
                code = str(feed.get("Pienso") or "").strip()
                description = str(feed.get("Descripcion") or "").strip()
                stage = self._as_int(feed.get("Etapa"))
                if stage is None:
                    kind = "MADRES"
                else:
                    kind = f"ENGORDE, etapa {stage}"
                role = "principal" if feed.get("Principal") is not False else "secundario"
                descriptions.append(
                    f"{code} ({description}), {kind}, {role}"
                )
            message = "Piensos disponibles: " + "; ".join(descriptions)
            if len(feeds) > len(descriptions):
                message += f". Hay {len(feeds)} en total."
            self.set_message(
                message,
                f"Hay {len(feeds)} piensos disponibles en el catálogo.",
            )
            return

        if estado == "PP_INFO_PEDIDO":
            if not isinstance(pedido, dict):
                self.set_message("Aún no hay un pedido en curso.")
                return
            feed_groups = pedido.get("Lineas")
            if not isinstance(feed_groups, list):
                feed_groups = []
            summary_lines = []
            total_kilos = 0.0
            for feed_group in feed_groups:
                if not isinstance(feed_group, dict):
                    continue
                feed_code = str(feed_group.get("Pienso") or "").strip()
                feed_lines = feed_group.get("LineasPienso")
                if not isinstance(feed_lines, list):
                    continue
                for line in feed_lines:
                    if not isinstance(line, dict):
                        continue
                    kilos = self._as_number(line.get("Kilos"))
                    if kilos is None:
                        continue
                    total_kilos += kilos
                    summary_lines.append(
                        f"{feed_code}: {kilos:g} kg, silo {line.get('Silo', '')}"
                    )
            if not summary_lines:
                self.set_message("El pedido aún no tiene líneas completas.")
                return
            message = (
                f"Pedido para la granja {pedido.get('Granja', 'sin indicar')}, "
                f"{total_kilos:g} kg: " + "; ".join(summary_lines[:5])
            )
            if len(summary_lines) > 5:
                message += f". Hay {len(summary_lines)} líneas."
            self.set_message(message, f"El pedido suma {total_kilos:g} kilos.")
            return

        if estado not in {"PP_INFO_SILOS", "PP_INFO_PROGRAM"}:
            self.set_message("No reconozco esa consulta informativa.")
            return

        farm_input = pedido.get("Granja") if isinstance(pedido, dict) else ""
        if not farm_input:
            self.set_message("Indica primero la granja para consultar sus silos o programa.")
            return
        farms = self.brain_api["get_farms"]().get("farms", [])
        farm_matches = self._find_matches(
            farm_input, farms, ("Granja", "Nombre", "Localidad")
        )
        if len(farm_matches) != 1:
            self.set_message(
                "No encuentro una única granja vigente. Indica su código o nombre."
            )
            return

        farm_code = str(farm_matches[0]["Granja"])
        pedido["Granja"] = farm_code
        farm = self.brain_api["get_farm"](farm_code).get("farm")
        if not isinstance(farm, dict) or farm.get("Vigente") is not True:
            self.set_message("La granja no existe o no está vigente.")
            return

        if estado == "PP_INFO_SILOS":
            silos = self.brain_api["get_farm_silos"](farm_code).get("silos", [])
            if not silos:
                self.set_message(f"La granja {farm_code} no tiene silos disponibles.")
                return
            descriptions = [
                f"silo {silo.get('Silo')}: capacidad {silo.get('Capacidad')} kg"
                for silo in silos[:5]
            ]
            message = f"Silos de la granja {farm_code}: " + "; ".join(descriptions)
            if len(silos) > len(descriptions):
                message += f". Hay {len(silos)} en total."
            self.set_message(message, f"La granja tiene {len(silos)} silos.")
            return

        program = self.brain_api["get_farm_program"](farm_code).get("program", {})
        program_type = str(program.get("program_type") or "desconocido").upper()
        rows = program.get("rows", [])
        if not rows:
            self.set_message(f"No hay un programa disponible para la granja {farm_code}.")
            return
        if program_type == "MADRES":
            descriptions = [
                f"{row.get('Pienso')} en silo {row.get('Silo')}"
                for row in rows[:5]
            ]
        else:
            descriptions = [
                f"etapa {row.get('Etapa')}: {row.get('Pienso')}, "
                f"previstos {row.get('Prevista')} kg, reales {row.get('Real')} kg"
                for row in rows[:5]
            ]
        message = (
            f"Programa {program_type} de la granja {farm_code}: "
            + "; ".join(descriptions)
        )
        summary = self._farm_program_summary(
            farm_code, program_type, rows, self.brain_api["get_piensos"]().get("piensos", [])
        )
        if summary:
            message = f"{summary} {message}"
        if len(rows) > len(descriptions):
            message += f". Hay {len(rows)} líneas."
        self.set_message(message, f"Programa {program_type}.")

    def createPedido(self, pedido):
        lines = []
        for pienso in pedido["Lineas"]:
            for linea in pienso["LineasPienso"]:
                kilos = float(linea["Kilos"])
                if kilos.is_integer():
                    kilos = int(kilos)
                lines.append(
                    {
                        "pienso": pienso["Pienso"],
                        "kilos": kilos,
                        "silo": linea["Silo"],
                    }
                )

        return self.brain_api["create_pedido"](
            granja=pedido["Granja"],
            fecha_pedido=pedido["FechaPedido"],
            lote_granja=pedido["LoteGranja"],
            lines=lines,
            observaciones=pedido.get("Observaciones", ""),
        )

    def should_end_conversation_after_create(self, created_result):
        return False


    def set_message(self, message_text, message_voice=None):
        self.chatGPTResponse["Message_text"] = message_text
        self.chatGPTResponse["Message_voice"] = message_voice or message_text

    def build_result(self):
        reply_text = (self.chatGPTResponse.get("Message_text") or "").strip()
        reply_voice = (self.chatGPTResponse.get("Message_voice") or reply_text).strip()
        return {
            "reply": reply_text or "No tengo una respuesta valida ahora mismo.",
            "voice_reply": reply_voice or reply_text,
            "delete_conversation": self.delete_conversation_requested,
            "agent_state": self.chatGPTResponse,
        }
