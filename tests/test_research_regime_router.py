import unittest
from fractions import Fraction as F
from types import SimpleNamespace
from unittest.mock import Mock
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.research_regime_router import route_regime


class RegimeRouterTests(unittest.TestCase):
    def setUp(self):
        self.selection = SimpleNamespace(symbol="WINV26", validation_end_ns=100,
            winners={"buy_pressure": "buy", "sell_pressure": "sell"})
        self.models = {"buy": Mock(), "sell": Mock()}
        self.models["buy"].predict.return_value = 1
        self.models["sell"].predict.return_value = -1
        self.policy = FlowPolicy(F(3,4), F(1,4), F(1,4), 2)

    def route(self, inputs, **kwargs):
        context = dict(symbol="WINV26", as_of_ns=101, policy=self.policy)
        context.update(kwargs)
        return route_regime(self.selection, self.models, inputs, **context)

    def test_buy_and_sell_route(self):
        for side, name in ((1,"buy"),(-1,"sell")):
            result = self.route((F(side,2),1,1,F(side,2),0,0,1))
            self.assertEqual(result["direction"],side)
            self.assertEqual(result["model_id"],name)
            self.assertFalse(result["live_approved"])

    def test_abstention(self):
        for inputs in ((0,1,1,0,0,0,1),(F(1,2),1,3,F(1,2),0,0,1),
                       (F(1,2),1,1,F(-1,2),0,0,1),(None,1,1,0,0,0,1)):
            self.assertIsNone(self.route(inputs)["direction"])
        for model in self.models.values():
            model.predict.assert_not_called()

    def test_wrong_direction_abstains(self):
        self.models["buy"].predict.return_value = -1
        self.assertIsNone(self.route((F(1,2),1,1,F(1,2),0,0,1))["direction"])

    def test_contract_and_time_guards(self):
        inputs = (F(1,2),1,1,F(1,2),0,0,1)
        for kwargs in ({"symbol":"WDOV26"},{"as_of_ns":100}):
            with self.assertRaises(ValueError):
                self.route(inputs, **kwargs)

    def test_missing_model_fails_closed(self):
        del self.models["buy"]
        with self.assertRaises(ValueError):
            self.route((F(1,2),1,1,F(1,2),0,0,1))
