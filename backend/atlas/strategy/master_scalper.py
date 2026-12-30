"""Estratégia E — "Master Scalper" (regra do usuário).

MODELO EXPERIMENTAL de simulação — não executa ordens reais.

Toda boa barra de tendência — fechando na máxima/mínima ou perto dela — gera uma entrada a favor do movimento:
* barra de alta: fechamento > abertura, corpo ≥ ``min_body`` da amplitude e fechamento no quarto superior
  (``close_pos ≥ min_close_pos``); barra de baixa: espelho;
* entrada: ordem stop 1 tick além da barra (ativação), válida só no candle seguinte;
* stop: 1 tick além da ponta oposta da barra;
* alvo: 1:1 — a mesma distância do risco a partir da entrada (``target_r`` = 1).
Sem filtros de contexto: TODAS as barras que se qualificarem são operadas, inclusive com posições simultâneas.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from atlas.contracts.specs import get_spec
from atlas.core.types import Side, Symbol
from atlas.price_action.engine import PriceActionSnapshot
from atlas.strategy.base import Criterion, SetupEvaluation, Signal, StrategySpec, params_hash

STRATEGY_ID = "master_scalper"
STRATEGY_VERSION = "1.0.0"

SPEC = StrategySpec(
    strategy_id=STRATEGY_ID, version=STRATEGY_VERSION, name="Master Scalper (usuário)",
    description="Entra a favor de toda boa barra de tendência, com alvo 1:1.",
    context="Nenhum filtro: todas as barras.",
    pattern="Barra de tendência com corpo ≥ 50% e fechamento no quarto extremo a favor.",
    confirmations=("Barra de tendência que fecha na/próxima da máxima (alta) ou mínima (baixa)",),
    entry="Ordem stop 1 tick além da barra, válida no candle seguinte.",
    stop="1 tick além da ponta oposta da barra.",
    target="1:1 do risco a partir da entrada.",
    horizon="Até stop, alvo ou fim do pregão; com time_exit_bars=1, até o fechamento do candle de entrada (one bar trade).",
    cancel_conditions=("Ordem não acionada no candle seguinte",),
    exit_conditions=("Stop", "Alvo", "Fechamento do candle de entrada (one bar trade)", "Fim da sessão"),
    references=("Regra definida pelo usuário ('Master Scalper').",),
)


class MasterScalperParams(BaseModel):
    profile: str = "master_scalper"
    min_body: float = Field(0.5, ge=0, le=1, description="Corpo mínimo (fração da amplitude)")
    min_close_pos: float = Field(0.75, ge=0.5, le=1, description="Fechamento no quarto extremo a favor")
    target_r: float = Field(1.0, gt=0)
    min_risk_ticks: int = Field(2, ge=1)
    be_on_favorable_close: bool = False
    flatten_minutes_before_close: int = Field(5, ge=0, le=60)
    time_exit_bars: int = Field(0, ge=0, description="1 = one bar trade: sai no fechamento do candle de entrada se stop/alvo não forem atingidos")


class MasterScalperStrategy:
    spec = SPEC
    needs_position = True

    def __init__(self, symbol: Symbol | str, params: MasterScalperParams | None = None):
        self.symbol = Symbol(symbol)
        self.params = params or MasterScalperParams()
        self.cs = get_spec(self.symbol)
        self.params_hash = params_hash({**self.params.model_dump(mode="json"), "symbol": self.symbol.value})

    def resolved_params(self) -> dict:
        return self.params.model_dump(mode="json")

    def on_snapshot(self, snap: PriceActionSnapshot, sim=None) -> list[SetupEvaluation]:
        p, bar, m = self.params, snap.bar, snap.metrics
        if not snap.data_ok or not m.range:
            return []
        body = abs(bar.close - bar.open) / m.range
        d = 1 if bar.close > bar.open else -1 if bar.close < bar.open else 0
        cp = m.close_pos if d > 0 else 1 - m.close_pos
        if d == 0 or body < p.min_body or cp < p.min_close_pos:
            return []
        tick = self.cs.tick_size
        entry = self.cs.round_to_tick(bar.high + tick if d > 0 else bar.low - tick)
        stop = self.cs.round_to_tick(bar.low - tick if d > 0 else bar.high + tick)
        risk = abs(entry - stop)
        ok = risk >= p.min_risk_ticks * tick
        crit = (Criterion("M1", "Boa barra de tendência (corpo e fechamento no extremo)", True, round(cp, 2), p.min_close_pos),
                Criterion("M2", "Risco mínimo", ok, self.cs.price_diff_to_ticks(risk), p.min_risk_ticks))
        side = Side.LONG if d > 0 else Side.SHORT
        signal = None
        if ok:
            signal = Signal(
                strategy_id=STRATEGY_ID, strategy_version=STRATEGY_VERSION, params_hash=self.params_hash, profile=p.profile,
                symbol=self.symbol, contract=bar.contract, side=side, signal_bar=bar, setup_label="BARRA DE TENDÊNCIA",
                entry_price=entry, stop_price=stop,
                target_price=self.cs.round_to_tick(entry + d * p.target_r * risk, "down" if d > 0 else "up"),
                risk_points=risk, risk_ticks=self.cs.price_diff_to_ticks(risk), target_r=p.target_r, time_exit_bars=p.time_exit_bars,
                pullback_start_ts=bar.ts_open, criteria=crit, context={"bar": m.as_dict()}, order_type="stop",
                lot_role="entry", be_on_favorable_close=p.be_on_favorable_close)
        return [SetupEvaluation(STRATEGY_ID, side, "BARRA DE TENDÊNCIA", bar, "candidate", crit, ok, bar.ts_open, signal)]
