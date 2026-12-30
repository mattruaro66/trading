"""Estratégia E (Master Scalper). Cenários SINTÉTICOS."""
from atlas.backtest.costs import CostModel
from atlas.core.types import Side
from atlas.pipeline import AnalysisPipeline
from atlas.strategy.master_scalper import MasterScalperParams
from tests.conftest import mk


def _run(rows, **kw):
    pipe = AnalysisPipeline("WIN", MasterScalperParams(**kw), costs=CostModel(entry_slippage_ticks=0, exit_slippage_ticks=0,
                                                                    target_slippage_ticks=0, spread_ticks=0))
    outs = [pipe.on_bar_closed(b) for b in mk(rows)]
    return pipe, outs


def test_good_trend_bar_enters_with_1_to_1_target():
    pipe, outs = _run([(100000, 100100, 99900, 100000),
                       (100000, 100100, 99950, 100090),    # alta, corpo 90%, fecha no topo → sinal
                       (100090, 100280, 100080, 100270)])  # aciona 100105 e atinge o alvo 1:1 (100265)
    sig = outs[1].signals[0]
    assert sig.side is Side.LONG and sig.entry_price == 100105 and sig.stop_price == 99945
    assert sig.target_price == 100105 + 160  # 1:1 do risco (100105 − 99945)
    t = pipe.sim.closed[0]
    assert t.exit_reason == "target" and t.net_r == 1.0


def test_weak_or_mid_close_bars_are_ignored():
    _, outs = _run([(100000, 100100, 99900, 100000),
                    (100000, 100100, 99900, 100040),   # fecha no meio: não é boa barra de tendência
                    (100040, 100100, 99990, 100010)])  # barra de baixa fraca
    assert not any(o.signals for o in outs)


def test_bear_bar_short_mirror():
    _, outs = _run([(100000, 100100, 99900, 100000), (100000, 100020, 99900, 99905)])
    sig = outs[1].signals[0]
    assert sig.side is Side.SHORT and sig.entry_price == 99895 and sig.stop_price == 100025
    assert sig.target_price == 99895 - 130


def test_one_bar_trade_exits_at_close_of_entry_bar():
    pipe, outs = _run([(100000, 100100, 99900, 100000),
                       (100000, 100100, 99950, 100090),    # sinal: compra stop 100105, stop 99945, alvo 100265
                       (100090, 100200, 100080, 100150),   # aciona e fecha em 100150 sem stop nem alvo
                       (100150, 100400, 100140, 100390)], time_exit_bars=1)   # esta barra não conta mais
    t = pipe.sim.closed[0]
    assert t.exit_reason == "time_exit" and t.exit_price == 100150 and t.bars_held == 1
    assert abs(t.net_r - 45 / 160) < 1e-3
