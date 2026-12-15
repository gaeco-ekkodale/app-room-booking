# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Gives a use case the rights RoomBooking needs to see its buildings (gaeco v3).

    python -I tools/rights-roombooking.py [rights] [check]      (default: both)

RoomBooking writes nothing to the graph; it reads the state topic of every use case assigned to
it. The event router puts there only the nodes whose class the use case may read, with the
properties it may read, and a relation only when the use case may read both ends. A use case may
read what any of its user groups may read. Without these rights the buildings stay out of
Raumbuchung and Navigation, and nothing reports an error.

  rights  Group Admin: a class rule Read (it covers every property) in the use case on each class
          RoomBooking reads - IBPDI Building and Address; IFC 4.3 IfcProject, IfcSite, IfcBuilding,
          IfcBuildingStorey, IfcSpace and IfcFurniture with their predefined types (IfcSpaceINTERNAL,
          IfcFurnitureDESK, ...) - in every guideline that holds the class. A class the group
          already reads or writes is left alone, so Write is never lowered to Read.
          GAECO_RIGHT=Write sets Write instead: for a use case whose buildings are created by hand
          in it (Instance editor). RoomBooking itself needs only Read.
  check   per class: the strongest right any group of the use case has on it.

It goes the way the browser goes: the admin signs in with the PluginHost's login client, and the
PluginHost exchanges that token (POST api/plugins/core-access/token) for one of the AccessService's
client. The AccessService changes rules only for its client role admin, which the group Admin
holds. It expands the class rules and publishes them; the event router then sends the classes to
the use case's state topic, and RoomBooking projects the buildings within seconds.

Idempotent; stdlib only. Settings via environment: GAECO_KEYCLOAK, GAECO_PLUGINHOST, GAECO_ACCESS,
GAECO_USE_CASE (name or id, default Demo), GAECO_GROUP (name or id, default Admin),
GAECO_RIGHT (Read or Write, default Read), GAECO_USER and GAECO_PASSWORD (default: the admin of the
local dev realm).
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from urllib.error import HTTPError

KEYCLOAK = os.environ.get("GAECO_KEYCLOAK", "http://localhost:9345")
PLUGINHOST = os.environ.get("GAECO_PLUGINHOST", "http://localhost:5240")
ACCESS = os.environ.get("GAECO_ACCESS", "http://localhost:5131")
ACCESS_CLIENT = "core-access"
USE_CASE = os.environ.get("GAECO_USE_CASE", "Demo")
GROUP = os.environ.get("GAECO_GROUP", "Admin")
RIGHT = os.environ.get("GAECO_RIGHT", "Read")
USER = os.environ.get("GAECO_USER", "admin")
PASSWORD = os.environ.get("GAECO_PASSWORD", "admin")

IFC = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/class/"
IBPDI = "https://ibpdi.org/ontology/2.0/"
# The classes of app.config, matched as app.graph.projector matches them.
CLASSES = [IBPDI + "Building", IBPDI + "Address",
           IFC + "IfcProject", IFC + "IfcSite", IFC + "IfcBuilding", IFC + "IfcBuildingStorey"]
WITH_TYPES = [IFC + "IfcSpace", IFC + "IfcFurniture"]
STRENGTH = {"Read": 1, 2: 1, "Write": 2, 1: 2}

_token = {"value": None, "at": 0.0}
_exchanged = {}


def wanted(cls):
    """True for a class RoomBooking reads; a predefined type is upper case, so IfcSpaceHeater
    is no space."""
    return cls in CLASSES or any(cls == p or (cls.startswith(p) and cls[len(p):].isupper())
                                 for p in WITH_TYPES)


def token():
    if _token["value"] and time.time() - _token["at"] < 120:
        return _token["value"]
    form = urllib.parse.urlencode({
        "grant_type": "password", "client_id": "core-plugin-host-client",
        "username": USER, "password": PASSWORD}).encode()
    try:
        with urllib.request.urlopen(f"{KEYCLOAK}/realms/gaeco/protocol/openid-connect/token", form) as r:
            _token.update(value=json.load(r)["access_token"], at=time.time())
    except HTTPError as e:
        raise SystemExit(f"sign-in of {USER}: HTTP {e.code} - user, password or realm wrong?")
    return _token["value"]


