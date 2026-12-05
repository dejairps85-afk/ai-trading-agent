import unittest
from types import SimpleNamespace
from unittest.mock import patch
from futures_lab.research_joint_router import route_joint_window


class JointRouterTests(unittest.TestCase):
    def setUp(self):
        self.features=dict(symbol="WINV26",schema="joint_v1",
            start_ns=110,end_ns=120,inputs=(1,1,1,1,0,0,1))
        self.selection=SimpleNamespace(validation_end_ns=100)

    def route(self,**changes):
        args=dict(joint={},selection=self.selection,models={},
            symbol="WINV26",as_of_ns=125,max_age_ns=10,
            policy=None,store=None,window=2,min_decline=None)
        args.update(changes)
        return route_joint_window(**args)

    @patch("futures_lab.research_joint_router.monitored_route")
    @patch("futures_lab.research_joint_router.joint_inputs")
    def test_valid_window_delegates(self,extract,router):
        extract.return_value=self.features
        router.return_value=dict(direction=1,monitor_status="no_alert")
        result=self.route()
        self.assertEqual(result["direction"],1)
        self.assertFalse(result["live_approved"])
        self.assertEqual(router.call_args.args[2],self.features["inputs"])

    @patch("futures_lab.research_joint_router.monitored_route")
    @patch("futures_lab.research_joint_router.joint_inputs")
    def test_future_and_stale_windows_blocked(self,extract,router):
        extract.return_value=self.features
        for stamp in (119,131):
            result=self.route(as_of_ns=stamp)
            self.assertIsNone(result["direction"])
            self.assertEqual(result["reason"],"invalid_feature_time")
        router.assert_not_called()

    @patch("futures_lab.research_joint_router.monitored_route")
    @patch("futures_lab.research_joint_router.joint_inputs")
    def test_overlap_and_contract_mismatch(self,extract,router):
        extract.return_value=dict(self.features,start_ns=99)
        self.assertEqual(self.route()["reason"],"window_overlaps_selection")
        with self.assertRaises(ValueError):
            self.route(symbol="WDOV26")
        router.assert_not_called()

    def test_invalid_age(self):
        with self.assertRaises(ValueError):
            self.route(max_age_ns=0)
