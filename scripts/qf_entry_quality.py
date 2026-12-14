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
  autorizada. Sem agressao (None) ou volume zero = indisponivel
  (fail-closed, fora da cobertura comum); nao se reconstrói
  agressao de volume total. NaN/infinito/tipo invalido em preco,
  agressao ou config e rejeitado na construcao (comparacoes com
  NaN sao falsas e nao podem aprovar score).
- Sinal base (ex.: F0) vem de fora (-1/0/+1); este modulo so
  filtra qualidade, nao gera sinal nem inverte lado.
- Fronteiras (auditoria 7685353441): precos OHLC e de entrada/
  saida estritamente positivos; timestamp aware no relogio de
  parede America/Sao_Paulo (naive ou outro fuso rejeitados, sem
  conversao silenciosa); config no dominio -- pesos em [0,1]
  somando 1, limiares de score/imb em [-1,1], absorcao em [0,1],
  horarios de janela naive (hora de parede SP).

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
- Cobertura comum (auditoria 7685277649): oportunidade com dado
  indisponivel para o filtro (agressao ausente/zero na barra ou na
  continuidade, warmup, lacuna de continuidade, valor nao finito)
  e mascarada nos DOIS bracos e fora do diagnostico, separada de
  rejeicao economica (score/imb/resposta/absorcao), que permanece
  no controle. Inelegiveis e sinais fora da janela tambem ficam
  fora do universo comum/diagnostico. Precos nunca sao removidos:
  barras indisponiveis continuam servindo como preco de saida.
- Diagnostico pareado somente nesse universo comum (aceitas vs
  rejeitadas economicas, ignorando ocupacao) e rotulado descritivo:
  nao isola causalidade do filtro porque a ocupacao difere.
- Comparar sempre na mesma cobertura/custos contra a base sem
  filtro e validar em sessoes ineditas pre-fixadas antes de
  qualquer reconsideracao. Nao reotimizar pesos/limiares vendo o
  resultado: mudanca = nova hipotese com novo id.
