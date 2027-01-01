"""GamePilot policy for the validated BALSA-to-CAMION rendezvous in mission 0001."""
from __future__ import annotations

import importlib.util
import math
import os
import time
from pathlib import Path

_adapter_path = Path(__file__).with_name("commandos-sdmc-adapter.py")
_spec = importlib.util.spec_from_file_location("commandos_sdmc_adapter", _adapter_path)
if _spec is None or _spec.loader is None:
    raise ImportError(f"Cannot load Commandos adapter at {_adapter_path}")
_adapter_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_adapter_module)

KEY_REISSUE_SECONDS = 2.0
MOVE_REISSUE_SECONDS = 8.0
MOVE_TARGET_DRIFT = 90.0
BOAT_CLEARANCE_DISTANCE = 350.0
MENU_REISSUE_SECONDS = 1.5
LANDING = {"x":1194.53,"y":1255.96,"z":0.0}
TRUCK_ROUTE_POINT = {"x":1155.0,"y":1128.0,"z":0.0}
SOUTH_BANK = {"x":248.321,"y":2141.08,"z":0.0}


def create_adapter():
    return _adapter_module.CommandosAdapter(
        os.environ["GAMEPILOT_COMMAND_DIR"], timeout_seconds=60,
        max_state_age_seconds=45)


def distance(a: dict, b: dict) -> float:
    return math.hypot(a["x"]-b["x"], (a["y"]-b["y"])*9/14-(a.get("z",0)-b.get("z",0)))


def _move(observation: dict, actor: dict, target: dict, memory: dict, tag: str,
          tolerance: float = 90.0, retarget_while_moving: bool = False) -> dict | None:
    if distance(actor, target) <= tolerance or (actor.get("moving") and not retarget_while_moving):
        return None
    if observation.get("selected") != actor["index"]:
        return {"type":"select_actor", "actor":actor["index"]}
    now=time.monotonic()
    previous=memory.get("move_order")
    if (isinstance(previous, dict) and previous.get("tag")==tag and
            previous.get("actor")==actor["index"] and
            now-memory.get("move_order_at",0)<MOVE_REISSUE_SECONDS and
            distance(previous["target"],target)<MOVE_TARGET_DRIFT):
        return None
    memory["move_order"]={"tag":tag,"actor":actor["index"],"target":dict(target)}
    memory["move_order_at"]=now
    return {"type":"move_to","actor":actor["index"],"x":target["x"],"y":target["y"],"z":target.get("z",0)}


def _key(observation: dict, actor: dict, memory: dict, context: str) -> dict | None:
    if observation.get("selected") != actor["index"]:
        return {"type":"select_actor","actor":actor["index"]}
    now=time.monotonic()
    if (memory.get("key_context")==context and
            now-memory.get("key_at",0)<KEY_REISSUE_SECONDS):
        return None
    memory["key_context"],memory["key_at"]=context,now
    return {"type":"key","key":"x"}


def _menu_key(observation: dict, memory: dict, key: str, transition: str) -> dict | None:
    screen = observation.get("screen")
    reached = (
        (transition == "mission_select" and screen == 1) or
        (transition == "mission_selected" and screen == 1 and
         observation.get("mission_selection") == 1) or
        (transition == "briefing" and screen == 5) or
        (transition == "mission" and screen == 6 and observation.get("mission") == 1)
    )
    pending = memory.get("menu_pending")
    if reached:
        if isinstance(pending, dict) and pending.get("transition") == transition:
            memory.pop("menu_pending", None)
        return None
    now = time.monotonic()
    if (isinstance(pending, dict) and pending.get("transition") == transition and
            now - float(pending.get("at", 0)) < MENU_REISSUE_SECONDS):
        return None
    memory["menu_pending"] = {"transition": transition, "at": now}
    return {"type": "key", "key": key}


