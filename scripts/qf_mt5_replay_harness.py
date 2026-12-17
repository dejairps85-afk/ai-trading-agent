"""Harness de replay causal retrospectivo MT5 (Chat 7743025861).

Motivo: o CLI ``--run-mt5`` do shadow v5 consulta apenas uma janela
móvel em torno de ``time.time()``; ``--session-date`` não muda os
limites da consulta (Galego 7742977183). Para o replay diagnóstico
da sessão 15/12 é preciso extrair a sessão explicitamente, em lotes
causais, com relógio virtual rotulado como retrospectivo.

Este harness:
- exige janela explícita ``--from-epoch/--to-epoch`` (sem janela móvel);
- processa em lotes sequenciais ``[cur, next)`` — nenhum tick de um
  lote futuro é ingerido antes da inferência dos bins já fechados;
- usa relógio virtual (início de cada lote) e ``prospective=False``:
  a elegibilidade aqui é simulada/rotulada retrospectiva e NÃO mede
  latência real fim-a-fim (isso só a coleta prospectiva mede);
- não tem superfície de ordem: nenhuma chamada order_send/order_check,
  ``orders_sent=0`` em qualquer modo de conta (REAL/DEMO são só leitura);
- reutiliza ``Mt5ShadowRunner``/``journal_report`` do shadow v5 sem
  alterar pesos, cortes ou gates. Sem fit, sem promoção.

Uso (Azure, somente leitura):
  python3 qf_mt5_replay_harness.py --self-test
  python3 qf_mt5_replay_harness.py --replay-mt5 \
    --models-manifest models.json --mini WDOF27 --full DOLF27 \
    --session-date 2026-12-15 --hypothesis <rotulo_declarado> \
    --from-epoch <epoch_inicio> --to-epoch <epoch_fim> \
    --journal replay-2026-12-15.jsonl --output replay-report.json
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone

from qf_mt5_calibration_shadow import (
    Mt5ShadowRunner,
    _fixture_model,
    _iso_utc,
    _load_models_manifest,
)

VERSION = "qf-mt5-replay-harness-v2"


def replay_mt5(mt5, models, *, mini, full, session_date, hypothesis,
               from_epoch, to_epoch, shift_seconds=0, batch_s=1,
               journal_path=None, allow_fixture=False,
               retention_s=900):
    """Replay retrospectivo em lotes causais com relógio virtual."""
    if not (isinstance(from_epoch, int) and isinstance(to_epoch, int)):
        raise ValueError("janela_explicita_epoch_inteiro_obrigatoria")
    if from_epoch >= to_epoch:
        raise ValueError("janela_invalida:from_epoch>=to_epoch")
    if not (0 < batch_s <= 300):
        raise ValueError("batch_s_invalido")
    virtual_now = [float(from_epoch)]
    runner = Mt5ShadowRunner(
        mt5, models, mini=mini, full=full, session_date=session_date,
        shift_seconds=shift_seconds, hypothesis=hypothesis,
        allow_fixture=allow_fixture, prospective=False,
        retention_s=retention_s, journal_path=journal_path,
        clock=lambda: virtual_now[0])
    batches = 0
    cur = from_epoch
    try:
        while cur < to_epoch:
            nxt = min(cur + batch_s, to_epoch)
            # Disponibilidade CONSERVADORA (Galego 7746869263): o lote
            # [cur,nxt) só está disponível em `nxt`; creditar `cur`
            # anteciparia a chegada do último dado do lote. Resolução
            # temporal do replay = batch_s, rotulada no relatório;
            # elegibilidade NÃO é equivalente à métrica intralote já
            # publicada (primeiro negócio após k+10 até k+11).
            virtual_now[0] = float(nxt)
            runner.poll(from_epoch=cur, to_epoch=nxt)
            batches += 1
            cur = nxt
        report = runner.report()
    finally:
        runner.journal.close()
    report.update({
        "harness_version": VERSION,
        "mode": "replay_retrospective_virtual_clock",
        "prospective": False,
        "prospective_declared": False,
        "virtual_clock": True,
        "window": {
            "from_epoch": from_epoch, "to_epoch": to_epoch,
            "from_utc": _iso_utc(float(from_epoch)),
            "to_utc": _iso_utc(float(to_epoch)),
            "batch_s": batch_s, "batches": batches,
            "availability_clock": "conservative_batch_end_nxt",
            "temporal_resolution_s": batch_s,
        },
        "note": "replay retrospectivo rotulado: elegibilidade pelo "
                "relógio virtual conservador (fim do lote, resolução=batch_s); "
                "não mede latência real "
                "fim-a-fim e não é coleta prospectiva",
        "orders_sent": 0,
        "order_permission": False,
    })
    return report


def _self_test():
    checks = []

    def check(cond, label):
        checks.append(label)
        assert cond, label

    base = int(datetime(2026, 12, 16, 12, 15,
                        tzinfo=timezone.utc).timestamp())
    buy = 56 | 0x500

    def tick(sec, last, qty):
        t = base + sec
        return {"time": t, "bid": last - 0.5, "ask": last + 0.5,
                "last": last, "volume": qty, "time_msc": t * 1000,
                "flags": buy, "volume_real": float(qty)}

    class FakeMT5:
        COPY_TICKS_ALL = 0
        ACCOUNT_TRADE_MODE_DEMO = 0
        demo = True
        copy_calls = 0
        mini_ticks = [tick(s, 5640.0, 300) for s in range(200)]
        full_ticks = [tick(s, 5640.0, 100) for s in range(200)]

        def account_info(self):
            return type("A", (), {
                "login": 123456, "trade_mode": 0,
                "server": "ClearInvestimentos-DEMO",
                "trade_allowed": True, "trade_expert": True})()

        def terminal_info(self):
            return type("T", (), {"trade_allowed": True,
                                  "tradeapi_disabled": False})()

        def last_error(self):
            return (-1, "fixture_erro")

        def initialize(self):
            return True

        def copy_ticks_range(self, symbol, frm, to, flags):
            self.copy_calls += 1
            src = self.mini_ticks if symbol == "WDOF27" \
                else self.full_ticks
            return [t for t in src if frm <= t["time"] < to]

    obs = _fixture_model()
    bits = _fixture_model("qf008-rf-classifier-v1", "mini_original")
    models = {"obs": (obs, obs["manifest_sha256"]),
              "bits": (bits, bits["manifest_sha256"])}

    # janela inválida recusada (nada de janela móvel implícita)
    try:
        replay_mt5(FakeMT5(), models, mini="WDOF27", full="DOLF27",
                   session_date="2026-12-16",
                   hypothesis="rotulo_bruto_fixture",
                   from_epoch=base + 120, to_epoch=base + 120,
                   allow_fixture=True)
        check(False, "janela_vazia_recusada")
    except ValueError:
        check(True, "janela_vazia_recusada")

    import tempfile, os
    probs = {}
    for label, extreme in (("normal", False), ("alvo_extremo", True)):
        fake = FakeMT5()
        if extreme:
            fake.mini_ticks = list(fake.mini_ticks)
            fake.mini_ticks[11] = tick(11, 9999.0, 300)
        with tempfile.TemporaryDirectory() as td:
            rep = replay_mt5(
                fake, models, mini="WDOF27", full="DOLF27",
                session_date="2026-12-16",
                hypothesis="rotulo_bruto_fixture",
                from_epoch=base, to_epoch=base + 120, batch_s=1,
                journal_path=os.path.join(td, "j.jsonl"),
                allow_fixture=True)
        check(rep["mode"] == "replay_retrospective_virtual_clock"
              and rep["prospective"] is False
              and rep["virtual_clock"] is True
              and rep["orders_sent"] == 0
              and rep["window"]["batches"] == 120,
              "replay_rotulado_" + label)
        check(rep["models"]["obs"]["inferences_eligible"] > 0,
              "replay_inferencias_" + label)
        entries = []
        # probabilidade do bin 33300 não muda com tick do alvo (sec 11)
        with open(os.devnull):
            pass
        probs[label] = rep["models"]["obs"].get(
            "probability_distribution")
        if label == "normal":
            normal_rep = rep
    check(probs["normal"] == probs["alvo_extremo"],
          "tick_alvo_fora_das_features")
    check(normal_rep["runner"]["polls"] == 120, "lotes_causais_120_polls")
    check(normal_rep["window"]["availability_clock"]
          == "conservative_batch_end_nxt"
          and normal_rep["window"]["temporal_resolution_s"] == 1,
          "disponibilidade_conservadora_nxt_resolucao_rotulada")
    src = open(__file__).read()
    check(("order_" + "send(") not in src
          and ("order_" + "check(") not in src,
          "codigo_sem_chamada_ordem")
    print("qf_mt5_replay_harness self-test: %d/%d OK"
          % (len(checks), len(checks)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay-mt5", action="store_true",
                    help="replay retrospectivo read-only, janela explícita")
    ap.add_argument("--prospective", action="store_true",
                    help="recusado no replay: prospectivo é outra coleta")
    ap.add_argument("--models-manifest")
    ap.add_argument("--mini"); ap.add_argument("--full")
    ap.add_argument("--session-date")
    ap.add_argument("--hypothesis")
    ap.add_argument("--from-epoch", type=int)
    ap.add_argument("--to-epoch", type=int)
    ap.add_argument("--shift-seconds", type=int, default=0)
    ap.add_argument("--batch-s", type=int, default=1)
    ap.add_argument("--retention-s", type=int, default=900)
    ap.add_argument("--journal")
    ap.add_argument("--allow-fixture", action="store_true")
    ap.add_argument("--output")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.prospective:
        ap.error("--prospective recusado no replay retrospectivo; "
                 "use --run-mt5 do shadow para coleta prospectiva")
    if args.replay_mt5:
        if not (args.models_manifest and args.mini and args.full
                and args.session_date and args.hypothesis
                and args.from_epoch is not None
                and args.to_epoch is not None):
            ap.error("--replay-mt5 exige --models-manifest --mini "
                     "--full --session-date --hypothesis "
                     "--from-epoch --to-epoch (janela explícita)")
        import MetaTrader5 as mt5
        if not mt5.initialize():
            raise SystemExit("mt5_initialize_falhou:%s"
                             % (mt5.last_error(),))
        out = replay_mt5(
            mt5, _load_models_manifest(args.models_manifest),
            mini=args.mini, full=args.full,
            session_date=args.session_date,
            hypothesis=args.hypothesis,
            from_epoch=args.from_epoch, to_epoch=args.to_epoch,
            shift_seconds=args.shift_seconds, batch_s=args.batch_s,
            journal_path=args.journal,
            allow_fixture=args.allow_fixture,
            retention_s=args.retention_s)
    else:
        ap.error("use --self-test ou --replay-mt5")
    text = json.dumps(out, indent=2, ensure_ascii=False)
    if args.output:
        with open(args.output, "w") as fh:
            fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
