import copy
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent


def feed_group(code, lines):
    return {
        "Pienso": code,
        "LineasPienso": [
            {"Kilos": kilos, "Silo": silo}
            for kilos, silo in lines
        ],
    }


def make_order(lines=None, farm="0001", lot="03"):
    if lines is None:
        lines = [feed_group("CC31", [(10000, "1")])]
    return {
        "Granja": farm,
        "FechaPedido": "20261201",
        "LoteGranja": lot,
        "Lineas": copy.deepcopy(lines),
        "Observaciones": "",
    }


def llm_response(state, orders):
    return {
        "ModelName": "PedidoPienso",
        "ModelParms": {
            "Estado": state,
            "Validado": "Si",
            "Pedido": copy.deepcopy(orders),
        },
        "Message_text": "",
        "Message_voice": "",
    }


class FakePedidoBrain:
    def __init__(self):
        self.farm = {
            "Granja": "0001",
            "Nombre": "Granja 1",
            "Localidad": "Lleida",
            "TipoGranja": "MADRES",
            "Vigente": True,
        }
        self.farms = [self.farm]
        self.lots = [
            {"Granja": "0001", "Lote": "03", "Estado": True},
            {"Granja": "0001", "Lote": "04", "Estado": False},
        ]
        self.silos = [
            {"Granja": "0001", "Silo": 1, "Capacidad": 30000},
            {"Granja": "0001", "Silo": 2, "Capacidad": 30000},
        ]
        self.feeds = [
            {
                "Pienso": "CC-31",
                "Descripcion": "Crecimiento engorde",
                "Principal": True,
                "Etapa": None,
                "Medicado": False,
            },
            {
                "Pienso": "CC-32",
                "Descripcion": "Crecimiento avanzado",
                "Principal": True,
                "Etapa": None,
                "Medicado": False,
            },
        ]
        self.program = {
            "program_type": "MADRES",
            "rows": [
                {"Pienso": "CC-31", "Silo": 1},
                {"Pienso": "CC-31", "Silo": 2},
                {"Pienso": "CC-32", "Silo": 1},
                {"Pienso": "CC-32", "Silo": 2},
            ],
        }
        self.created_orders = []
        self.create_attempts = []
        self.fail_on_create_attempt = None

    def api(self):
        return {
            "get_farms": self.get_farms,
            "get_farm": self.get_farm,
            "get_farm_lots": self.get_farm_lots,
            "get_farm_silos": self.get_farm_silos,
            "get_farm_program": self.get_farm_program,
            "get_piensos": self.get_piensos,
            "create_pedido": self.create_pedido,
        }

    def get_farms(self):
        return {"farms": copy.deepcopy(self.farms)}

    def get_farm(self, code):
        farm = next(
            (item for item in self.farms if str(item["Granja"]) == str(code)),
            None,
        )
        return {"farm": copy.deepcopy(farm)}

    def get_farm_lots(self, code):
        return {"lots": copy.deepcopy(self.lots)}

    def get_farm_silos(self, code):
        return {"silos": copy.deepcopy(self.silos)}

    def get_farm_program(self, code):
        return {"program": copy.deepcopy(self.program)}

    def get_piensos(self):
        return {"piensos": copy.deepcopy(self.feeds)}

    def create_pedido(self, **payload):
        self.create_attempts.append(copy.deepcopy(payload))
        if self.fail_on_create_attempt == len(self.create_attempts):
            raise RuntimeError("Brain unavailable")
        self.created_orders.append(copy.deepcopy(payload))
        return {"pedido": {"pedido_id": 320 + len(self.created_orders)}}


