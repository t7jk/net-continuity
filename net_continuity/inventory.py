"""Mapa urzadzen sieci domowej (klucz: MAC) i wybor kotwic.

Kotwica = urzadzenie, ktore prawie zawsze jest w sieci (kamera, drukarka, router, IoT).
Wynik obecnosci to srednia wykladnicza (EWMA): kazdy skan dodaje 1 (jest) albo 0 (brak),
wiec telefony i laptopy, ktore wychodza z domu, szybko spadaja ponizej progu.
Mapa jest aktualizowana tylko w sieci domowej, wiec IP w mapie to zawsze adresy domowe.
"""
import json
import os
import time

ALPHA = 0.1   # waga nowego skanu; ~10 skanow (100 min) to "pamiec" wyniku


class Inventory:
    def __init__(self, path):
        self.path = path
        self.devices = {}   # mac -> {ip, vendor, score, seen, first_seen, last_seen}
        self.scans = 0
        if os.path.exists(path):
            data = json.load(open(path, encoding="utf-8"))
            self.devices = data.get("devices", {})
            self.scans = data.get("scans", 0)

    def update(self, found, now=None):
        """found: {mac: (ip, vendor)} z pelnego skanu sieci domowej."""
        now = int(now or time.time())
        self.scans += 1
        for mac, dev in self.devices.items():
            present = mac in found
            dev["score"] = round((1 - ALPHA) * dev["score"] + ALPHA * present, 4)
        for mac, (ip, vendor) in found.items():
            dev = self.devices.setdefault(mac, {"score": 1.0, "seen": 0, "first_seen": now})
            dev.update(ip=ip, last_seen=now, seen=dev["seen"] + 1)
            if vendor and vendor != "(Unknown)":
                dev["vendor"] = vendor

    def anchors(self, min_score, min_seen, extra=(), exclude_ip=None):
        """{mac: home_ip} urzadzen stale obecnych."""
        return {
            mac: d["ip"] for mac, d in self.devices.items()
            if d["ip"] != exclude_ip
            and (mac in extra or (d["score"] >= min_score and d["seen"] >= min_seen))
        }

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"scans": self.scans, "devices": self.devices}, f, indent=1, sort_keys=True)
        os.replace(tmp, self.path)