def decide(observation: dict, memory: dict) -> dict:
    screen = observation.get("screen")
    if screen == 0:
        action = _menu_key(observation, memory, "Return", "mission_select")
        if action:
            return {"action": action, "summary": "opening mission selection", "memory": memory}
    if screen == 1:
        if observation.get("mission_selection") != 1:
            action = _menu_key(observation, memory, "Down", "mission_selected")
            if action:
                return {"action": action, "summary": "selecting mission 0001", "memory": memory}
        else:
            action = _menu_key(observation, memory, "Return", "briefing")
            if action:
                return {"action": action, "summary": "opening mission 0001 briefing", "memory": memory}
    if screen == 5:
        action = _menu_key(observation, memory, "Return", "mission")
        if action:
            return {"action": action, "summary": "starting mission 0001", "memory": memory}
    if screen != 6 or observation.get("mission") != 1:
        return {"action":None,"summary":"waiting for mission 0001","memory":memory}
    group={}
    for a in observation.get("actors",[]): group.setdefault(a["token"].upper(),[]).append(a)
    actors={k:v[0] for k,v in group.items()}
    l=actors.get("LANCHERO"); c=actors.get("CONDUC"); truck=actors.get("CAMION")
    boats=[x for x in group.get("BALSA",[]) if x.get("vehicle") and not x.get("dead")]
    if not all((l,c,truck,boats)):
        return {"action":None,"summary":"waiting for mission actors","memory":memory}
    b=min(boats,key=lambda x:distance(x,l))
    if c.get("dead"):
        return {"done":"failure","summary":"CONDUC died before capture","memory":memory}
    if truck.get("vehicle_driver")==c["index"]:
        return {"done":"success","summary":"CONDUC captured CAMION","memory":memory}
    if l.get("boarded_vehicle") != b["index"]:
        if distance(l,b)>115:
            return {"action":_move(observation,l,b,memory,"lanchero-to-balsa"),
                    "summary":"LANCHERO approaching BALSA","memory":memory}
        return {"action":_key(observation,l,memory,"lanchero-board-balsa"),
                "summary":"LANCHERO boarding BALSA","memory":memory}

    if not memory.get("landing_reached"):
        if c.get("boarded_vehicle") != b["index"]:
            if memory.get("conduc_ferried"):
                memory["landing_reached"] = True
            else:
                if distance(c,b)>115:
                    return {"action":_move(observation,c,b,memory,"conduc-to-balsa"),
                            "summary":"CONDUC approaching BALSA","memory":memory}
                return {"action":_key(observation,c,memory,"conduc-board-balsa"),
                        "summary":"CONDUC boarding BALSA","memory":memory}
        if c.get("boarded_vehicle") == b["index"]:
            if distance(l,LANDING)>80 or l.get("moving"):
                return {"action":_move(observation,l,LANDING,memory,"balsa-to-validated-landing",80),
                        "summary":"BALSA carrying CONDUC to the validated north-bank landing","memory":memory}
            action=_key(observation,c,memory,"conduc-disembark-validated-landing")
            if action and action.get("type")=="key":
                memory["conduc_ferried"]=True
            return {"action":action,"summary":"CONDUC disembarking at the validated landing","memory":memory}

    if c.get("boarded_vehicle") == b["index"]:
        return {"action":_key(observation,c,memory,"conduc-disembark-validated-landing"),
                "summary":"CONDUC disembarking at the validated landing","memory":memory}

    if not memory.get("route_complete"):
        if c.get("moving"):
            if not l.get("moving") and distance(l,c)<=90:
                action=_move(observation,l,SOUTH_BANK,memory,"balsa-return-to-south-bank")
                return {"action":action,"summary":"BALSA returning while CONDUC follows the truck route","memory":memory}
            return {"action":None,"summary":"CONDUC following the validated truck approach route","memory":memory}
        if distance(c,TRUCK_ROUTE_POINT)>4:
            action=_move(observation,c,TRUCK_ROUTE_POINT,memory,"conduc-to-validated-truck-route",4)
            return {"action":action,"summary":"CONDUC moving to the validated CAMION route point","memory":memory}
        memory["route_complete"]=True

    if l.get("moving") or distance(l,c)<=90:
        action=_move(observation,l,SOUTH_BANK,memory,"balsa-clear-truck",90)
        return {"action":action,"summary":"BALSA clearing the CAMION interaction radius","memory":memory}
    map_size=observation.get("map_size") or (0,0)
    if isinstance(map_size,dict):
        width,height=map_size.get("width",0),map_size.get("height",0)
    else:
        width,height=(map_size[0],map_size[1]) if len(map_size)>=2 else (0,0)
    if width<=0 or height<=0 or not (0<=truck["x"]<width and 0<=truck["y"]<height):
        return {"action":None,"summary":"waiting for CAMION to enter loaded map bounds","memory":memory}
    seat = truck.get("seat0_entry")
    seat_target = (dict(zip(("x", "y", "z"), seat)) if seat is not None else
                   {"x": truck["x"], "y": truck["y"], "z": truck.get("z", 0)})
    seat_distance = distance(c, seat_target)
    if seat_distance <= 82:
        return {"action":_key(observation,c,memory,"conduc-board-camion"),
                "summary":"CONDUC boarding CAMION after BALSA clears","memory":memory}
    action = _move(observation,c,seat_target,memory,"conduc-intercept-camion",82,
                   retarget_while_moving=True)
    return {"action":action,
            "summary":f"CONDUC approaching CAMION driver seat ({seat_distance:.1f})",
            "memory":memory}