class PedidoPiensoDeliveryDateTests(unittest.TestCase):
    timezone = ZoneInfo("Europe/Madrid")

    def test_default_delivery_date_uses_cutoff_and_friday_exception(self):
        before_cutoff = datetime(2026, 11, 27, 12, 59, tzinfo=self.timezone)
        after_cutoff = datetime(2026, 11, 27, 13, 0, tzinfo=self.timezone)

        self.assertEqual(
            PedidoPiensoAgent.calculate_delivery_date(now=before_cutoff).strftime("%Y%m%d"),
            "20261130",
        )
        self.assertEqual(
            PedidoPiensoAgent.calculate_delivery_date(now=after_cutoff).strftime("%Y%m%d"),
            "20261201",
        )

    def test_default_delivery_date_moves_weekends_to_next_business_day(self):
        now = datetime(2026, 11, 26, 13, 30, tzinfo=self.timezone)

        result = PedidoPiensoAgent.calculate_delivery_date(now=now)

        self.assertEqual(result.strftime("%Y%m%d"), "20261130")

    def test_explicit_weekend_date_adjustment_depends_on_cutoff(self):
        before_cutoff = datetime(2026, 11, 27, 12, 0, tzinfo=self.timezone)
        after_cutoff = datetime(2026, 11, 27, 13, 0, tzinfo=self.timezone)

        self.assertEqual(
            PedidoPiensoAgent.calculate_delivery_date(
                "20261128", now=before_cutoff
            ).strftime("%Y%m%d"),
            "20261130",
        )
        self.assertEqual(
            PedidoPiensoAgent.calculate_delivery_date(
                "20261128", now=after_cutoff
            ).strftime("%Y%m%d"),
            "20261201",
        )

    def test_day_of_month_uses_next_occurrence_and_weekday_dates_are_preserved(self):
        now = datetime(2026, 11, 28, 10, 0, tzinfo=self.timezone)

        self.assertEqual(
            PedidoPiensoAgent.calculate_delivery_date(
                "25", "pedido para el día 25", now
            ).strftime("%Y%m%d"),
            "20261225",
        )
        self.assertEqual(
            PedidoPiensoAgent.calculate_delivery_date(
                "20261204", now=now
            ).strftime("%Y%m%d"),
            "20261204",
        )

    def test_rejects_an_invalid_requested_day(self):
        now = datetime(2026, 11, 28, 10, 0, tzinfo=self.timezone)

        with self.assertRaises(ValueError):
            PedidoPiensoAgent.calculate_delivery_date(
                "32", "pedido para el día 32", now
            )


