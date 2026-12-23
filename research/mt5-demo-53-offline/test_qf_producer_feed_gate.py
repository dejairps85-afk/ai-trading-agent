"""Run with the pinned T2 producer source and dependencies on PYTHONPATH; no MT5 connection."""
import unittest
from types import SimpleNamespace
from qf_feed_supervisor import GlobalHealth
from qf_dol_watermark import CoverageProof, Tick
from qf_mt5_calibration_shadow import Mt5ShadowRunner, _fixture_model, shadow_inference
from qf_producer_feed_gate import CoverageSnapshot, install_feed_gate

class ProducerGateTest(unittest.TestCase):
    def test_precheck_maps_are_bounded_and_reasons_categorized(self):
        now = [33310.1]
        runner = SimpleNamespace(
            prospective=True, models={}, mini='WDO', full='DOL',
            _closed_bin_records=lambda: [], clock=lambda: now[0],
            connection_segment=1)
        def blocked(cutoff, decision):
            return CoverageSnapshot(
                GlobalHealth(connection_ok=False),
                evidence_status='blocked',
                evidence_reason=f'buffer_mismatch:cutoff={cutoff}')
        blocked.supports_preclosure = True
        install_feed_gate(runner, model_dependencies={}, snapshot=blocked)
        for i in range(100):
            now[0] = 33310.1 + i * 10
            runner._closed_bin_records()
        metric = runner.funnel['precheck']
        self.assertLessEqual(len(metric['cutoff_attempts']), 64)
        self.assertGreater(metric['cutoff_attempts_evicted'], 0)
        self.assertEqual(['buffer_mismatch'], list(metric['by_reason']))

    def run_fixture(self, *, flags=GlobalHealth(), p='good', stamp=33310500,
                    now=33310.5, late=False):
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
            ticks = {'DOL': [Tick('DOL', cutoff-500, decision+1, True)]} if late else {}
            return CoverageSnapshot(flags, proof, ticks, {'WDO':33310500,'DOL':stamp})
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
        def no_proof(cutoff,now):
            return CoverageSnapshot(GlobalHealth())
        no_proof.supports_preclosure=True
        install_feed_gate(runner,model_dependencies={'pair':('WDOF27','DOLF27')},
                          snapshot=no_proof)
        result=runner.poll(from_epoch=33300,to_epoch=33311)
        self.assertEqual(result['orders_sent'],0)
        self.assertEqual(runner.prediction_log[0]['type'],'abstention')
        self.assertIn('no_coverage_proof',runner.prediction_log[0]['quality']['feed_gate']['pair']['reason'])
        self.assertEqual(result['funnel']['journal']['acks'],1)
        self.assertGreaterEqual(result['funnel']['precheck']['calls'],1)
        self.assertIn('before_target',result['funnel']['precheck']['latest'])

    def test_funnel_snapshot_exports_coverage_diagnostics(self):
        class ReadOnlyFixture:
            COPY_TICKS_ALL=0
            ACCOUNT_TRADE_MODE_DEMO=0
            def account_info(self):
                return SimpleNamespace(login=1,trade_mode=0,
                    server='ClearInvestimentos-DEMO',trade_allowed=True)
            def terminal_info(self):
                return SimpleNamespace(trade_allowed=True)
        manifest=_fixture_model("qf008-rf-classifier-v1","paired_original")
        runner=Mt5ShadowRunner(ReadOnlyFixture(),
            {'pair':(manifest,manifest['manifest_sha256'])},mini='WDOF27',
            full='DOLF27',session_date='2026-12-16',shift_seconds=0,
            hypothesis='test',allow_fixture=True,prospective=True,
            clock=lambda:33310.5)
        runner.funnel['coverage']={'calls':3,'ready':1,'warmup':2,
            'blocked':0,'blocked_by_reason':{'buffer_mismatch':4},
            'source':'test'}
        snap=runner._funnel_snapshot()
        self.assertEqual(snap['coverage']['calls'],3)
        self.assertEqual(snap['coverage']['blocked_by_reason']['buffer_mismatch'],4)

    def test_trade_in_window_arrived_after_decision(self):
        self.blocked('late_tick_in_window',late=True)

    def test_watermark_regression_blocks_otherwise_valid_record(self):
        clock = [33310.5]
        cutoff = [33310]
        coverage = [33310500]
        def record():
            return [{"feature_cutoff_epoch":cutoff[0],
                     "target_start_epoch":cutoff[0]+1,
                     "features":{"pair":[0]}}]
        runner = SimpleNamespace(prospective=True,models={'pair':None},mini='WDO',
            full='DOL',_closed_bin_records=record,clock=lambda:clock[0],
            connection_segment=1)
        def snapshot(cutoff_ms, now_ms):
            proofs = {s: CoverageProof(s,coverage[0],now_ms,'fixture',True)
                      for s in ('WDO','DOL')}
            return CoverageSnapshot(GlobalHealth(),proofs,{},
                                    {'WDO':now_ms,'DOL':now_ms})
        install_feed_gate(runner,model_dependencies={'pair':('WDO','DOL')},
                          snapshot=snapshot)
        first = runner._closed_bin_records()[0]
        self.assertTrue(first['quality']['feed_gate']['pair']['allowed'])
        # Same bin with a newer observation but an older (still otherwise
        # sufficient) coverage horizon must not pass as healthy.
        clock[0] = 33310.7
        coverage[0] = 33310300
        second = runner._closed_bin_records()[0]
        self.assertIsNone(second['features']['pair'])
        self.assertIn('coverage_regression',second['quality']['feed_gate']['pair']['reason'])

    def test_preclosure_proof_can_close_without_later_trade(self):
        now=33310.5
        runner=SimpleNamespace(prospective=True,models={'pair':None},mini='WDO',
            full='DOL',clock=lambda:now,connection_segment=1)
        def records():
            if getattr(runner,'proven_closed_until_msc',{}).get('DOL') != 33310000:
                return []
            return [{"feature_cutoff_epoch":33310,
                     "target_start_epoch":33311,
                     "features":{"pair":[0]}}]
        runner._closed_bin_records=records
        def snapshot(cutoff,decision):
            proofs={s:CoverageProof(s,cutoff,decision,'fixture',True)
                    for s in ('WDO','DOL')}
            return CoverageSnapshot(GlobalHealth(),proofs,{},
                {'WDO':decision,'DOL':decision},evidence_status='ready')
        snapshot.supports_preclosure=True
        install_feed_gate(runner,model_dependencies={'pair':('WDO','DOL')},
                          snapshot=snapshot,warmup_checks=1)
        recs=runner._closed_bin_records()
        self.assertEqual(len(recs),1)
        self.assertTrue(recs[0]['quality']['feed_gate']['pair']['allowed'])