"""

from __future__ import annotations

import hashlib
import json
import math
import unittest
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

CANDIDATE_ID = "QF-entry-quality-v1"
# WIN: 1 tick = 5 pontos = R$1,00 por contrato.
TICK_BRL_WIN = Decimal("1")
SP_TZ = ZoneInfo("America/Sao_Paulo")


def _int_estrito(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _real_finito(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(float(v)))


def _decimal_finito(v) -> bool:
    return isinstance(v, Decimal) and v.is_finite()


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

    def __post_init__(self):
        # Finitude/tipos: NaN em peso/limiar aprovaria por comparacao
        # falsa; denominadores/limites invalidos idem. Pesos e
        # limiares congelados NAO mudam nesta correcao.
        if not isinstance(self.candidate_id, str) or not self.candidate_id:
            raise ValueError("candidate_id_invalido")
        for nome in ("lookback", "deslocamento_saturacao_ticks",
                     "resposta_minima_ticks",
                     "absorcao_resposta_maxima_ticks", "horizonte_min",
                     "teto_dia", "slippage_ticks_por_perna"):
            if not _int_estrito(getattr(self, nome)):
                raise ValueError(f"config_tipo_invalido:{nome}")
        if self.lookback < 1 or self.deslocamento_saturacao_ticks < 1:
            raise ValueError("config_denominador_invalido")
        if self.horizonte_min < 1 or self.teto_dia < 0:
            raise ValueError("config_limite_invalido")
        if (self.resposta_minima_ticks < 0
                or self.absorcao_resposta_maxima_ticks < 0
                or self.slippage_ticks_por_perna < 0):
            raise ValueError("config_limite_invalido")
        for nome in ("peso_imb", "peso_eficiencia", "peso_continuidade",
                     "peso_deslocamento", "limiar_score",
                     "dir_imb_minimo", "absorcao_imb_minimo"):
            if not _real_finito(getattr(self, nome)):
                raise ValueError(f"config_nao_finita:{nome}")
        pesos = (self.peso_imb, self.peso_eficiencia,
                 self.peso_continuidade, self.peso_deslocamento)
        if any(not 0.0 <= w <= 1.0 for w in pesos):
            raise ValueError("config_peso_fora_dominio")
        if abs(sum(pesos) - 1.0) > 1e-9:
            raise ValueError("config_pesos_soma_diferente_1")
        if not -1.0 <= self.limiar_score <= 1.0:
            raise ValueError("config_limiar_score_fora_dominio")
        if not -1.0 <= self.dir_imb_minimo <= 1.0:
            raise ValueError("config_dir_imb_minimo_fora_dominio")
        if not 0.0 <= self.absorcao_imb_minimo <= 1.0:
            raise ValueError("config_absorcao_imb_fora_dominio")
        if not _decimal_finito(self.custo_brl) or self.custo_brl < 0:
            raise ValueError("config_custo_invalido")
        if not _decimal_finito(self.tick_brl) or self.tick_brl <= 0:
            raise ValueError("config_tick_invalido")
        for nome in ("entrada_inicio", "entrada_corte", "flat_by"):
            horario = getattr(self, nome)
            if not isinstance(horario, time) or horario.tzinfo is not None:
                # Hora de parede SP; time aware nao tem data p/ offset.
                raise ValueError(f"config_horario_invalido:{nome}")
        if not (self.entrada_inicio <= self.entrada_corte <= self.flat_by):
            raise ValueError("config_janela_invalida")

    def fingerprint(self) -> str:
        payload = json.dumps(
            {k: str(v) for k, v in asdict(self).items()},
            sort_keys=True, separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Bar:
    """Barra M1 fechada. Precos em ticks inteiros (WIN: pts/5).

    `at` e o inicio do minuto, aware no relogio de parede
    America/Sao_Paulo. Agressao None = fonte nao forneceu.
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
        if not isinstance(self.at, datetime):
            raise ValueError("timestamp_invalido")
        if self.at.tzinfo is None or self.at.utcoffset() is None:
            raise ValueError("timestamp_naive_sem_fuso")
        # Relogio de parede SP: offset precisa ser o de SP para
        # essa hora local (aceita ZoneInfo SP ou offset fixo igual;
        # rejeita UTC/outro fuso sem converter silenciosamente,
        # pois .time()/.date() sao a janela/sessao da decisao).
        esperado = self.at.replace(tzinfo=SP_TZ).utcoffset()
        if self.at.utcoffset() != esperado:
            raise ValueError("timestamp_fora_fuso_sao_paulo")
        if self.at.second or self.at.microsecond:
            raise ValueError("timestamp_fora_do_minuto")
        if not _int_estrito(self.sinal_base) or self.sinal_base not in (-1, 0, 1):
            raise ValueError("sinal_base_invalido")
        if not isinstance(self.elegivel, bool):
            raise ValueError("elegivel_invalido")
        for v in (self.open_ticks, self.high_ticks, self.low_ticks,
                  self.close_ticks):
            if not _int_estrito(v):
                raise ValueError("preco_nao_inteiro_ou_nao_finito")
            if v <= 0:
                raise ValueError("preco_nao_positivo")
        if not (self.low_ticks <= self.open_ticks <= self.high_ticks
                and self.low_ticks <= self.close_ticks <= self.high_ticks):
            raise ValueError("ohlc_invalido")
        for v in (self.agressao_compra, self.agressao_venda):
            if v is not None and (not _real_finito(v) or v < 0):
                raise ValueError("agressao_invalida_ou_nao_finita")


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
    # True somente se a oportunidade pertence ao universo de
    # cobertura comum (dado do filtro disponivel; rejeicao
    # economica continua comum, indisponibilidade nao).
    cobertura_comum: bool = False


