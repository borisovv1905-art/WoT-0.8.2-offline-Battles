"""Read numeric stats from the local 0.8.2 packed XML vehicle definitions."""
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[2] / "World_of_Tanks/res/scripts/item_defs/vehicles"


def unpack(path):
    data = path.read_bytes()
    if data[:4] != b'EN\xa1b':
        raise ValueError(path)
    end = data.index(b'\0\0', 5)
    keys = data[5:end].decode().split('\0')

    def section(start):
        count, own = struct.unpack_from('<HI', data, start)
        base = start + 6 + 6 * count
        prev = own & 0x0fffffff
        result = {}
        for i in range(count):
            key, desc = struct.unpack_from('<HI', data, start + 6 + i * 6)
            stop = desc & 0x0fffffff
            kind = desc >> 28
            raw = data[base+prev:base+stop]
            if kind == 0:
                value = section(base+prev)
            elif kind == 2:
                value = int.from_bytes(raw, 'little', signed=True)
            elif kind == 3:
                value = struct.unpack('<' + 'f' * (len(raw)//4), raw)
                if len(value) == 1:
                    value = value[0]
            else:
                value = raw.decode(errors='replace')
            result[keys[key]] = value
            prev = stop
        return result
    return section(end+2)


def profiles(root=ROOT):
    rows = []
    for path, gun, slope, pike in (
            ("ussr/is-3.xml", "_122mm_BL-9", 53, 30),
            ("germany/pzvib_tiger_ii.xml", "_105mm_KwK46_L68", 50, 0)):
        tank = unpack(root / path)
        components = root / path.split('/')[0] / "components"
        turret = max((t for t in tank["turrets0"].values() if gun in t["guns"]), key=lambda t: t["maxHealth"])
        chassis = list(tank["chassis"].values())[-1]
        cannon = unpack(components / "guns.xml")["shared"][gun]
        shells = unpack(components / "shells.xml")
        shell = next(k for k in cannon["shots"] if shells[k]["kind"] == "ARMOR_PIERCING")
        near, far = map(float, cannon["shots"][shell]["piercingPower"].split())
        hull = tank["hull"]
        front, side, _ = [hull["armor"][k] for k in hull["primaryArmor"].split()]
        rows.append(dict(hp=hull["maxHealth"] + turret["maxHealth"],
                         front=front, side=side, slope=slope, pike=pike,
                         turn=chassis["rotationSpeed"],
                         forward=tank["speedLimits"]["forward"] / 3.6,
                         reverse=tank["speedLimits"]["backward"] / 3.6,
                         reload=float(turret["guns"][gun]["reloadTime"]),
                         alpha=shells[shell]["damage"]["armor"], near=near, far=far))
    return rows
