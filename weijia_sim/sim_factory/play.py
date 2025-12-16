import simpy

from weijia_sim.sim_factory.logger import get_logger
from weijia_sim.sim_factory.outer_rack import OuterRack, OuterRackConfig
from weijia_sim.sim_factory.logger import log

def folder(env, rack: OuterRack):
    i = 0
    while True:
        yield env.timeout(1)
        yield env.process(rack.put(f"paper_in_{i}"))
        i += 1
        log(f"[{env.now:4.1f}] PUT {rack.store.items[-1]},  {rack.snapshot()}")


def inner(env, rack: OuterRack):
    while True:
        yield env.timeout(2)
        paper = yield env.process(rack.get())
        #print("GET ", paper, rack.snapshot())
        log(f"[{env.now:4.1f}] Got  {paper} | {rack.snapshot()}")

get_logger(filename='weijia_sim_play')
env = simpy.Environment()
rack = OuterRack(env, OuterRackConfig(init_upper=7))
#env.process(folder(env, rack))
env.process(inner(env, rack))
env.run(until=10)