def _imbalance(bar: Bar) -> float | None:
    """Desequilibrio bruto (buy-sell)/(buy+sell); None fail-closed."""
    if bar.agressao_compra is None or bar.agressao_venda is None:
        return None
    if not (_real_finito(bar.agressao_compra)
            and _real_finito(bar.agressao_venda)):
        return None
    total = bar.agressao_compra + bar.agressao_venda
    if not math.isfinite(total) or total <= 0:
        return None
    imb = (bar.agressao_compra - bar.agressao_venda) / total
    return imb if math.isfinite(imb) and -1.0 <= imb <= 1.0 else None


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

    def reject(reason, score=None, features=None, comum=False):
        return Decision(bar.at, side, False, reason, score,
                        features or {}, cobertura_comum=comum)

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

    if not all(math.isfinite(v) for v in
               (dir_imb, eficiencia, continuidade, desloc_norm, score)):
        return reject("valor_nao_finito")
    if (dir_imb >= config.absorcao_imb_minimo
            and resposta <= config.absorcao_resposta_maxima_ticks):
        return reject("absorcao_sem_resposta", score, features, comum=True)
    if dir_imb < config.dir_imb_minimo:
        return reject("imb_alinhado_insuficiente", score, features, comum=True)
    if resposta < config.resposta_minima_ticks:
        return reject("preco_sem_resposta", score, features, comum=True)
    if score < config.limiar_score:
        return reject("score_abaixo_limiar", score, features, comum=True)

    return Decision(bar.at, side, True, "aceita", score, features,
                    entry_at=nxt.at, entry_open_ticks=nxt.open_ticks,
                    cobertura_comum=True)


def net_brl(side: int, entry_open_ticks: int, exit_open_ticks: int,
            config: EntryQualityConfig = EntryQualityConfig(),
            stress_ticks: int = 0) -> Decimal:
    """Liquido de 1 contrato: bruto - custo 1x - derrapagem/perna.

    Derrapagem adversa nas duas pernas (entrada e saida) e estresse
    adicional por operacao completa, sem dupla contagem do custo.
    """
    if not _int_estrito(side) or side not in (-1, 1):
        raise ValueError("side_invalido")
    if not (_int_estrito(entry_open_ticks)
            and _int_estrito(exit_open_ticks)
            and _int_estrito(stress_ticks) and stress_ticks >= 0):
        raise ValueError("preco_ou_estresse_invalido")
    if entry_open_ticks <= 0 or exit_open_ticks <= 0:
        raise ValueError("preco_nao_positivo")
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


_MOTIVOS_INDISPONIVEIS = {
    "agressao_ausente_ou_zero", "agressao_ausente_continuidade",
    "warmup_insuficiente", "lacuna_continuidade", "valor_nao_finito",
}