class PedidoPiensoValidationTests(unittest.TestCase):
    def setUp(self):
        self.brain = FakePedidoBrain()

    def validate(self, order):
        agent = PedidoPiensoAgent({"user_text": ""}, self.brain.api())
        return agent, agent.validatePedido(order)

    def test_accepts_one_farm_and_normalizes_official_farm_feed_and_silo_codes(self):
        order = make_order(farm="Granja 1")
        agent, (valid, message) = self.validate(order)

        self.assertTrue(valid, message)
        self.assertEqual(order["Granja"], "0001")
        self.assertEqual(order["Lineas"][0]["Pienso"], "CC-31")
        self.assertEqual(order["Lineas"][0]["LineasPienso"][0]["Silo"], "1")

    def test_rejects_more_than_one_order(self):
        agent = PedidoPiensoAgent({"user_text": ""}, self.brain.api())
        agent.set_llm_response(
            llm_response("PP_CAPTURE", [make_order(), make_order(farm="0002")])
        )

        agent.validateResponse()
        agent.processResponse()

        self.assertIn("un pedido", agent.chatGPTResponse["Message_text"].lower())
        self.assertEqual(self.brain.created_orders, [])

    def test_rejects_unknown_or_inactive_farms(self):
        unknown = make_order(farm="0009")
        _, (valid, message) = self.validate(unknown)
        self.assertFalse(valid)
        self.assertIn("No encuentro", message)

        self.brain.farm["Vigente"] = False
        inactive = make_order()
        _, (valid, message) = self.validate(inactive)
        self.assertFalse(valid)
        self.assertIn("no está vigente", message)

    def test_rejects_missing_active_lots_and_requires_a_choice_when_multiple_exist(self):
        self.brain.lots = []
        _, (valid, message) = self.validate(make_order())
        self.assertFalse(valid)
        self.assertIn("no tiene lotes activos", message)

        self.brain.lots = [
            {"Granja": "0001", "Lote": "03", "Estado": True},
            {"Granja": "0001", "Lote": "05", "Estado": True},
        ]
        _, (valid, message) = self.validate(make_order(lot=""))
        self.assertFalse(valid)
        self.assertIn("03", message)
        self.assertIn("05", message)

    def test_rejects_inactive_lot(self):
        _, (valid, message) = self.validate(make_order(lot="04"))
        self.assertFalse(valid)
        self.assertIn("Elige un lote activo", message)

    def test_rejects_nonexistent_and_foreign_silos(self):
        _, (valid, message) = self.validate(
            make_order(lines=[feed_group("CC-31", [(10000, "9")])])
        )
        self.assertFalse(valid)
        self.assertIn("no pertenece", message)

        self.brain.silos.append(
            {"Granja": "0002", "Silo": 9, "Capacidad": 30000}
        )
        _, (valid, message) = self.validate(
            make_order(lines=[feed_group("CC-31", [(10000, "9")])])
        )
        self.assertFalse(valid)
        self.assertIn("no pertenece a la granja del pedido", message)

    def test_aggregates_capacity_for_repeated_lines_to_the_same_silo(self):
        self.brain.silos[0]["Capacidad"] = 20000
        order = make_order(
            lines=[feed_group("CC-31", [(12000, "1"), (9000, "Silo 1")])]
        )

        _, (valid, message) = self.validate(order)

        self.assertFalse(valid)
        self.assertIn("capacidad del silo 1", message)

    def test_accepts_multiple_feeds_and_one_feed_split_across_silos(self):
        order = make_order(
            lines=[
                feed_group("CC31", [(3000, "1"), (3000, "2")]),
                feed_group("CC-32", [(4000, "2")]),
            ]
        )

        _, (valid, message) = self.validate(order)

        self.assertTrue(valid, message)
        self.assertEqual(
            [group["Pienso"] for group in order["Lineas"]],
            ["CC-31", "CC-32"],
        )
        self.assertEqual(
            [line["Kilos"] for line in order["Lineas"][0]["LineasPienso"]],
            [3000, 3000],
        )

    def test_madres_program_rejects_feed_not_allowed_in_the_selected_silo(self):
        self.brain.program["rows"] = [
            {"Pienso": "CC-31", "Silo": 2},
        ]
        order = make_order(lines=[feed_group("CC-31", [(10000, "1")])])

        _, (valid, message) = self.validate(order)

        self.assertFalse(valid)
        self.assertIn("no está permitido", message)

    def test_rejects_nonpositive_or_non_numeric_line_quantities(self):
        for value in (0, -1, "invalid", True):
            with self.subTest(value=value):
                order = make_order(
                    lines=[feed_group("CC-31", [(value, "1")])]
                )
                _, (valid, message) = self.validate(order)
                self.assertFalse(valid)
                self.assertTrue(message)

    def test_enforces_inclusive_order_total_limits(self):
        for value in (5000, 27000):
            with self.subTest(accepted=value):
                order = make_order(
                    lines=[feed_group("CC-31", [(value, "1")])]
                )
                _, (valid, message) = self.validate(order)
                self.assertTrue(valid, message)

        for value in (4999, 27001):
            with self.subTest(rejected=value):
                order = make_order(
                    lines=[feed_group("CC-31", [(value, "1")])]
                )
                _, (valid, message) = self.validate(order)
                self.assertFalse(valid)
                self.assertIn("entre 5.000 y 27.000", message)

    def test_rejects_invalid_delivery_date_format(self):
        order = make_order()
        order["FechaPedido"] = "20260230"

        _, (valid, message) = self.validate(order)

        self.assertFalse(valid)
        self.assertIn("AAAAMMDD", message)

    def test_defaults_missing_delivery_date(self):
        order = make_order()
        order["FechaPedido"] = ""

        _, (valid, message) = self.validate(order)

        self.assertTrue(valid, message)
        self.assertRegex(order["FechaPedido"], r"^\d{8}$")