def exchanged_token(client):
    """A token of the service's client, exchanged by the PluginHost for the admin's; kept for two minutes."""
    value, at = _exchanged.get(client, (None, 0.0))
    if value and time.time() - at < 120:
        return value
    # No body, so no content type: the token to exchange is the one in the header.
    req = urllib.request.Request(f"{PLUGINHOST}/api/plugins/{client}/token", method="POST",
                                 headers={"Authorization": f"Bearer {token()}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            value = json.load(r)["access_token"]
    except HTTPError as e:
        raise SystemExit(f"token of {client}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:300]} "
                         f"- is {USER} in the group Admin?")
    _exchanged[client] = (value, time.time())
    return value


def call(url, method="GET", body=None, timeout=120):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": f"Bearer {exchanged_token(ACCESS_CLIENT)}"}
    # Only with a body: the FastEndpoints services answer a GET that names a JSON body with 400.
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8-sig")
            return json.loads(text) if text.strip()[:1] in "[{" else text
    except HTTPError as e:
        raise SystemExit(f"{method} {url}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:500]}")


def find(kind, value):
    for item in call(f"{ACCESS}/api/{kind}"):
        if value.lower() in (item["id"].lower(), item["name"].lower()):
            return item["id"], item["name"]
    raise SystemExit(f"{kind}: no {value!r} in the AccessService")


def holders():
    """{class: {ids of the guidelines that hold it}} for the classes RoomBooking reads."""
    held = {}
    for g in call(f"{ACCESS}/api/Guidelines"):
        for c in call(f"{ACCESS}/api/Guidelines/{g['id']}/classes"):
            if wanted(c["id"]):
                held.setdefault(c["id"], set()).add(g["id"])
    missing = [c.rsplit("/", 1)[-1] for c in CLASSES + WITH_TYPES if c not in held]
    if missing:
        raise SystemExit(f"no guideline of the AccessService holds {missing} - IBPDI or IFC 4.3 not imported?")
    return held


def class_rules(uc, held):
    """[(group id, guideline id, class, right)] of the rules in the use case that cover a whole
    class; a rule on a whole guideline covers each of its classes."""
    rules = []
    for r in call(f"{ACCESS}/api/AccessRules/usecase/{uc}")["rules"]:
        if r.get("propertyId"):
            continue
        g = r["guidelineId"].lower()
        covered = [r["classificationId"]] if r.get("classificationId") else [
            cls for cls, guidelines in held.items() if g in {x.lower() for x in guidelines}]
        rules += [(r["userGroupId"].lower(), g, cls, r["right"]) for cls in covered]
    return rules


def rights(uc, uc_name, group, group_name, held):
    have = {(g, cls) for grp, g, cls, right in class_rules(uc, held)
            if grp == group.lower() and STRENGTH.get(right, 0) >= 1}
    changes = [{"guidelineId": g, "classificationId": cls, "right": RIGHT}
               for cls in sorted(held) for g in sorted(held[cls]) if (g.lower(), cls) not in have]
    if not changes:
        print(f"{uc_name}: {group_name} already reads all {len(held)} classes")
        return
    result = call(f"{ACCESS}/api/AccessRules/usecase/{uc}/usergroup/{group}", "PATCH",
                  {"changes": changes}, timeout=300)
    print(f"{uc_name}: {RIGHT} rules for {group_name} on {len(changes)} classes "
          f"({result.get('added', 0)} added, {result.get('changed', 0)} changed): "
          + ", ".join(sorted({c['classificationId'].rsplit('/', 1)[-1] for c in changes})))


def check(uc, uc_name, held):
    best = {}
    for _grp, _g, cls, right in class_rules(uc, held):
        best[cls] = max(best.get(cls, 0), STRENGTH.get(right, 0))
    names = {0: "-", 1: "Read", 2: "Write"}
    missing = [cls for cls in held if not best.get(cls)]
    print(f"{uc_name}: " + ", ".join(f"{cls.rsplit('/', 1)[-1]} {names[best.get(cls, 0)]}" for cls in sorted(held)))
    if missing:
        sys.exit(f"{uc_name} cannot read {len(missing)} classes RoomBooking needs - run the step rights")


if __name__ == "__main__":
    if RIGHT not in ("Read", "Write"):
        raise SystemExit("GAECO_RIGHT is Read or Write")
    steps = sys.argv[1:] or ["rights", "check"]
    uc, uc_name = find("UseCases", USE_CASE)
    group, group_name = find("UserGroups", GROUP)
    held = holders()
    if "rights" in steps:
        rights(uc, uc_name, group, group_name, held)
    if "check" in steps:
        # The rules are saved at once; the expansion and the router follow within seconds.
        check(uc, uc_name, held)
