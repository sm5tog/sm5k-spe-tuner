from spe_remote_tune import RemoteTune


def latest(**over):
    state = {"flags": {"alarm": False}, "timestamp": 100.0, "trx_active": {0: False, 1: False}, "tune_active": {0: False, 1: False},
             "freq_rx0": 14025000, "freq_rx1": 7030000}
    state.update(over)
    return state


def refusal(request=None, state=None, now=100.5, busy=False, port=40001):
    return RemoteTune.refusal(request or {"trx": 1, "port": 40001}, state or latest(), now, busy, port)


def test_a_named_receiver_on_the_right_radio_may_tune():
    assert refusal() == ""


def test_refusals():
    assert refusal({"port": 40001}) == "bad receiver"
    assert refusal({"trx": True, "port": 40001}) == "bad receiver"
    assert refusal({"trx": 1, "port": 50001}) == "the tuner is on another radio"
    assert refusal({"trx": 1}) == "the tuner is on another radio"
    assert refusal(now=103.0) == "no telemetry from the amplifier"
    assert refusal(state=latest(flags=None)) == "no telemetry from the amplifier"
    assert refusal(state=latest(flags={"alarm": True})) == "amplifier alarm"
    assert refusal(busy=True) == "a tune is already running"
    assert refusal(state=latest(trx_active={0: True, 1: False})) == "the radio is transmitting"
    assert refusal(state=latest(tune_active={0: False, 1: True})) == "the radio is transmitting"
    assert refusal(state=latest(freq_rx1=None)) == "no frequency from the radio"


def test_outcome():
    tune = RemoteTune()
    number = tune.start()
    assert tune.state() == {"id": number, "running": True, "result": None, "detail": "", "kind": "tune", "band": None}
    tune.finish()
    assert tune.result == "done" and not tune.running
    tune.start()
    tune.error("RF FAIL: power too low")
    tune.finish()
    assert (tune.result, tune.detail) == ("failed", "RF FAIL: power too low")
    tune.start()
    tune.stop()
    tune.finish()
    assert tune.result == "stopped"


def test_a_sweep_needs_a_band_for_vfo_a_on_the_receiver():
    sweep = {"cmd": "sweep", "trx": 1, "port": 40001}
    assert refusal(sweep) == ""                                    # 7.030 MHz is in the 40 m low band
    assert refusal(sweep, latest(freq_rx1=7150000)) == ""
    assert refusal(sweep, latest(freq_rx1=7400000)) == "the frequency is outside the bands"
    assert refusal({"cmd": "tune", "trx": 1, "port": 40001}, latest(freq_rx1=7400000)) == ""   # a tune has no band
    assert refusal(sweep, latest(), busy=True) == "a tune is already running"
    assert refusal(sweep, latest(tune_active={0: False, 1: True})) == "the radio is transmitting"
    assert refusal(sweep, latest(flags={"alarm": True})) == "amplifier alarm"


def test_the_band_is_the_receivers_own_vfo_a():
    assert RemoteTune.band_for(0, latest()) == "20l"
    assert RemoteTune.band_for(1, latest()) == "40l"
    assert RemoteTune.band_for(1, latest(freq_rx1=None)) is None


def test_a_sweep_reports_where_it_is():
    sweep = RemoteTune()
    number = sweep.start("sweep", "20l")
    sweep.note(14001000, 1, 5)
    assert sweep.state() == {"id": number, "running": True, "result": None, "detail": "", "kind": "sweep", "band": "20l",
                             "freq": 14001000, "step": 1, "steps": 5}
    sweep.finish()
    assert sweep.result == "done"
    sweep.start()                                                   # the next one starts clean
    assert sweep.state()["kind"] == "tune" and "freq" not in sweep.state()