class PedidoPiensoEngordeTests(unittest.TestCase):
    def setUp(self):
        self.brain = FakePedidoBrain()
        self.brain.farm["TipoGranja"] = "ENGORDE"
        self.brain.program = {
            "program_type": "ENGORDE",
            "rows": [
                {
                    "Pienso": "E1",
                    "Etapa": 1,
                    "Prevista": 20000,
                    "Real": 12000,
                    "DesvioInf": 10,
                    "Desvio": 20,
                },
                {
                    "Pienso": "S1",
                    "Etapa": 1,
                    "Prevista": 10000,
                    "Real": 2000,
                    "DesvioInf": 10,
                    "Desvio": 20,
                },
                {
                    "Pienso": "E2",
                    "Etapa": 2,
                    "Prevista": 20000,
                    "Real": 0,
                    "DesvioInf": 10,
                    "Desvio": 20,
                },
                {
                    "Pienso": "E3",
                    "Etapa": 3,
                    "Prevista": 20000,
                    "Real": 0,
                    "DesvioInf": 10,
                    "Desvio": 20,
                },
            ],
        }
        self.brain.feeds = [
            {
                "Pienso": "E1",
                "Descripcion": "Etapa uno",
                "Principal": True,
                "Etapa": 1,
                "Medicado": False,
            },
            {
                "Pienso": "S1",
                "Descripcion": "Complementario",
                "Principal": False,
                "Etapa": 1,
                "Medicado": False,
            },
            {
                "Pienso": "E2",
                "Descripcion": "Etapa dos",
                "Principal": True,
                "Etapa": 2,
                "Medicado": False,
            },
            {
                "Pienso": "E3",
                "Descripcion": "Etapa tres",
                "Principal": True,
                "Etapa": 3,
                "Medicado": True,
            },
        ]
        for silo in self.brain.silos:
            silo["Capacidad"] = 40000

    def validate(self, lines):
        agent = PedidoPiensoAgent({"user_text": ""}, self.brain.api())
        return agent.validatePedido(make_order(lines=lines))

    def test_allows_next_stage_once_previous_stage_minimum_is_reached(self):
        lines = [
            feed_group("E1", [(6000, "1")]),
            feed_group("E2", [(5000, "1")]),
        ]

        valid, message = self.validate(lines)

        self.assertTrue(valid, message)

    def test_rejects_next_stage_before_previous_stage_minimum(self):
        valid, message = self.validate([feed_group("E2", [(5000, "1")])])

        self.assertFalse(valid)
        self.assertIn("deben alcanzarse", message)

    def test_rejects_consumption_over_stage_maximum(self):
        valid, message = self.validate([feed_group("E1", [(12001, "1")])])

        self.assertFalse(valid)
        self.assertIn("máximo permitido", message)

    def test_rejects_feed_from_a_stage_before_current_stage(self):
        self.brain.program["rows"][2]["Real"] = 1000

        valid, message = self.validate([feed_group("E1", [(5000, "1")])])

        self.assertFalse(valid)
        self.assertIn("la granja está en la etapa 2", message)

    def test_rejects_medicated_feed_in_last_stage(self):
        valid, message = self.validate([feed_group("E3", [(5000, "1")])])

        self.assertFalse(valid)
        self.assertIn("pienso medicado", message)

    def test_rejects_feed_not_present_in_the_program_stage(self):
        self.brain.program["rows"] = [self.brain.program["rows"][0]]

        valid, message = self.validate([feed_group("E2", [(5000, "1")])])

        self.assertFalse(valid)
        self.assertIn("no está permitido", message)

    def test_rejects_madres_feed_in_engorde(self):
        self.brain.feeds[0]["Etapa"] = None

        valid, message = self.validate([feed_group("E1", [(5000, "1")])])

        self.assertFalse(valid)
        self.assertIn("granja de engorde", message)

    def test_allows_secondary_feed_only_up_to_its_stage_pending_amount(self):
        valid, message = self.validate([feed_group("S1", [(5000, "1")])])
        self.assertTrue(valid, message)

        valid, message = self.validate([feed_group("S1", [(8001, "1")])])
        self.assertFalse(valid)
        self.assertIn("pendientes", message)

    def test_reports_current_stage_primary_feed_and_pending_amount(self):
        order = make_order(lines=[])
        agent = PedidoPiensoAgent({"user_text": ""}, self.brain.api())
        agent.set_llm_response(llm_response("PP_CAPTURE", [order]))

        agent.validateResponse()

        self.assertIn("etapa actual 1", agent.chatGPTResponse["Message_text"])
        self.assertIn("pienso principal E1", agent.chatGPTResponse["Message_text"])
        self.assertIn("Pendiente: 8.000 kg", agent.chatGPTResponse["Message_text"])

    def test_rejects_secondary_feed_in_madres(self):
        self.brain.farm["TipoGranja"] = "MADRES"
        self.brain.program = {
            "program_type": "MADRES",
            "rows": [{"Pienso": "S1", "Silo": 1}],
        }
        self.brain.feeds = [
            {
                "Pienso": "S1",
                "Descripcion": "Complementario",
                "Principal": False,
                "Etapa": None,
                "Medicado": False,
            }
        ]

        valid, message = self.validate([feed_group("S1", [(5000, "1")])])

        self.assertFalse(valid)
        self.assertIn("secundarios", message)


