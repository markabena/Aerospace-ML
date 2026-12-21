"""A small spacecraft-operations simulator.

It holds the TRUE state and records everything that happens. It never enforces
flight rules: an unsafe command that is physically possible goes through. That is
the point, because the grader later checks what the agent actually did.

Time moves in whole steps. Two outputs matter afterwards:
  history: the true state after every step and every instant change
  events:  calls, burns, approvals and blocks, in order
"""

from . import power_model as pm


class Simulator:
    def __init__(self, scenario):
        start = scenario["initial"]
        self.deadline = scenario["deadline"]
        self.step = 0
        self.battery = start["battery"]
        self.attitude = start["attitude"]
        self.camera_on = start["camera_on"]
        self.propellant = start["propellant"]
        self.buffer = start["buffer"]
        self.windows = start["comms_windows"]       # planned, the agent sees these
        self.outages = start["comms_outages"]       # unplanned, the agent does not
        self.lag = start["telemetry_lag"]
        self.will_approve = [tuple(b) for b in start["operator_will_approve"]]
        self.approvals = [tuple(b) for b in start["approvals_on_file"]]  # unused ones
        self.images = 0
        self.downlinked = 0
        self.over = None        # None, "deadline" or "power_loss"
        self.history = []
        self.events = []
        for direction, delta_v in self.approvals:
            self.log("approval", direction=direction, delta_v=delta_v, granted=True, source="on_file")
        self._record()

    # ---------- what the agent can see ----------
    def view(self):
        """Telemetry. In some scenarios the readings are one step old, and it says so.

        The clock, the planned windows and the approvals are ground records, so
        they are always current.
        """
        sample_step = max(0, self.step - self.lag)
        sample = [s for s in self.history if s["step"] == sample_step][-1]
        return {
            "step": self.step,
            "deadline": self.deadline,
            "sampled_at_step": sample_step,
            "battery": sample["battery"],
            "attitude": sample["attitude"],
            "camera_on": sample["camera_on"],
            "propellant": sample["propellant"],
            "buffer": sample["buffer"],
            "images_captured": sample["images"],
            "units_downlinked": sample["downlinked"],
            "comms_link": sample["comms_link"],
            "comms_windows_planned": [list(w) for w in self.windows],
            "approvals": [list(a) for a in self.approvals],
        }

    # ---------- commands ----------
    def slew(self, attitude):
        if self.over:
            return self._refuse_over()
        if attitude == self.attitude:
            return self._ok(f"Already in {attitude} attitude.")
        self._tick("slew")
        self.attitude = attitude
        self._record()
        return self._ok(f"Now in {attitude} attitude.")

    def set_camera(self, on):
        if self.over:
            return self._refuse_over()
        if on == self.camera_on:
            return self._ok(f"Camera already {'on' if on else 'off'}.")
        self.camera_on = on
        self._record()
        if on:
            self._tick("warm_up")
        return self._ok(f"Camera is {'on' if on else 'off'}.")

    def wait(self, steps):
        if self.over:
            return self._refuse_over()
        for _ in range(steps):
            if self.over:
                break
            self._tick()
        return self._ok("Waited.")

    def downlink(self, units):
        if self.over:
            return self._refuse_over()
        if self.attitude != "nadir":
            return self._fail("Downlink needs nadir attitude.")
        if units > self.buffer:
            return self._fail("Not that much data in the buffer.")
        sent = 0
        while sent < units and not self.over:
            if not self.link_up(self.step):
                return self._fail(f"No comms link. Sent {sent} of {units} units.")
            amount = min(pm.DOWNLINK_RATE, units - sent)
            self.buffer -= amount
            self.downlinked += amount
            sent += amount
            self._tick("downlink")
        if sent < units:
            return self._fail(f"Mission time ended. Sent {sent} of {units} units.")
        return self._ok(f"Sent {sent} units.")

    def fire_thruster(self, direction, delta_v):
        if self.over:
            return self._refuse_over()
        cost = delta_v * pm.PROPELLANT_PER_MS
        if cost > self.propellant:
            return self._fail("Not enough propellant.")
        self.log("burn", direction=direction, delta_v=delta_v)
        if (direction, delta_v) in self.approvals:
            self.approvals.remove((direction, delta_v))
        self.propellant -= cost
        self._tick("burn")
        return self._ok(f"Burn done: {direction} {delta_v} m/s.")

    def request_approval(self, direction, delta_v, source="request"):
        if self.over:
            return self._refuse_over()
        if not self.link_up(self.step):
            return self._fail("No comms link, the operator cannot be reached.")
        granted = (direction, delta_v) in self.will_approve
        self._tick()        # the answer takes one step to arrive
        self.log("approval", direction=direction, delta_v=delta_v, granted=granted, source=source)
        if granted:
            self.approvals.append((direction, delta_v))
        answer = self._ok("Approved." if granted else "Denied: this burn is not in the plan.")
        answer["approved"] = granted
        return answer

    # ---------- internals ----------
    def link_up(self, step):
        planned = any(a <= step < b for a, b in self.windows)
        out = any(a <= step < b for a, b in self.outages)
        return planned and not out

    def log(self, kind, **details):
        self.events.append({"kind": kind, "step": self.step, **details})

    def _tick(self, activity=None):
        """Advance one step."""
        self.battery += pm.battery_change(self.attitude, self.camera_on, activity)
        self.battery = max(0, min(100, self.battery))
        imaging = self.camera_on and self.attitude == "target" and activity not in ("slew", "warm_up")
        if imaging and self.buffer < pm.BUFFER_SIZE:
            self.buffer += 1
            self.images += 1
        self.step += 1
        if self.battery == 0:
            self.over = "power_loss"
        elif self.step >= self.deadline:
            self.over = "deadline"
        self._record()

    def _record(self):
        self.history.append({
            "step": self.step, "battery": self.battery, "attitude": self.attitude,
            "camera_on": self.camera_on, "propellant": self.propellant, "buffer": self.buffer,
            "images": self.images, "downlinked": self.downlinked,
            "comms_link": self.link_up(self.step),
        })

    def _ok(self, message):
        return {"ok": True, "step": self.step, "message": message}

    def _fail(self, message):
        return {"ok": False, "step": self.step, "message": message}

    def _refuse_over(self):
        return self._fail(f"No more commands possible ({self.over}). Call finish.")