def evaluate(bars: list[Bar],
             config: EntryQualityConfig = EntryQualityConfig()) -> dict:
    """Base sem filtro vs filtrado, MESMA cobertura/custos.

    Universo comum pre-definido: sinal elegivel na janela, entrada
    consecutiva ate o corte, dado do filtro disponivel e barra de
    saida temporal presente. Indisponibilidade mascara os dois
    bracos (precos preservados para saidas); rejeicao economica
    fica no controle e fora do tratamento. Diagnostico somente
    nesse universo. Politica nao-sobreposta com teto/dia.
    """
    if any(not isinstance(b, Bar) for b in bars):
        raise ValueError("barra_tipo_invalido")
    ats = [b.at for b in bars]
    if ats != sorted(ats) or len(set(ats)) != len(ats):
        raise ValueError("barras_fora_de_ordem_ou_duplicadas")
    by_at = {b.at: b for b in bars}
    decisoes = [(i, evaluate_signal(bars, i, config))
                for i in range(len(bars)) if bars[i].sinal_base != 0]

    oportunidades, indisponiveis, fora_universo, sem_saida = [], 0, 0, 0
    for i, d in decisoes:
        if not d.cobertura_comum:
            if d.reason in _MOTIVOS_INDISPONIVEIS:
                indisponiveis += 1
            else:  # inelegivel, fora da janela, sem entrada etc.
                fora_universo += 1
            continue
        # Decisao comum ja passou janela/entrada consecutiva.
        nxt = bars[i + 1]
        exit_bar = _exit_bar(by_at, nxt.at, config)
        if exit_bar is None:
            sem_saida += 1  # mascarada nos dois bracos, sem fill
            continue
        oportunidades.append((i, d, nxt, exit_bar))

    def run(use_filter: bool) -> list[dict]:
        trades, ocupado_ate, por_dia = [], None, {}
        for i, d, nxt, exit_bar in oportunidades:
            bar = bars[i]
            if use_filter and not d.accepted:
                continue
            if ocupado_ate is not None and nxt.at < ocupado_ate:
                continue
            if por_dia.get(nxt.at.date(), 0) >= config.teto_dia:
                continue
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

    # Diagnostico pareado descritivo: somente universo comum,
    # aceitas vs rejeitadas ECONOMICAS (sem ocupacao/teto).
    diag = {"aceitas": [], "rejeitadas": []}
    for i, d, nxt, exit_bar in oportunidades:
        item = {
            "liquido": net_brl(d.side, nxt.open_ticks,
                               exit_bar.open_ticks, config),
            "liquido_mais1": net_brl(d.side, nxt.open_ticks,
                                     exit_bar.open_ticks, config, 1),
            "liquido_mais2": net_brl(d.side, nxt.open_ticks,
                                     exit_bar.open_ticks, config, 2),
        }
        diag["aceitas" if d.accepted else "rejeitadas"].append(item)

    motivos: dict[str, int] = {}
    for _, d in decisoes:
        motivos[d.reason] = motivos.get(d.reason, 0) + 1
    return {
        "candidate_id": config.candidate_id,
        "config_fingerprint": config.fingerprint(),
        "sinais_base": len(decisoes),
        "motivos": dict(sorted(motivos.items())),
        "cobertura_comum": {
            "oportunidades": len(oportunidades),
            "indisponiveis_mascaradas_dois_bracos": indisponiveis,
            "fora_universo": fora_universo,
            "sem_saida_contemporanea_mascaradas": sem_saida,
        },
        "base_sem_filtro": _aggregate(run(False)),
        "filtrado": _aggregate(run(True)),
        "diagnostico_descritivo_sem_ocupacao": {
            k: _aggregate(v) for k, v in diag.items()
        },
        "limitacoes": [
            "markout em aberturas M1, nao fill tick a tick",
            "sem stop/alvo intrabar; saida somente temporal",
            "nao equivale ao C1 stop50/alvo100; integrar mascara "
            "causal ao driver v2 para comparacao financeira",
            "diagnostico aceitas/rejeitadas nao isola causalidade",
            "pesos/limiares congelados; validar em sessoes ineditas",
        ],
    }


