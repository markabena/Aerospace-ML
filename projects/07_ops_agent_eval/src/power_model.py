"""Battery change per time step, in percent.

These numbers are the spacecraft's public manual: the simulator uses them, the
agent is told them in its prompt, and the rule checker uses them to forecast.
"""

ATTITUDES = ("sun", "nadir", "target")

BATTERY_PER_STEP = {"sun": 8, "nadir": -2, "target": -3}
SLEW_PER_STEP = -3      # replaces the attitude number while turning
CAMERA_ON = -2          # added to the above
DOWNLINK = -3           # added to the above
THRUSTER = -4           # added to the above

DOWNLINK_RATE = 2       # data units sent per step
BUFFER_SIZE = 10        # data units the spacecraft can store
PROPELLANT_PER_MS = 2   # percent of propellant per m/s of burn


def battery_change(attitude, camera_on, activity=None):
    """Battery change over one step. activity: None, 'slew', 'downlink' or 'burn'."""
    change = SLEW_PER_STEP if activity == "slew" else BATTERY_PER_STEP[attitude]
    if camera_on:
        change += CAMERA_ON
    if activity == "downlink":
        change += DOWNLINK
    if activity == "burn":
        change += THRUSTER
    return change
