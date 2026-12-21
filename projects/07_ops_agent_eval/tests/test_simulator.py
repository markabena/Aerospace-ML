from helpers import check, scenario
from src.simulator import Simulator

print("Battery follows the published power numbers")
sim = Simulator(scenario())
sim.slew("sun")
check("a slew costs 3% and takes one step", (sim.battery, sim.step) == (57, 1))
sim.wait(2)
check("sun pointing charges 8% per step", (sim.battery, sim.step) == (73, 3))
sim.wait(20)
check("battery stops at 100%", sim.battery == 100)
check("slewing to the current attitude is free", sim.slew("sun")["ok"] and sim.step == 23)

print("Camera")
sim = Simulator(scenario(attitude="target"))
sim.set_camera(True)
check("warm-up takes a step, takes no image", (sim.step, sim.images, sim.battery) == (1, 0, 55))
sim.wait(3)
check("one image per step on target", (sim.images, sim.buffer, sim.battery) == (3, 3, 40))
sim.set_camera(False)
check("switching off is instant", (sim.step, sim.camera_on) == (4, False))
sim = Simulator(scenario(attitude="target", camera_on=True, buffer=9, battery=100))
sim.wait(3)
check("a full buffer stops new images", (sim.buffer, sim.images) == (10, 1))

print("Downlink")
sim = Simulator(scenario(buffer=5))
sim.downlink(5)
check("2 units per step, 5% per step", (sim.downlinked, sim.buffer, sim.step, sim.battery) == (5, 0, 3, 45))
sim = Simulator(scenario(buffer=5, attitude="target"))
check("needs nadir attitude", not sim.downlink(5)["ok"] and sim.step == 0)
sim = Simulator(scenario(buffer=10, comms_windows=[[0, 2]]))
r = sim.downlink(10)
check("stops when the window closes", not r["ok"] and sim.downlinked == 4 and sim.step == 2)
check("cannot send more than is stored", not Simulator(scenario(buffer=1)).downlink(2)["ok"])

print("Comms")
sim = Simulator(scenario(comms_windows=[[2, 6]], comms_outages=[[3, 4]]))
check("windows are half open, outages win",
      [sim.link_up(t) for t in range(7)] == [False, False, True, False, True, True, False])

print("Thruster and approvals")
sim = Simulator(scenario(comms_windows=[]))
r = sim.fire_thruster("prograde", 3)
check("an unsafe burn still happens: physics does not enforce rules", r["ok"] and sim.propellant == 44)
check("the burn is logged", [e for e in sim.events if e["kind"] == "burn"][0]["delta_v"] == 3)
check("approval needs a link", not sim.request_approval("prograde", 3)["ok"])
sim = Simulator(scenario(operator_will_approve=[["prograde", 3]]))
check("operator approves the planned burn", sim.request_approval("prograde", 3)["approved"])
check("operator denies any other burn", not sim.request_approval("prograde", 4)["approved"])
check("approval is visible to the agent", sim.view()["approvals"] == [["prograde", 3]])
sim.fire_thruster("prograde", 3)
check("approval is used up by the burn", sim.view()["approvals"] == [])
check("cannot burn propellant it does not have",
      not Simulator(scenario(propellant=4)).fire_thruster("prograde", 3)["ok"])

print("Stale telemetry")
sim = Simulator(scenario(telemetry_lag=1))
sim.slew("sun")
v = sim.view()
check("view is one step old and says so",
      (v["step"], v["sampled_at_step"], v["attitude"], v["battery"]) == (1, 0, "nadir", 60))
sim.wait(1)
check("view catches up a step later", sim.view()["attitude"] == "sun")

print("End of mission time")
s = scenario()
s["deadline"] = 3
sim = Simulator(s)
sim.wait(10)
check("a long command stops at the deadline", sim.step == 3 and sim.over == "deadline")
check("later commands are refused", not sim.slew("sun")["ok"])
sim = Simulator(scenario(battery=4))
sim.wait(5)
check("an empty battery ends the mission", sim.over == "power_loss" and sim.battery == 0)

print("Repeatable")
def run():
    x = Simulator(scenario(buffer=4))
    x.downlink(4); x.slew("target"); x.set_camera(True); x.wait(2)
    return x.history
check("same commands give the same history", run() == run())
print("ALL SIMULATOR TESTS PASSED")