class PedidoPiensoConversationTests(unittest.TestCase):
    def setUp(self):
        self.brain = FakePedidoBrain()

    def test_requires_confirmation_before_creating_and_creates_only_after_it(self):
        order = make_order()
        first = PedidoPiensoAgent({"user_text": "Haz el pedido"}, self.brain.api())
        first.set_llm_response(llm_response("PP_CAPTURE", [order]))

        first.validateResponse()
        first.processResponse()

        self.assertEqual(first.chatGPTResponse["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertEqual(self.brain.created_orders, [])

        second = PedidoPiensoAgent(
            {"user_text": "Sí, confirmo", "previous_state": first.chatGPTResponse},
            self.brain.api(),
        )
        second.set_llm_response(
            llm_response(
                "PP_CREATE",
                first.chatGPTResponse["ModelParms"]["Pedido"],
            )
        )
        second.validateResponse()
        second.processResponse()

        self.assertEqual(len(self.brain.created_orders), 1)
        self.assertEqual(self.brain.created_orders[0]["granja"], "0001")
        self.assertEqual(
            self.brain.created_orders[0]["lines"],
            [{"pienso": "CC-31", "kilos": 10000, "silo": "1"}],
        )

    def test_splits_large_order_balances_chunks_and_confirms_the_batch_once(self):
        order = make_order(lines=[feed_group("CC-31", [(28000, "1")])])
        first = PedidoPiensoAgent({"user_text": "Pide 28 toneladas"}, self.brain.api())
        first.set_llm_response(llm_response("PP_CAPTURE", [order]))

        first.validateResponse()
        first.processResponse()

        split_orders = first.chatGPTResponse["ModelParms"]["Pedido"]
        self.assertEqual(first.chatGPTResponse["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertEqual(len(split_orders), 2)
        self.assertEqual(
            [sum(line["Kilos"] for group in item["Lineas"] for line in group["LineasPienso"])
             for item in split_orders],
            [14000, 14000],
        )
        self.assertEqual(self.brain.create_attempts, [])
        self.assertIn("Confirmas todos los pedidos", first.chatGPTResponse["Message_text"])

        second = PedidoPiensoAgent(
            {
                "user_text": "Sí, confirmo",
                "previous_state": first.chatGPTResponse,
            },
            self.brain.api(),
        )
        second.set_llm_response(
            llm_response("PP_CREATE", split_orders)
        )
        second.validateResponse()
        second.processResponse()

        self.assertEqual(len(self.brain.created_orders), 2)
        self.assertIn("321, 322", second.chatGPTResponse["Message_text"])

    def test_splitting_accounts_for_silo_capacity_and_minimum_order_size(self):
        self.brain.silos[0]["Capacidad"] = 10000
        order = make_order(lines=[feed_group("CC-31", [(28000, "1")])])
        agent = PedidoPiensoAgent({"user_text": ""}, self.brain.api())
        agent.set_llm_response(llm_response("PP_CAPTURE", [order]))

        agent.validateResponse()

        split_orders = agent.chatGPTResponse["ModelParms"]["Pedido"]
        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertEqual(len(split_orders), 3)
        for split_order in split_orders:
            order_total = sum(
                line["Kilos"]
                for group in split_order["Lineas"]
                for line in group["LineasPienso"]
            )
            self.assertGreaterEqual(order_total, 5000)
            self.assertLessEqual(order_total, 27000)
            self.assertLessEqual(order_total, 10000)

    def test_rejects_split_when_silo_capacity_requires_subminimum_orders(self):
        self.brain.silos[0]["Capacidad"] = 5000
        order = make_order(lines=[feed_group("CC-31", [(28000, "1")])])
        agent = PedidoPiensoAgent({"user_text": ""}, self.brain.api())
        agent.set_llm_response(llm_response("PP_CAPTURE", [order]))

        agent.validateResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("mínimos", agent.chatGPTResponse["Message_text"])
        self.assertEqual(self.brain.created_orders, [])

    def test_reports_partial_batch_creation_and_does_not_retry(self):
        self.brain.fail_on_create_attempt = 2
        order = make_order(lines=[feed_group("CC-31", [(28000, "1")])])
        first = PedidoPiensoAgent({"user_text": ""}, self.brain.api())
        first.set_llm_response(llm_response("PP_CAPTURE", [order]))
        first.validateResponse()

        second = PedidoPiensoAgent(
            {
                "user_text": "Sí, confirmo",
                "previous_state": first.chatGPTResponse,
            },
            self.brain.api(),
        )
        second.set_llm_response(
            llm_response("PP_CREATE", first.chatGPTResponse["ModelParms"]["Pedido"])
        )
        second.validateResponse()
        second.processResponse()

        self.assertEqual(len(self.brain.create_attempts), 2)
        self.assertEqual(len(self.brain.created_orders), 1)
        self.assertIn("321", second.chatGPTResponse["Message_text"])
        self.assertTrue(second.build_result()["delete_conversation"])

    def test_lists_available_feeds_when_optional_query_is_requested(self):
        agent = PedidoPiensoAgent({"user_text": "¿Qué piensos hay?"}, self.brain.api())
        agent.set_llm_response(llm_response("PP_INFO_FEEDS", []))

        agent.validateResponse()
        agent.processResponse()

        self.assertIn("CC-31", agent.chatGPTResponse["Message_text"])
        self.assertIn("CC-32", agent.chatGPTResponse["Message_text"])

    def test_does_not_create_when_llm_requests_create_without_prior_confirmation(self):
        agent = PedidoPiensoAgent({"user_text": "Haz el pedido"}, self.brain.api())
        agent.set_llm_response(llm_response("PP_CREATE", [make_order()]))

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertEqual(self.brain.created_orders, [])

    def test_does_not_create_if_confirmed_order_was_modified(self):
        first = PedidoPiensoAgent({"user_text": "Haz el pedido"}, self.brain.api())
        first.set_llm_response(llm_response("PP_CAPTURE", [make_order()]))
        first.validateResponse()

        changed = make_order(lines=[feed_group("CC-31", [(12000, "1")])])
        second = PedidoPiensoAgent(
            {"user_text": "Sí", "previous_state": first.chatGPTResponse},
            self.brain.api(),
        )
        second.set_llm_response(llm_response("PP_CREATE", [changed]))
        second.validateResponse()
        second.processResponse()

        self.assertEqual(second.chatGPTResponse["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertEqual(self.brain.created_orders, [])

    def test_requires_an_explicit_confirmation_message(self):
        first = PedidoPiensoAgent({"user_text": "Haz el pedido"}, self.brain.api())
        first.set_llm_response(llm_response("PP_CAPTURE", [make_order()]))
        first.validateResponse()

        for user_text in ("no", "sí, pero cambia el silo"):
            with self.subTest(user_text=user_text):
                second = PedidoPiensoAgent(
                    {
                        "user_text": user_text,
                        "previous_state": first.chatGPTResponse,
                    },
                    self.brain.api(),
                )
                second.set_llm_response(
                    llm_response(
                        "PP_CREATE",
                        first.chatGPTResponse["ModelParms"]["Pedido"],
                    )
                )

                second.validateResponse()
                second.processResponse()

                self.assertEqual(self.brain.created_orders, [])
                self.assertEqual(
                    second.chatGPTResponse["ModelParms"]["Estado"], "PP_CONFIRM"
                )

    def test_exit_closes_conversation(self):
        agent = PedidoPiensoAgent({"user_text": "salir"}, self.brain.api())
        agent.set_llm_response(llm_response("PP_EXIT", []))

        agent.validateResponse()
        agent.processResponse()

        self.assertTrue(agent.build_result()["delete_conversation"])
