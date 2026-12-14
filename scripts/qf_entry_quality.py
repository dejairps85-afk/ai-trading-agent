#!/usr/bin/env python3
"""Candidato de qualidade de entrada: resposta de preco a agressao +
continuidade, causal (issue #3, foco C1 F0 5min cap10).

Somente simulacao/pesquisa. Sem ordens reais, sem Galego/VM, sem
alterar main/QF019/v2. Nao e promocao nem prova de lucro: e uma
hipotese pre-registrada com pesos/limiares CONGELADOS neste arquivo
(nao otimizados sobre os 34 pregoes de desenvolvimento).

Contrato causal
---------------
- Decisao no FECHAMENTO da barra de sinal T, usando somente barras
  <= T (fechadas). Entrada na abertura da barra seguinte T+1, que
  precisa ser o minuto consecutivo da mesma sessao; lacuna ou troca
  de sessao = sem entrada (fail-closed, sem preco stale).
- Da barra de entrada usa-se SOMENTE o Open. High/Low/Close dela
  sao futuro em relacao a abertura e nunca entram na decisao nem
  no preco de entrada (teste de invariancia cobre isso).
- Agressao: volumes nativos de agressao compradora/vendedora POR
  BARRA FECHADA, fornecidos pelo chamador a partir de fonte
  autorizada. Sem agressao (None) ou volume zero = rejeita
  (fail-closed); nao se reconstrói agressao de volume total.
- Sinal base (ex.: F0) vem de fora (-1/0/+1); este modulo so
  filtra qualidade, nao gera sinal nem inverte lado.

Features (todas na direcao do sinal, barra T fechada)
------------------------------------------------------
- dir_imb: desequilibrio de agressao alinhado,
  side*(buy-sell)/(buy+sell) em [-1, 1].
- resposta_ticks: side*(close-open) de T, em ticks. Preco que nao
  responde a agressao alinhada sugere absorcao -> rejeita.
- eficiencia: resposta_ticks / max(range_ticks, 1) em [-1, 1].
- continuidade_imb: media do desequilibrio alinhado das
  `lookback` barras anteriores consecutivas (mesma sessao).
- deslocamento: side*(close_T - close_{T-lookback}) em ticks,
  saturado em +/- `deslocamento_saturacao_ticks`.

Score congelado = 0.45*dir_imb + 0.25*eficiencia
                + 0.20*continuidade_imb + 0.10*deslocamento_norm

Aceita somente se TODOS: score >= limiar, dir_imb >= minimo,
resposta_ticks >= minimo, e nao-absorcao (dir_imb alto com
resposta <= 1 tick rejeita mesmo se o score passar).

Avaliacao (descritiva, nao promocao)
------------------------------------
- Politica nao-sobreposta: 1 posicao, teto/dia, entrada no Open
  T+1, saida temporal no Open de entrada+horizonte (markout em
  aberturas M1, nao fill tick a tick; sem stop/alvo intrabar).
- Custos WIN: R$0,51 ida e volta por contrato cobrado UMA vez +
  derrapagem de 1 tick por perna (tick WIN = 5 pts = R$1/contrato),
  sem dupla contagem. Estresse +1/+2 ticks adicionais por operacao
  completa, mantendo os fills (recontabilidade).
- Diagnostico pareado em oportunidades comuns (aceitas vs
  rejeitadas, ignorando ocupacao) e rotulado descritivo: nao isola
  causalidade do filtro porque a ocupacao difere entre politicas.
- Comparar sempre na mesma cobertura/custos contra a base sem
  filtro e validar em sessoes ineditas pre-fixadas antes de
  qualquer reconsideracao. Nao reotimizar pesos/limiares vendo o
  resultado: mudanca = nova hipotese com novo id.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal

CANDIDATE_ID = "QF-entry-quality-v1"
# WIN: 1 tick = 5 pontos = R$1,00 por contrato.
TICK_BRL_WIN = Decimal("1")


@dataclass(frozen=True)
class EntryQualityConfig:
    """Parametros congelados da hipotese (entram no fingerprint)."""

    candidate_id: str = CANDIDATE_ID
    lookback: int = 3                       # barras de continuidade
    peso_imb: float = 0.45
    peso_eficiencia: float = 0.25
    peso_continuidade: float = 0.20
    peso_deslocamento: float = 0.10
    deslocamento_saturacao_ticks: int = 20
    limiar_score: float = 0.20
    dir_imb_minimo: float = 0.10
    resposta_minima_ticks: int = 1
    absorcao_imb_minimo: float = 0.40       # imb alto + resposta <=1
    absorcao_resposta_maxima_ticks: int = 1
    horizonte_min: int = 5                  # referencia C1
    teto_dia: int = 10
    entrada_inicio: time = time(9, 15)
    entrada_corte: time = time(13, 45)      # corte comum etapa A
    flat_by: time = time(14, 0)
    custo_brl: Decimal = Decimal("0.51")    # WIN ida e volta, 1x
    slippage_ticks_por_perna: int = 1
    tick_brl: Decimal = TICK_BRL_WIN

    def fingerprint(self) -> str:
        payload = json.dumps(
            {k: str(v) for k, v in asdict(self).items()},
            sort_keys=True, separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Bar:
    """Barra M1 fechada. Precos em ticks inteiros (WIN: pts/5).

    `at` e o inicio do minuto (America/Sao_Paulo, naive por
    convencao do chamador). Agressao None = fonte nao forneceu.
    """

    at: datetime
    open_ticks: int
    high_ticks: int
    low_ticks: int
    close_ticks: int
    agressao_compra: float | None = None
    agressao_venda: float | None = None
    sinal_base: int = 0                     # -1/0/+1, vem de fora
    elegivel: bool = True

    def __post_init__(self):
        if self.sinal_base not in (-1, 0, 1):
            raise ValueError("sinal_base_invalido")
        if not (self.low_ticks <= self.open_ticks <= self.high_ticks
                and self.low_ticks <= self.close_ticks <= self.high_ticks):
            raise ValueError("ohlc_invalido")
        for v in (self.agressao_compra, self.agressao_venda):
            if v is not None and v < 0:
                raise ValueError("agressao_negativa")


@dataclass(frozen=True)
class Decision:
    signal_at: datetime
    side: int
    accepted: bool
    reason: str                             # "aceita" ou motivo
    score: float | None = None
    features: dict = field(default_factory=dict)
    entry_at: datetime | None = None        # T+1, se houver barra
    entry_open_ticks: int | None = None     # somente Open de T+1


def _imbalance(bar: Bar) -> float | None:
    """Desequilibrio bruto (buy-sell)/(buy+sell); None fail-closed."""
    if bar.agressao_compra is None or bar.agressao_venda is None:
        return None
    total = bar.agressao_compra + bar.agressao_venda
    if total <= 0:
        return None
    return (bar.agressao_compra - bar.agressao_venda) / total


def _consecutive(prev: Bar, cur: Bar) -> bool:
    return (cur.at - prev.at == timedelta(minutes=1)
            and cur.at.date() == prev.at.date())


def evaluate_signal(bars: list[Bar], idx: int,
                    config: EntryQualityConfig = EntryQualityConfig()
                    ) -> Decision:
    """Decisao causal para o sinal da barra `idx` (fechada).

    Le somente bars[:idx+1] para features e, para localizar a
    entrada, o timestamp/Open de bars[idx+1]. Nada alem disso.
    """
    bar = bars[idx]
    side = bar.sinal_base

    def reject(reason, score=None, features=None):
        return Decision(bar.at, side, False, reason, score,
                        features or {})

    if side == 0:
        return reject("sem_sinal_base")
    if not bar.elegivel:
        return reject("inelegivel")
    if bar.at.time() < config.entrada_inicio:
        return reject("sinal_antes_janela")

    # Entrada: proxima barra precisa existir, ser o minuto
    # consecutivo da mesma sessao e abrir ate o corte comum.
    if idx + 1 >= len(bars):
        return reject("sem_barra_seguinte")
    nxt = bars[idx + 1]
    if not _consecutive(bar, nxt):
        return reject("lacuna_ou_troca_sessao")
    if nxt.at.time() > config.entrada_corte:
        return reject("entrada_apos_corte")
    # Flat-by e garantido na saida (_exit_bar); corte 13:45 + 5min
    # ja fica antes das 14:00 na configuracao congelada.

    imb = _imbalance(bar)
    if imb is None:
        return reject("agressao_ausente_ou_zero")
    dir_imb = side * imb
    resposta = side * (bar.close_ticks - bar.open_ticks)
    range_ticks = bar.high_ticks - bar.low_ticks
    eficiencia = resposta / max(range_ticks, 1)

    # Continuidade: lookback barras anteriores consecutivas, mesma
    # sessao, todas com agressao valida. Qualquer falha = rejeita.
    if idx < config.lookback:
        return reject("warmup_insuficiente")
    prev = bars[idx - config.lookback:idx]
    for a, b in zip(prev, prev[1:] + [bar]):
        if not _consecutive(a, b):
            return reject("lacuna_continuidade")
    prev_imbs = [_imbalance(b) for b in prev]
    if any(v is None for v in prev_imbs):
        return reject("agressao_ausente_continuidade")
    continuidade = sum(side * v for v in prev_imbs) / len(prev_imbs)
    deslocamento = side * (bar.close_ticks - prev[0].close_ticks)
    desloc_norm = max(-1.0, min(1.0, deslocamento
                                 / config.deslocamento_saturacao_ticks))

    score = (config.peso_imb * dir_imb
             + config.peso_eficiencia * eficiencia
             + config.peso_continuidade * continuidade
             + config.peso_deslocamento * desloc_norm)
    features = {
        "dir_imb": round(dir_imb, 6),
        "resposta_ticks": resposta,
        "eficiencia": round(eficiencia, 6),
        "continuidade_imb": round(continuidade, 6),
        "deslocamento_ticks": deslocamento,
        "score": round(score, 6),
    }

    if (dir_imb >= config.absorcao_imb_minimo
            and resposta <= config.absorcao_resposta_maxima_ticks):
        return reject("absorcao_sem_resposta", score, features)
    if dir_imb < config.dir_imb_minimo:
        return reject("imb_alinhado_insuficiente", score, features)
    if resposta < config.resposta_minima_ticks:
        return reject("preco_sem_resposta", score, features)
    if score < config.limiar_score:
        return reject("score_abaixo_limiar", score, features)

    return Decision(bar.at, side, True, "aceita", score, features,
                    entry_at=nxt.at, entry_open_ticks=nxt.open_ticks)


def net_brl(side: int, entry_open_ticks: int, exit_open_ticks: int,
            config: EntryQualityConfig = EntryQualityConfig(),
            stress_ticks: int = 0) -> Decimal:
    """Liquido de 1 contrato: bruto - custo 1x - derrapagem/perna.

    Derrapagem adversa nas duas pernas (entrada e saida) e estresse
    adicional por operacao completa, sem dupla contagem do custo.
    """
    bruto_ticks = side * (exit_open_ticks - entry_open_ticks)
    derrapagem_ticks = 2 * config.slippage_ticks_por_perna + stress_ticks
    return (Decimal(bruto_ticks - derrapagem_ticks) * config.tick_brl
            - config.custo_brl)


def _exit_bar(bars_by_at: dict, entry_at: datetime,
              config: EntryQualityConfig) -> Bar | None:
    """Barra de saida temporal: Open de entrada+horizonte, mesma
    sessao e nao alem do flat-by. Ausente = sem fill inventado."""
    exit_at = entry_at + timedelta(minutes=config.horizonte_min)
    if exit_at.time() > config.flat_by or exit_at.date() != entry_at.date():
        return None
    return bars_by_at.get(exit_at)


def _aggregate(trades: list[dict]) -> dict:
    if not trades:
        return {"operacoes": 0, "liquido_brl": "0", "liquido_mais1tick_brl": "0",
                "liquido_mais2ticks_brl": "0", "drawdown_brl": "0",
                "ganho_medio_brl": None, "perda_media_brl": None}
    liquido = sum(t["liquido"] for t in trades)
    mais1 = sum(t["liquido_mais1"] for t in trades)
    mais2 = sum(t["liquido_mais2"] for t in trades)
    ganhos = [t["liquido"] for t in trades if t["liquido"] > 0]
    perdas = [t["liquido"] for t in trades if t["liquido"] < 0]
    acumulado = pico = Decimal("0")
    dd = Decimal("0")
    for t in trades:
        acumulado += t["liquido"]
        pico = max(pico, acumulado)
        dd = max(dd, pico - acumulado)
    return {
        "operacoes": len(trades),
        "liquido_brl": str(liquido),
        "liquido_mais1tick_brl": str(mais1),
        "liquido_mais2ticks_brl": str(mais2),
        "drawdown_brl": str(dd),
        "ganho_medio_brl": str(sum(ganhos) / len(ganhos)) if ganhos else None,
        "perda_media_brl": str(sum(perdas) / len(perdas)) if perdas else None,
    }


def evaluate(bars: list[Bar],
             config: EntryQualityConfig = EntryQualityConfig()) -> dict:
    """Base sem filtro vs filtrado, mesma cobertura/custos.

    Politica nao-sobreposta com teto/dia nas duas variantes; o
    diagnostico aceitas-vs-rejeitadas ignora ocupacao (descritivo).
    """
    ats = [b.at for b in bars]
    if ats != sorted(ats) or len(set(ats)) != len(ats):
        raise ValueError("barras_fora_de_ordem_ou_duplicadas")
    by_at = {b.at: b for b in bars}
    decisions = [evaluate_signal(bars, i, config)
                 for i in range(len(bars)) if bars[i].sinal_base != 0]

    def run(use_filter: bool) -> list[dict]:
        trades, ocupado_ate, por_dia = [], None, {}
        for i, bar in enumerate(bars):
            if bar.sinal_base == 0 or not bar.elegivel:
                continue
            if bar.at.time() < config.entrada_inicio or i + 1 >= len(bars):
                continue
            nxt = bars[i + 1]
            if not _consecutive(bar, nxt) or nxt.at.time() > config.entrada_corte:
                continue
            if use_filter and not evaluate_signal(bars, i, config).accepted:
                continue
            if ocupado_ate is not None and nxt.at < ocupado_ate:
                continue
            if por_dia.get(nxt.at.date(), 0) >= config.teto_dia:
                continue
            exit_bar = _exit_bar(by_at, nxt.at, config)
            if exit_bar is None:
                continue  # sem preco contemporaneo: nao inventa fill
            por_dia[nxt.at.date()] = por_dia.get(nxt.at.date(), 0) + 1
            ocupado_ate = exit_bar.at
            trades.append({
                "signal_at": bar.at.isoformat(), "side": bar.sinal_base,
                "entry_at": nxt.at.isoformat(),
                "liquido": net_brl(bar.sinal_base, nxt.open_ticks,
                                   exit_bar.open_ticks, config),
                "liquido_mais1": net_brl(bar.sinal_base, nxt.open_ticks,
                                         exit_bar.open_ticks, config, 1),
                "liquido_mais2": net_brl(bar.sinal_base, nxt.open_ticks,
                                         exit_bar.open_ticks, config, 2),
            })
        return trades

    # Diagnostico pareado descritivo (sem ocupacao/teto).
    diag = {"aceitas": [], "rejeitadas": []}
    for d in decisions:
        if d.entry_at is None:
            # Rejeitada antes de localizar entrada: tenta localizar
            # so para o diagnostico, sem mudar a decisao.
            idx = ats.index(d.signal_at)
            if idx + 1 >= len(bars) or not _consecutive(bars[idx], bars[idx + 1]):
                continue
            entry_at, entry_open = bars[idx + 1].at, bars[idx + 1].open_ticks
            if entry_at.time() > config.entrada_corte:
                continue
        else:
            entry_at, entry_open = d.entry_at, d.entry_open_ticks
        exit_bar = _exit_bar(by_at, entry_at, config)
        if exit_bar is None:
            continue
        item = {
            "liquido": net_brl(d.side, entry_open, exit_bar.open_ticks, config),
            "liquido_mais1": net_brl(d.side, entry_open, exit_bar.open_ticks, config, 1),
            "liquido_mais2": net_brl(d.side, entry_open, exit_bar.open_ticks, config, 2),
        }
        diag["aceitas" if d.accepted else "rejeitadas"].append(item)

    motivos: dict[str, int] = {}
    for d in decisions:
        motivos[d.reason] = motivos.get(d.reason, 0) + 1
    return {
        "candidate_id": config.candidate_id,
        "config_fingerprint": config.fingerprint(),
        "sinais_base": len(decisions),
        "motivos": dict(sorted(motivos.items())),
        "base_sem_filtro": _aggregate(run(False)),
        "filtrado": _aggregate(run(True)),
        "diagnostico_descritivo_sem_ocupacao": {
            k: _aggregate(v) for k, v in diag.items()
        },
        "limitacoes": [
            "markout em aberturas M1, nao fill tick a tick",
            "sem stop/alvo intrabar; saida somente temporal",
            "diagnostico aceitas/rejeitadas nao isola causalidade",
            "pesos/limiares congelados; validar em sessoes ineditas",
        ],
    }


# ---------------------------------------------------------------- testes
def _bar(minute: int, open_t=34000, close_t=None, buy=800.0, sell=200.0,
         side=0, day=11, hour=10, high_t=None, low_t=None, **kw) -> Bar:
    close_t = open_t + 4 if close_t is None else close_t
    return Bar(
        at=datetime(2026, 12, day, hour, minute),
        open_ticks=open_t, close_ticks=close_t,
        high_ticks=max(open_t, close_t) + 2 if high_t is None else high_t,
        low_ticks=min(open_t, close_t) - 2 if low_t is None else low_t,
        agressao_compra=buy, agressao_venda=sell, sinal_base=side, **kw)


def _serie_boa(n=12, side=1):
    """Continuidade compradora: imb +0,6, preco subindo 4 ticks/barra."""
    bars, preco = [], 34000
    for m in range(n):
        bars.append(_bar(m, open_t=preco, close_t=preco + 4,
                         side=side if m == 3 else 0))
        preco += 4
    return bars


class EntryQualityTest(unittest.TestCase):
    def test_aceita_resposta_e_continuidade(self):
        d = evaluate_signal(_serie_boa(), 3)
        self.assertTrue(d.accepted, d)
        self.assertEqual(d.entry_open_ticks, 34016)  # Open de T+1
        self.assertGreater(d.features["dir_imb"], 0.5)
        self.assertEqual(d.features["resposta_ticks"], 4)

    def test_invariancia_futuro(self):
        bars = _serie_boa()
        antes = evaluate_signal(bars, 3)
        # Muta tudo depois da abertura de entrada, inclusive HLC da
        # barra de entrada e barras futuras extremas.
        mutadas = bars[:4] + [
            _bar(4, open_t=34016, close_t=30000, buy=0, sell=99999,
                 high_t=40000, low_t=29000),
            _bar(5, open_t=1, close_t=1, buy=0, sell=99999, side=-1),
            _bar(6, open_t=99999, close_t=99999, side=1),
        ]
        depois = evaluate_signal(mutadas, 3)
        self.assertEqual(antes, depois)
        # Anexar futuro nao muda decisoes passadas.
        rel1 = evaluate(bars)
        rel2 = evaluate(bars + [_bar(30, side=1), _bar(31)])
        self.assertEqual(rel1["filtrado"], rel2["filtrado"])

    def test_absorcao_rejeita_mesmo_com_imb_alto(self):
        bars = _serie_boa()
        # Sinal comprador, agressao forte, preco nao responde.
        bars[3] = _bar(3, open_t=34012, close_t=34012, buy=950, sell=50,
                       side=1)
        d = evaluate_signal(bars, 3)
        self.assertFalse(d.accepted)
        self.assertEqual(d.reason, "absorcao_sem_resposta")

    def test_lacunas_fail_closed(self):
        bars = _serie_boa()
        sem_entrada = bars[:4] + bars[5:]       # falta T+1
        self.assertEqual(evaluate_signal(sem_entrada, 3).reason,
                         "lacuna_ou_troca_sessao")
        longa = _serie_boa(n=12)
        longa[3] = _bar(3, open_t=longa[3].open_ticks,
                        close_t=longa[3].close_ticks, side=0)
        longa[6] = _bar(6, open_t=longa[6].open_ticks,
                        close_t=longa[6].close_ticks, side=1)
        sem_continuidade = [b for i, b in enumerate(longa) if i != 4]
        self.assertEqual(evaluate_signal(sem_continuidade, 5).reason,
                         "lacuna_continuidade")
        outro_dia = bars[:4] + [_bar(4, day=12)]
        self.assertEqual(evaluate_signal(outro_dia, 3).reason,
                         "lacuna_ou_troca_sessao")
        self.assertEqual(evaluate_signal(bars[:4], 3).reason,
                         "sem_barra_seguinte")

    def test_agressao_ausente_ou_zero_rejeita(self):
        for buy, sell in ((None, 200.0), (0.0, 0.0)):
            bars = _serie_boa()
            bars[3] = _bar(3, open_t=34012, close_t=34016, buy=buy,
                           sell=sell, side=1)
            self.assertFalse(evaluate_signal(bars, 3).accepted)
        bars = _serie_boa()
        bars[2] = _bar(2, open_t=34008, close_t=34012, buy=None, sell=None)
        self.assertEqual(evaluate_signal(bars, 3).reason,
                         "agressao_ausente_continuidade")

    def test_custos_exatos_sem_dupla_contagem(self):
        # Compra: +10 ticks brutos -2 derrapagem -R$0,51 = R$7,49.
        self.assertEqual(net_brl(1, 34000, 34010), Decimal("7.49"))
        # Estresse +1/+2 ticks por operacao completa.
        self.assertEqual(net_brl(1, 34000, 34010, stress_ticks=1),
                         Decimal("6.49"))
        self.assertEqual(net_brl(1, 34000, 34010, stress_ticks=2),
                         Decimal("5.49"))
        # Venda espelhada e trade zerado paga custo+derrapagem.
        self.assertEqual(net_brl(-1, 34010, 34000), Decimal("7.49"))
        self.assertEqual(net_brl(1, 34000, 34000), Decimal("-2.51"))

    def test_avaliacao_base_vs_filtrado_e_teto(self):
        bars = _serie_boa(n=30)
        # Segundo sinal bom apos a saida do primeiro (horizonte 5).
        bars[12] = _bar(12, open_t=bars[12].open_ticks,
                        close_t=bars[12].close_ticks, side=1)
        rel = evaluate(bars)
        self.assertEqual(rel["candidate_id"], CANDIDATE_ID)
        self.assertEqual(rel["filtrado"]["operacoes"], 2)
        self.assertEqual(rel["base_sem_filtro"]["operacoes"], 2)
        # Entrada 34016, saida Open +5min = 34036: 20-2-0,51.
        esperado = Decimal("17.49") * 2
        self.assertEqual(Decimal(rel["filtrado"]["liquido_brl"]), esperado)
        self.assertEqual(
            Decimal(rel["filtrado"]["liquido_mais2ticks_brl"]),
            esperado - Decimal("4"))
        # Teto 1/dia limita as duas variantes igualmente.
        rel1 = evaluate(bars, EntryQualityConfig(teto_dia=1))
        self.assertEqual(rel1["filtrado"]["operacoes"], 1)
        self.assertEqual(rel1["base_sem_filtro"]["operacoes"], 1)

    def test_sem_saida_contemporanea_nao_inventa_fill(self):
        bars = _serie_boa(n=8)  # saida seria minuto 9, ausente
        rel = evaluate(bars)
        self.assertEqual(rel["filtrado"]["operacoes"], 0)
        self.assertEqual(rel["base_sem_filtro"]["operacoes"], 0)

    def test_fingerprint_muda_com_config(self):
        self.assertNotEqual(EntryQualityConfig().fingerprint(),
                            EntryQualityConfig(limiar_score=0.21).fingerprint())
        self.assertEqual(EntryQualityConfig().fingerprint(),
                         EntryQualityConfig().fingerprint())

    def test_ordem_e_duplicidade_rejeitadas(self):
        bars = _serie_boa()
        with self.assertRaises(ValueError):
            evaluate(bars + [bars[-1]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
