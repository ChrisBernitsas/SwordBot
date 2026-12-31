"""Exercise landing and enchanted hits through the pinned localhost Java server."""

import argparse
from pathlib import Path
from time import monotonic, sleep
import struct

from fixed_rounds_local import BOT, HUMAN, Player, main, varint
from diagnostics.fall_damage_review import review
from physics.movement import ClientMovement, FlatGround, MovementInput, step_movement
from physics.validate_duel import read_trace


def mechanics(server, port, trace, log, players, proxy_ports, _):
    assert proxy_ports is None
    def console(line):
        server.stdin.write(line + "\n")
        server.stdin.flush()

    deadline = monotonic() + 30
    while "Done (" not in log.read_text():
        assert server.poll() is None and monotonic() < deadline
        sleep(.1)
    a, b = Player(port,HUMAN), Player(port,BOT)
    players.extend((a,b))
    deadline = monotonic() + 8
    while not all(f"{name} joined the game" in log.read_text() for name in (HUMAN,BOT)):
        assert monotonic() < deadline
        sleep(.05)
    console("gamerule naturalRegeneration false")
    console("fill -448 4 -625 -438 16 -615 air")
    console("fill -448 3 -625 -438 3 -615 stone")
    console(f"tp {BOT} -443.5 4 -616.5 180 0")
    sleep(1)
    x,z = -443.5,-620.5

    def place(player,name,height):
        console(f"tp {name} {x} {height} {z} 0 0")
        sleep(.25)
        player.position(x,height,z,height==4)
        sleep(.1)

    def land(height, block=False, before_ground=None):
        place(a,HUMAN,height)
        if block:
            a.send(0x08,struct.pack(">qBhBhBBBB",-1,255,268,1,0,0,0,0,0))
            sleep(.1)
        move = ClientMovement((x,height,z),(0,0,0),False)
        while not move.on_ground:
            move = step_movement(move,MovementInput(),FlatGround(4),yaw=0.)
            if move.on_ground and before_ground is not None:
                before_ground()
            a.position(*move.position,move.on_ground)
            sleep(.055)
        a.position(*move.position,True)
        sleep(1.1)

    land(7.)
    land(9.)
    console(f"effect {HUMAN} minecraft:instant_health 1 3")
    console(f"replaceitem entity {HUMAN} slot.hotbar.0 minecraft:wooden_sword 1 0")
    for item in ("helmet","chestplate","leggings","boots"):
        slot = {"helmet":"head","chestplate":"chest","leggings":"legs","boots":"feet"}[item]
        console(f"replaceitem entity {HUMAN} slot.armor.{slot} minecraft:diamond_{item} 1 0")
    sleep(.2)
    land(9.,block=True)
    console(f"effect {HUMAN} minecraft:instant_health 1 3")
    for item in ("helmet","chestplate","leggings","boots"):
        slot = {"helmet":"head","chestplate":"chest","leggings":"legs","boots":"feet"}[item]
        console(f"replaceitem entity {HUMAN} slot.armor.{slot} minecraft:diamond_{item} 1 0 {{ench:[{{id:0s,lvl:4s}}]}}")
    sleep(.2)
    land(9.)

    # Stationary attacks read the weapon attribute after a movement update.
    console(f"tp {BOT} -443.5 4 -618.5 180 0")
    console(f"replaceitem entity {HUMAN} slot.hotbar.0 minecraft:wooden_sword 1 0 {{ench:[{{id:16s,lvl:1s}}]}}")
    sleep(.3)
    place(a,HUMAN,4.)
    rows = read_trace(trace,1,"shutdown",allow_incomplete=True)
    latest = next(r["states"] for r in reversed(rows) if r["type"]=="tick_end")
    target = min(latest,key=lambda p:abs(p["pos"][2]+618.5))["id"]
    a.send(2,varint(target)+varint(1))
    sleep(1.1)
    console(f"tp {HUMAN} {x} 5.1 {z} 0 0")
    sleep(.25)
    for height in (5.0,4.85):
        a.position(x,height,z,False)
        sleep(.075)
    a.send(2,varint(target)+varint(1))
    sleep(1.1)

    for slot in ("head","chest","legs","feet"):
        console(f"replaceitem entity {HUMAN} slot.armor.{slot} minecraft:air")
    actor = next(p["id"] for p in latest if p["id"]!=target)

    def pre_landing_attack():
        b.send(2,varint(actor)+varint(1))
        sleep(.1)

    console(f"replaceitem entity {BOT} slot.hotbar.0 minecraft:wooden_sword 1 0")
    sleep(.2)
    b.position(x,4.,-618.5,True)
    sleep(.2)
    land(9.,before_ground=pre_landing_attack)
    console(f"replaceitem entity {BOT} slot.hotbar.0 minecraft:air")
    sleep(.2)
    b.position(x,4.,-618.5,True)
    sleep(.2)
    land(9.,before_ground=pre_landing_attack)
    console("stop")
    assert server.wait(timeout=15)==0
    rows = read_trace(trace,1,"shutdown")
    falls = list(review(rows,0))
    assert len(falls)==5, falls
    assert all(r["match"] for r in falls[:2]) and all(r["incoming"]==2 for r in falls), falls
    protected = list(review(rows,20))[2]
    assert protected["match"],protected
    rejected, override = falls[3:]
    assert rejected["match"] and rejected["resistance"]>10 and not rejected["accepted"],rejected
    assert override["match"] and override["resistance"]>10 and override["accepted"],override
    assert override["hp_before"]-override["hp_after"] == 1.,override
    attack = [r["incoming"] for r in rows if r["type"]=="damage_begin"]
    assert attack == [6.25,8.75,5.,1.],attack
    print("Vanilla 1.8.9 fall and enchantment controls verified.",flush=True)
    print(falls[:2]+[protected,rejected,override],flush=True)
    print("Raw Sharpness I wood damage, grounded and descending:",attack[:2],flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture",type=Path)
    a = p.parse_args()
    main(mechanics,preserve=a.capture)