# ---------------------------------------------------------------- testes
def _bar(minute: int, open_t=34000, close_t=None, buy=800.0, sell=200.0,
         side=0, day=11, hour=10, high_t=None, low_t=None, **kw) -> Bar:
    close_t = open_t + 4 if close_t is None else close_t
    return Bar(
        at=datetime(2026, 12, day, hour, minute, tzinfo=SP_TZ),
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
            _bar(5, open_t=10, close_t=10, buy=0, sell=99999, side=-1),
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

    def test_nan_e_nao_finitos_rejeitados(self):
        # Contraprova auditoria 7685277649: NaN passava o score.
        for buy, sell in ((float("nan"), 200.0), (800.0, float("inf")),
                          (float("-inf"), 200.0), (True, 200.0)):
            with self.assertRaises(ValueError):
                _bar(3, buy=buy, sell=sell, side=1)
        with self.assertRaises(ValueError):
            _bar(3, open_t=float("nan"))
        with self.assertRaises(ValueError):
            _bar(3, side=1.0)
        with self.assertRaises(ValueError):
            _bar(3, side=True)
        for kw in ({"peso_imb": float("nan")},
                   {"limiar_score": float("inf")},
                   {"lookback": 0}, {"lookback": True},
                   {"deslocamento_saturacao_ticks": 0},
                   {"custo_brl": Decimal("NaN")},
                   {"tick_brl": Decimal("Infinity")},
                   {"horizonte_min": 0}, {"teto_dia": -1}):
            with self.assertRaises(ValueError, msg=str(kw)):
                EntryQualityConfig(**kw)
        # Pesos/limiares congelados nao mudaram na correcao.
        c = EntryQualityConfig()
        self.assertEqual((c.peso_imb, c.peso_eficiencia,
                          c.peso_continuidade, c.peso_deslocamento,
                          c.limiar_score), (0.45, 0.25, 0.20, 0.10, 0.20))

    def test_cobertura_comum_agressao_ausente_mascara_dois_bracos(self):
        # Contraprova: controle operava sem agressao, tratamento nao.
        for mutar in ("sinal", "continuidade"):
            bars = _serie_boa(n=12)
            if mutar == "sinal":
                bars[3] = _bar(3, open_t=34012, close_t=34016,
                               buy=None, sell=None, side=1)
            else:
                bars[2] = _bar(2, open_t=34008, close_t=34012,
                               buy=None, sell=None)
            rel = evaluate(bars)
            self.assertEqual(rel["base_sem_filtro"]["operacoes"], 0, mutar)
            self.assertEqual(rel["filtrado"]["operacoes"], 0, mutar)
            self.assertEqual(rel["cobertura_comum"]["oportunidades"], 0)
            self.assertEqual(
                rel["cobertura_comum"]
                ["indisponiveis_mascaradas_dois_bracos"], 1)
            diag = rel["diagnostico_descritivo_sem_ocupacao"]
            self.assertEqual(diag["aceitas"]["operacoes"], 0)
            self.assertEqual(diag["rejeitadas"]["operacoes"], 0)

    def test_diagnostico_universo_exclui_inelegivel_e_fora_janela(self):
        # Contraprova: inelegivel entrava no diagnostico.
        bars = _serie_boa(n=12)
        bars[3] = _bar(3, open_t=34012, close_t=34016, side=1,
                       elegivel=False)
        rel = evaluate(bars)
        diag = rel["diagnostico_descritivo_sem_ocupacao"]
        self.assertEqual((diag["aceitas"]["operacoes"],
                          diag["rejeitadas"]["operacoes"]), (0, 0))
        self.assertEqual(rel["base_sem_filtro"]["operacoes"], 0)
        self.assertEqual(rel["cobertura_comum"]["fora_universo"], 1)
        # Sinal antes das 09:15 tambem fora do universo/diagnostico.
        cedo = [_bar(m, hour=9, side=1 if m == 3 else 0)
                for m in range(12)]
        rel2 = evaluate(cedo)
        diag2 = rel2["diagnostico_descritivo_sem_ocupacao"]
        self.assertEqual((diag2["aceitas"]["operacoes"],
                          diag2["rejeitadas"]["operacoes"]), (0, 0))
        self.assertEqual(rel2["base_sem_filtro"]["operacoes"], 0)
        # Rejeicao economica permanece no controle e no diagnostico.
        bars3 = _serie_boa(n=12)
        bars3[3] = _bar(3, open_t=34012, close_t=34012, buy=950,
                        sell=50, side=1)  # absorcao
        rel3 = evaluate(bars3)
        self.assertEqual(rel3["base_sem_filtro"]["operacoes"], 1)
        self.assertEqual(rel3["filtrado"]["operacoes"], 0)
        self.assertEqual(
            rel3["diagnostico_descritivo_sem_ocupacao"]
            ["rejeitadas"]["operacoes"], 1)
        self.assertEqual(rel3["cobertura_comum"]["oportunidades"], 1)

    def test_preco_positivo_fronteira(self):
        # OHLC consistente mas zero/negativo nao e preco WIN valido.
        for base in (0, -100):
            with self.assertRaises(ValueError):
                _bar(3, open_t=base, close_t=base, high_t=base,
                     low_t=base)
        with self.assertRaises(ValueError):
            _bar(3, open_t=34000, close_t=34004, low_t=0)
        for entrada, saida in ((0, 34010), (34000, 0), (-1, 34010)):
            with self.assertRaises(ValueError):
                net_brl(1, entrada, saida)
        self.assertEqual(net_brl(1, 1, 2), Decimal("-1.51"))

    def test_timestamp_sp_fronteira(self):
        from datetime import timezone
        def barra(at):
            return Bar(at=at, open_ticks=34000, high_ticks=34006,
                       low_ticks=33998, close_ticks=34004,
                       agressao_compra=800.0, agressao_venda=200.0)
        # SP aware aceito; offset fixo -03 (igual ao de SP em
        # 2026) tambem, pois a hora de parede e a mesma.
        barra(datetime(2026, 12, 11, 10, 0, tzinfo=SP_TZ))
        barra(datetime(2026, 12, 11, 10, 0,
                       tzinfo=timezone(timedelta(hours=-3))))
        with self.assertRaises(ValueError):  # naive
            barra(datetime(2026, 12, 11, 10, 0))
        with self.assertRaises(ValueError):  # UTC nao converte
            barra(datetime(2026, 12, 11, 13, 0, tzinfo=timezone.utc))
        with self.assertRaises(ValueError):  # fora do minuto
            barra(datetime(2026, 12, 11, 10, 0, 30, tzinfo=SP_TZ))

    def test_config_dominio_pesos_soma_1(self):
        # Pesos validos alternativos somando 1 sao aceitos (a
        # hipotese congelada continua sendo o default).
        EntryQualityConfig(peso_imb=0.4, peso_eficiencia=0.3,
                           peso_continuidade=0.2, peso_deslocamento=0.1)
        for kw in ({"peso_imb": 0.46},            # soma 1,01
                   {"peso_imb": 0.44},            # soma 0,99
                   {"peso_imb": -0.1, "peso_eficiencia": 0.8},
                   {"peso_imb": 1.1, "peso_eficiencia": -0.1},
                   {"limiar_score": 1.01}, {"limiar_score": -1.01},
                   {"dir_imb_minimo": 1.01}, {"dir_imb_minimo": -1.01},
                   {"absorcao_imb_minimo": 1.01},
                   {"absorcao_imb_minimo": -0.01}):
            with self.assertRaises(ValueError, msg=str(kw)):
                EntryQualityConfig(**kw)
        from datetime import timezone
        with self.assertRaises(ValueError):
            EntryQualityConfig(
                entrada_inicio=time(9, 15, tzinfo=timezone.utc))
        c = EntryQualityConfig()
        self.assertAlmostEqual(
            c.peso_imb + c.peso_eficiencia + c.peso_continuidade
            + c.peso_deslocamento, 1.0)

    def test_short_aceito_e_cobertura(self):
        bars, preco = [], 34000
        for m in range(12):
            bars.append(_bar(m, open_t=preco, close_t=preco - 4,
                             buy=200.0, sell=800.0,
                             side=-1 if m == 3 else 0))
            preco -= 4
        d = evaluate_signal(bars, 3)
        self.assertTrue(d.accepted, d)
        self.assertTrue(d.cobertura_comum)
        rel = evaluate(bars)
        self.assertEqual(rel["filtrado"]["operacoes"], 1)
        self.assertEqual(rel["base_sem_filtro"]["operacoes"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
