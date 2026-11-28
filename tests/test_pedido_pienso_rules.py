import copy
import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent


class PedidoPiensoRulesTests(unittest.TestCase):
    def setUp(self):
        self.farm = {
            "Granja": "0009",
            "Nombre": "Los Olivos",
            "TipoGranja": "MADRES",
            "Vigente": True,
        }
        self.farms = [self.farm]
        self.lots = [
            {"Granja": "0009", "Lote": "03", "Estado": True},
        ]
        self.silos = [
            {"Granja": "0009", "Silo": 1, "Capacidad": 30000},
            {"Granja": "0009", "Silo": 2, "Capacidad": 30000},
        ]
        self.feeds = [
            {
                "Pienso": "CC-31",
                "Descripcion": "Crecimiento madres",
                "Principal": True,
                "Medicado": False,
                "Etapa": None,
            },
            {
                "Pienso": "CC-32",
                "Descripcion": "Mantenimiento madres",
                "Principal": False,
                "Medicado": False,
                "Etapa": None,
            },
        ]
        self.program = {
            "program_type": "MADRES",
            "rows": [
                {"Pienso": "CC-31", "Silo": 1},
                {"Pienso": "CC-31", "Silo": 2},
                {"Pienso": "CC-32", "Silo": 2},
            ],
        }
        self.created = []

    def make_agent(self, previous_state=None):
        api = {
            "get_farms": lambda: {"farms": copy.deepcopy(self.farms)},
            "get_farm": lambda code: {
                "farm": copy.deepcopy(next(
                    (farm for farm in self.farms if farm["Granja"] == code),
                    {**self.farm, "Vigente": False},
                ))
            },
            "get_farm_lots": lambda code: {"lots": copy.deepcopy(self.lots)},
            "get_farm_silos": lambda code: {"silos": copy.deepcopy(self.silos)},
            "get_piensos": lambda: {"piensos": copy.deepcopy(self.feeds)},
            "get_farm_program": lambda code: {
                "program": copy.deepcopy(self.program)
            },
            "create_pedido": self.create_pedido,
        }
        payload = {"previous_state": previous_state} if previous_state else {}
        return PedidoPiensoAgent(payload, api)

    def create_pedido(self, **kwargs):
        self.created.append(kwargs)
        return {"pedido": {"pedido_id": 321}}

    def make_order(self, kilos=6000, farm="0009", lot="03", feed="CC-31", silo="1"):
        return {
            "Granja": farm,
            "FechaPedido": "20261128",
            "LoteGranja": lot,
            "Lineas": [
                {
                    "Pienso": feed,
                    "LineasPienso": [{"Kilos": kilos, "Silo": silo}],
                }
            ],
            "Observaciones": "",
        }

    def validate(self, order):
        return self.make_agent().validatePedido(copy.deepcopy(order))

    def test_accepts_multiple_feeds_and_splits_feed_across_silos(self):
        order = self.make_order()
        order["Lineas"] = [
            {
                "Pienso": "CC-31",
                "LineasPienso": [
                    {"Kilos": "3000", "Silo": "1"},
                    {"Kilos": "2000", "Silo": "2"},
                ],
            },
            {
                "Pienso": "CC-32",
                "LineasPienso": [{"Kilos": "1000", "Silo": "2"}],
            },
        ]

        valid, message = self.validate(order)

        self.assertTrue(valid, message)

    def test_resolves_names_to_official_farm_feed_and_silo_codes(self):
        order = self.make_order(farm="Los Olivos", feed="Crecimiento madres", silo="Silo 1")
        agent = self.make_agent()

        valid, message = agent.validatePedido(order)

        self.assertTrue(valid, message)
        self.assertEqual(order["Granja"], "0009")
        self.assertEqual(order["Lineas"][0]["Pienso"], "CC-31")
        self.assertEqual(order["Lineas"][0]["LineasPienso"][0]["Silo"], "1")

    def test_rejects_multiple_orders_and_ambiguous_farm_names(self):
        agent = self.make_agent()
        agent.set_llm_response(
            {
                "ModelName": "PedidoPienso",
                "ModelParms": {
                    "Pedido": [self.make_order(), self.make_order(farm="0008")],
                    "Estado": "PP_CONFIRM",
                    "Validado": "Si",
                },
                "Message_text": "",
                "Message_voice": "",
            }
        )
        agent.validateResponse()
        self.assertIn("un pedido", agent.chatGPTResponse["Message_text"].lower())

        self.farms.append(
            {
                "Granja": "0010",
                "Nombre": "Los Olivos",
                "TipoGranja": "MADRES",
                "Vigente": True,
            }
        )
        valid, message = self.validate(self.make_order(farm="Los Olivos"))
        self.assertFalse(valid)
        self.assertIn("varias granjas", message.lower())

    def test_rejects_nonexistent_and_inactive_farms(self):
        valid, message = self.validate(self.make_order(farm="No existe"))
        self.assertFalse(valid)
        self.assertIn("granja", message.lower())

        self.farm["Vigente"] = False
        valid, message = self.validate(self.make_order())
        self.assertFalse(valid)
        self.assertIn("vigente", message.lower())

    def test_requires_an_active_and_unambiguous_lot(self):
        self.lots = []
        valid, message = self.validate(self.make_order())
        self.assertFalse(valid)
        self.assertIn("lotes activos", message.lower())

        self.lots = [
            {"Granja": "0009", "Lote": "03", "Estado": True},
            {"Granja": "0009", "Lote": "04", "Estado": True},
        ]
        valid, message = self.validate(self.make_order(lot=""))
        self.assertFalse(valid)
        self.assertIn("elige un lote", message.lower())

        valid, message = self.validate(self.make_order(lot="04"))
        self.assertTrue(valid, message)

    def test_checks_silo_farm_program_and_aggregated_capacity(self):
        self.silos[0]["Capacidad"] = 5000
        order = self.make_order()
        order["Lineas"][0]["LineasPienso"] = [
            {"Kilos": 3000, "Silo": "1"},
            {"Kilos": 3000, "Silo": "1"},
        ]
        valid, message = self.validate(order)
        self.assertFalse(valid)
        self.assertIn("capacidad", message.lower())

        self.silos[0]["Granja"] = "0008"
        valid, message = self.validate(self.make_order())
        self.assertFalse(valid)
        self.assertIn("pertenece", message.lower())

        self.silos[0]["Granja"] = "0009"
        self.program["rows"] = [{"Pienso": "CC-31", "Silo": 2}]
        valid, message = self.validate(self.make_order(silo="1"))
        self.assertFalse(valid)
        self.assertIn("no está permitido", message.lower())

        self.program["rows"] = [{"Pienso": "CC-31", "Silo": 1}]
        valid, message = self.validate(self.make_order(silo="99"))
        self.assertFalse(valid)
        self.assertIn("silo", message.lower())

    def test_enforces_global_kg_bounds_and_positive_lines(self):
        for kilos, expected in ((4999, False), (5000, True), (27000, True), (27001, False), (0, False), (-1, False)):
            with self.subTest(kilos=kilos):
                valid, _ = self.validate(self.make_order(kilos=kilos))
                self.assertEqual(valid, expected)

    def configure_engorde(self):
        self.farm["TipoGranja"] = "ENGORDE"
        self.program = {
            "program_type": "ENGORDE",
            "rows": [
                {
                    "Pienso": "E1",
                    "Etapa": 1,
                    "Prevista": 20000,
                    "Real": 10000,
                    "DesvioInf": 25,
                    "Desvio": 40,
                },
                {
                    "Pienso": "E2",
                    "Etapa": 2,
                    "Prevista": 20000,
                    "Real": 0,
                    "DesvioInf": 25,
                    "Desvio": 40,
                },
            ],
        }
        self.feeds = [
            {"Pienso": "E1", "Descripcion": "Etapa uno", "Etapa": 1, "Medicado": False},
            {"Pienso": "E2", "Descripcion": "Etapa dos", "Etapa": 2, "Medicado": False},
            {"Pienso": "E2M", "Descripcion": "Etapa dos medicado", "Etapa": 2, "Medicado": True},
            {"Pienso": "M1", "Descripcion": "Pienso de madres", "Etapa": None, "Medicado": False},
        ]
        self.program["rows"].append(
            {
                "Pienso": "E2M",
                "Etapa": 2,
                "Prevista": 20000,
                "Real": 0,
                "DesvioInf": 25,
                "Desvio": 40,
            }
        )

    def test_engorde_minimum_maximum_stage_and_medicated_rules(self):
        self.configure_engorde()

        order = self.make_order(feed="E2")
        valid, message = self.validate(order)
        self.assertFalse(valid)
        self.assertIn("alcanzarse", message.lower())

        order = self.make_order(kilos=20000, feed="E1")
        valid, message = self.validate(order)
        self.assertFalse(valid)
        self.assertIn("máximo", message.lower())

        order = self.make_order(kilos=5000, feed="E2M")
        valid, message = self.validate(order)
        self.assertFalse(valid)
        self.assertIn("medicado", message.lower())

        order = self.make_order(kilos=5000, feed="M1")
        valid, message = self.validate(order)
        self.assertFalse(valid)
        self.assertIn("engorde", message.lower())

        order = self.make_order(kilos=10000, feed="E1")
        order["Lineas"].append(
            {
                "Pienso": "E2",
                "LineasPienso": [{"Kilos": 5000, "Silo": "2"}],
            }
        )
        valid, message = self.validate(order)
        self.assertTrue(valid, message)

    def test_requires_confirmation_before_calling_create(self):
        order = self.make_order()
        previous = {
            "ModelName": "PedidoPienso",
            "ModelParms": {
                "Pedido": [order],
                "Estado": "PP_CAPTURE",
                "Validado": "No",
            },
        }
        agent = self.make_agent(previous)
        agent.set_llm_response(
            {
                "ModelName": "PedidoPienso",
                "ModelParms": {
                    "Pedido": [order],
                    "Estado": "PP_CREATE",
                    "Validado": "No",
                },
                "Message_text": "Confirmado.",
                "Message_voice": "Confirmado.",
            }
        )

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(self.created, [])
        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "PP_CONFIRM")

    def test_creates_only_the_confirmed_order_and_accepts_string_kg(self):
        order = self.make_order(kilos=6000)
        previous = {
            "ModelName": "PedidoPienso",
            "ModelParms": {
                "Pedido": [order],
                "Estado": "PP_CONFIRM",
                "Validado": "Si",
            },
        }
        current_order = copy.deepcopy(order)
        current_order["Lineas"][0]["LineasPienso"][0]["Kilos"] = "6000"
        agent = self.make_agent(previous)
        agent.set_llm_response(
            {
                "ModelName": "PedidoPienso",
                "ModelParms": {
                    "Pedido": [current_order],
                    "Estado": "PP_CREATE",
                    "Validado": "No",
                },
                "Message_text": "Confirmado.",
                "Message_voice": "Confirmado.",
            }
        )

        agent.validateResponse()
        agent.processResponse()

        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0]["granja"], "0009")
        self.assertEqual(
            self.created[0]["lines"],
            [{"pienso": "CC-31", "kilos": 6000, "silo": "1"}],
        )

    def test_exit_ends_the_conversation(self):
        agent = self.make_agent()
        agent.set_llm_response(
            {
                "ModelName": "PedidoPienso",
                "ModelParms": {"Pedido": [], "Estado": "PP_EXIT", "Validado": "No"},
                "Message_text": "Hasta luego.",
                "Message_voice": "Hasta luego.",
            }
        )

        agent.validateResponse()
        agent.processResponse()

        self.assertTrue(agent.delete_conversation_requested)
        self.assertEqual(self.created, [])


if __name__ == "__main__":
    unittest.main()
