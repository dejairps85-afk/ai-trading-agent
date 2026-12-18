"""Run with the pinned T2 producer source and dependencies on PYTHONPATH; no MT5 connection."""
import unittest
from types import SimpleNamespace
from qf_feed_supervisor import GlobalHealth
from qf_dol_watermark import CoverageProof
from qf_mt5_calibration_shadow import Mt5ShadowRunner, _fixture_model, shadow_inference
from qf_producer_feed_gate import CoverageSnapshot, install_feed_gate

class ProducerGateTest(unittest.TestCase):
    def run_fixture(self, *, flags=GlobalHealth(), p='good', stamp=33310500, now=33310.5):
        manifest = _fixture_model("qf008-rf-classifier-v1", "paired_original")
        models = {'pair': (manifest, manifest["manifest_sha256"])}
        rec = {"key":"s|33300","session":"s","bin":33300,
               "event_timestamp_epoch":33310,"feature_cutoff_epoch":33310,
               "target_start_epoch":33311,"target_deadline_epoch":33322,
               "features":{"pair":[0.0]*len(manifest["feature_names"])},"candidate_sides":{"pair":-1}}
        runner = SimpleNamespace(prospective=True, models=models, mini='WDO', full='DOL',
                                 _closed_bin_records=lambda:[rec], clock=lambda:now,
                                 connection_segment=1)
        def snapshot(cutoff, decision):
            proof = {'WDO':CoverageProof('WDO',cutoff,decision,'fixture',True)}
            if p != 'missing':
                proof['DOL']=CoverageProof('DOL',cutoff-(p=='gap'),
                    decision+(p=='future'),'fixture',p!='undocumented')
            return CoverageSnapshot(flags, proof, {}, {'WDO':33310500,'DOL':stamp})
        install_feed_gate(runner, model_dependencies={'pair':('WDO','DOL')}, snapshot=snapshot)
        records=runner._closed_bin_records()
        class Journal:
            def __init__(self): self.rows=[]
            def append(self,row):
                saved=dict(row,seq=len(self.rows)); self.rows.append(saved); return saved
        journal=Journal()
        result=shadow_inference(models, records, prospective=True, allow_fixture=True,
                                clock=runner.clock,journal=journal)
        event,ack=journal.rows
        self.assertEqual(ack['ref_type'],event['type'])
        self.assertEqual(result['orders_sent'],0)
        return event, ack
    def blocked(self, reason, **kwargs):
        event,ack=self.run_fixture(**kwargs)
        self.assertEqual(event['type'],'abstention')
        self.assertIn(reason,event['quality']['feed_gate']['pair']['reason'])
        self.assertNotEqual(ack['ref_type'],'prediction')
    def test_accept_documented_fixture(self):
        event,ack=self.run_fixture()
        self.assertEqual(event['type'],'prediction',event.get('reason'))
        self.assertGreaterEqual(event['probability'],0.53)
        self.assertTrue(ack['eligible'])
    def test_no_proof(self): self.blocked('no_coverage_proof',p='missing')
    def test_undocumented(self): self.blocked('no_coverage_proof',p='undocumented')
    def test_gap_one_ms(self): self.blocked('coverage_gap',p='gap')
    def test_future_proof(self): self.blocked('proof_received_after_decision',p='future')
    def test_stale(self): self.blocked('stale_input',stamp=33307000)
    def test_not_demo(self): self.blocked('global_account_failure',flags=GlobalHealth(account_ok=False))
    def test_unknown_state(self): self.blocked('global_connection_failure',flags=GlobalHealth(connection_ok=False))
    def test_expired(self): self.blocked('outside_causal_window',now=33311.1)

    def test_actual_poll_journals_missing_proof(self):
        class ReadOnlyFixture:
            COPY_TICKS_ALL=0
            ACCOUNT_TRADE_MODE_DEMO=0
            def account_info(self):
                return SimpleNamespace(login=1,trade_mode=0,
                    server='ClearInvestimentos-DEMO',trade_allowed=True)
            def terminal_info(self):
                return SimpleNamespace(trade_allowed=True)
            def copy_ticks_range(self, symbol, start, end, flags):
                return []
        manifest=_fixture_model("qf008-rf-classifier-v1","paired_original")
        models={'pair':(manifest,manifest["manifest_sha256"])}
        runner=Mt5ShadowRunner(ReadOnlyFixture(),models,mini='WDOF27',full='DOLF27',
                               session_date='2026-12-16',shift_seconds=0,
                               hypothesis='test',allow_fixture=True,prospective=True,
                               clock=lambda:33310.5,poll_interval_s=0.4)
        runner._closed_bin_records=lambda:[{
            "key":"s|33300","session":"s","bin":33300,
            "event_timestamp_epoch":33310,"feature_cutoff_epoch":33310,
            "target_start_epoch":33311,"target_deadline_epoch":33322,
            "features":{"pair":[0.0]*len(manifest["feature_names"])},
            "candidate_sides":{"pair":-1}}]
        install_feed_gate(runner,model_dependencies={'pair':('WDOF27','DOLF27')},
                          snapshot=lambda cutoff,now:CoverageSnapshot(GlobalHealth()))
        result=runner.poll(from_epoch=33300,to_epoch=33311)
        self.assertEqual(result['orders_sent'],0)
        self.assertEqual(runner.prediction_log[0]['type'],'abstention')
        self.assertIn('no_coverage_proof',runner.prediction_log[0]['quality']['feed_gate']['pair']['reason'])
        self.assertEqual(result['funnel']['journal']['acks'],1)
