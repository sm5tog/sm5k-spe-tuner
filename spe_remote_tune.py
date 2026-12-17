"""spe_remote_tune.py - a tune or sweep requested over the control interface (stationhub).

One responsibility: decide whether a requested tune or sweep may start and keep its outcome so the caller can follow
it. The tune itself is manual_tune and the sweep run_tune in spe_tuner_klient.py. The caller always names the receiver
and the TCI port of the radio; the tuner never picks either on its own for a remote request.
"""

from spe_logic import freq_to_band


TELEMETRY_MAX_AGE_S = 2.0


class RemoteTune:
    def __init__(self):
        self.number = 0
        self.running = False
        self.result = None          # None, "done", "failed" or "stopped"
        self.detail = ""
        self.kind = "tune"          # "tune" (one tune at the frequency) or "sweep" (the half band, as the button here)
        self.band = None            # the half band of a sweep, for example "20h"
        self.progress = None        # a sweep: {"freq": Hz, "step": n, "steps": total}
        self._stopped = False

    @staticmethod
    def band_for(trx, latest):
        """The half band of VFO A on the receiver, which is what the sweep button here uses, or None."""
        freq = latest.get("freq_rx1" if trx == 1 else "freq_rx0")
        return freq_to_band(freq) if freq else None

    @staticmethod
    def refusal(request, latest, now, busy, tci_port):
        """Why the tune may not start, or "". The amplifier counts as on when its telemetry is fresh: it may have
        been switched on by another client of spe_ampd, which never sends this one amp_status."""
        trx = request.get("trx")
        if not isinstance(trx, int) or isinstance(trx, bool) or trx not in (0, 1):
            return "bad receiver"
        if request.get("port") != tci_port:
            return "the tuner is on another radio"
        if not latest.get("flags") or now - latest.get("timestamp", 0) > TELEMETRY_MAX_AGE_S:
            return "no telemetry from the amplifier"
        if latest["flags"].get("alarm"):
            return "amplifier alarm"
        if busy:
            return "a tune is already running"
        if any(latest["trx_active"].values()) or any(latest["tune_active"].values()):
            return "the radio is transmitting"
        if not latest.get("freq_rx1" if trx == 1 else "freq_rx0"):
            return "no frequency from the radio"
        if request.get("cmd") == "sweep" and RemoteTune.band_for(trx, latest) is None:
            return "the frequency is outside the bands"
        return ""

    def start(self, kind="tune", band=None):
        self.number += 1
        self.running, self.result, self.detail, self._stopped = True, None, "", False
        self.kind, self.band, self.progress = kind, band, None
        return self.number

    def note(self, freq, step, steps):
        self.progress = {"freq": freq, "step": step, "steps": steps}

    def stop(self):
        if self.running:
            self._stopped = True

    def error(self, text):
        self.detail = str(text)

    def finish(self):
        self.result = "stopped" if self._stopped else "failed" if self.detail else "done"
        self.running = False

    def state(self):
        out = {"id": self.number, "running": self.running, "result": self.result, "detail": self.detail,
               "kind": self.kind, "band": self.band}
        if self.progress:
            out.update(self.progress)
        return out
