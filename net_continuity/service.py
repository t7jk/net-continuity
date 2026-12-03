"""Petla uslugi net-continuity: tryb "home" (siec domowa) i "foreign" (nowa siec po zmianie routera).

Pulapki:
- Adres domowy (192.168.0.11) zostaje na karcie zawsze, takze w trybie foreign: tylko z niego
  da sie zapytac kotwice o domowe IP i wykryc powrot starej sieci.
- Zmiana trasy domyslnej zrywa tunele autossh na chwile; same wracaja (ok. 1-2 min).
- Gdy X.X.X.11 w nowej sieci jest zajety, uruchamiamy dhcpcd jako proces potomny
  (dzierzawa jest wtedy prawdziwa i odnawiana); przy powrocie do domu go zabijamy.
"""
import ipaddress
import json
import os
import signal
import subprocess
import sys
import time

from . import decide, netcmd
from .inventory import Inventory


def log(msg):
    print(msg, flush=True)


class Service:
    def __init__(self, cfg):
        self.cfg = cfg
        os.makedirs(cfg.state_dir, exist_ok=True)
        os.makedirs(cfg.run_dir, exist_ok=True)
        self.inv = Inventory(os.path.join(cfg.state_dir, "inventory.json"))
        self.home = cfg.home_iface          # ip_interface, np. 192.168.0.11/24
        self.mode = "home"
        self.silent_since = None
        self.last_scan = 0
        self.last_probe = 0
        self.foreign = None                 # dict(addr, gw, dhcp) w trybie foreign
        self.foreign_silent_since = None
        self.status = {}

    # --- pomocnicze ---------------------------------------------------------
    def anchors(self):
        c = self.cfg
        return self.inv.anchors(c.anchor_score, c.anchor_min_seen, c.extra_anchors, str(self.home.ip))

    def ask_home_anchors(self, anchors):
        return netcmd.arp_scan(self.cfg.iface, sorted(set(anchors.values())), str(self.home.ip))

    def full_scan(self):
        found = netcmd.arp_scan(self.cfg.iface, [self.home.network], str(self.home.ip))
        self.inv.update(found)
        self.inv.save()
        self.last_scan = time.time()
        log(f"skan sieci domowej: {len(found)} urzadzen, kotwic {len(self.anchors())}")

    def ensure_home(self):
        netcmd.add_addr(self.cfg.iface, self.home)
        if netcmd.default_gw(self.cfg.iface) != self.cfg.home_gw:
            netcmd.set_default_route(self.cfg.iface, self.cfg.home_gw)
            log(f"trasa domyslna przez {self.cfg.home_gw}")

    def save_status(self, **extra):
        self.status.update(mode=self.mode, time=int(time.time()), foreign=self.foreign and
                           {k: v for k, v in self.foreign.items() if k != "dhcp"}, **extra)
        with open(os.path.join(self.cfg.run_dir, "status.json"), "w") as f:
            json.dump(self.status, f, indent=1, default=str)

    # --- tryb home ----------------------------------------------------------
    def tick_home(self):
        if not self.inv.devices:
            self.full_scan()
        anchors = self.anchors()
        answered = self.ask_home_anchors(anchors)
        hits = sum(1 for m, ip in anchors.items() if answered.get(m, (None,))[0] == ip)
        self.save_status(anchors=len(anchors), answered=hits)
        if decide.home_ok(anchors, answered, self.cfg.quorum):
            if self.silent_since:
                log(f"kotwice znow odpowiadaja ({hits}/{len(anchors)}) - siec bez zmian")
            self.silent_since = None
            self.ensure_home()
            # na starcie (pusta mapa) skanujemy co minute, zeby szybko miec kotwice
            every = self.cfg.scan_every if self.inv.scans >= self.cfg.anchor_min_seen else 60
            if time.time() - self.last_scan >= every:
                self.full_scan()
            return
        if not netcmd.link_up(self.cfg.iface):
            if self.silent_since:
                log("brak polaczenia kablowego - czekam, nic nie zmieniam")
            self.silent_since = None
            return
        now = time.time()
        if not self.silent_since:
            self.silent_since = now
            log(f"kotwice milcza ({hits}/{len(anchors)}) - obserwuje")
        silent_for = now - self.silent_since
        if silent_for < self.cfg.confirm_delay or now - self.last_probe < 60:
            return
        self.last_probe = now
        self.probe_new_network(anchors, silent_for)

    def probe_new_network(self, anchors, silent_for):
        offer = netcmd.dhcp_offer(self.cfg.iface, os.path.join(self.cfg.run_dir, "probe.conf"),
                                  self.cfg.resolv)
        self.ensure_home()      # gdyby sonda zdjela adres lub trase domowa
        if not offer:
            log(f"brak oferty DHCP (cisza {int(silent_for)} s) - nic nie zmieniam")
            return
        net = netcmd.network_of(offer["ip"], offer["cidr"])
        foreign = net != self.home.network
        moved = None
        if foreign:
            found = netcmd.arp_scan(self.cfg.iface, [net], offer["ip"])
            moved = decide.moved_ratio(anchors, found)
            log(f"DHCP oferuje {offer['ip']}/{offer['cidr']} przez {offer['router']}; "
                f"kotwice w nowej sieci: {moved:.0%}")
        else:
            log(f"DHCP oferuje adres w sieci domowej ({offer['ip']}) - to nie zmiana sieci")
        verdict = decide.decide_switch(silent_for, foreign, moved, self.cfg)
        if verdict == decide.SWITCH:
            reason = "MAC-i kotwic w nowej sieci" if moved and moved >= self.cfg.quorum else \
                f"brak sieci domowej od {int(silent_for)} s"
            self.switch_to(offer, net, reason)

    def switch_to(self, offer, net, reason):
        iface = self.cfg.iface
        candidate = net.network_address + self.cfg.host_part
        taken = candidate != ipaddress.ip_address(offer["ip"]) and \
            netcmd.arp_scan(iface, [candidate], offer["ip"])
        backup = os.path.join(self.cfg.run_dir, "resolv.conf")
        with open(self.cfg.resolv) as src, open(backup, "w") as dst:
            dst.write(src.read())
        if not taken and candidate in net and offer["router"]:
            addr = ipaddress.ip_interface(f"{candidate}/{net.prefixlen}")
            netcmd.add_addr(iface, addr)
            netcmd.set_default_route(iface, offer["router"])
            if offer["dns"]:
                netcmd.write_resolv(self.cfg.resolv, offer["dns"])
            self.foreign = {"addr": str(addr), "src": str(candidate), "gw": offer["router"], "dhcp": None}
        else:
            conf = os.path.join(self.cfg.run_dir, "dhcpcd.conf")
            with open(conf, "w") as f:
                f.write("option routers, domain_name_servers\nnoipv4ll\n")
            while netcmd.run(["ip", "route", "del", "default", "dev", iface])[0] == 0:
                pass
            proc = subprocess.Popen([netcmd.DHCPCD, "-f", conf, "-4", "-B", "-t", "0", iface])
            self.foreign = {"addr": f"DHCP ({offer['ip']}/{offer['cidr']})",
                            "src": offer["ip"], "gw": offer["router"], "dhcp": proc}
        self.mode = "foreign"
        self.silent_since = None
        self.foreign_silent_since = None
        log(f"NOWA SIEC ({reason}): adres {self.foreign['addr']}, brama {offer['router']}; "
            f"{self.home} zostaje jako alias")
        self.save_status()

    # --- tryb foreign -------------------------------------------------------
    def tick_foreign(self):
        anchors = self.anchors()
        answered = self.ask_home_anchors(anchors)
        if anchors and decide.home_ok(anchors, answered, self.cfg.quorum):
            log("kotwice odpowiadaja pod domowymi adresami - powrot do sieci domowej")
            self.go_home()
            return
        gw = self.foreign["gw"]
        gw_ok = bool(gw) and bool(netcmd.arp_scan(self.cfg.iface, [gw], self.foreign["src"]))
        now = time.time()
        if gw_ok:
            self.foreign_silent_since = None
        else:
            self.foreign_silent_since = self.foreign_silent_since or now
            if now - self.foreign_silent_since >= self.cfg.timeout:
                log(f"brama {gw} nowej sieci milczy {self.cfg.timeout} s - wracam do ustawien domowych")
                self.go_home()
                return
        self.save_status(gateway_ok=gw_ok)

    def go_home(self):
        f = self.foreign or {}
        proc = f.get("dhcp")
        if proc:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        elif f.get("addr"):
            netcmd.del_addr(self.cfg.iface, f["addr"])
        backup = os.path.join(self.cfg.run_dir, "resolv.conf")
        if os.path.exists(backup):
            with open(backup) as src, open(self.cfg.resolv, "w") as dst:
                dst.write(src.read())
            os.remove(backup)
        self.mode, self.foreign = "home", None
        self.ensure_home()
        self.save_status()

    # --- petla --------------------------------------------------------------
    def run(self):
        def stop(*_):
            if self.mode == "foreign":
                log("zatrzymanie uslugi - przywracam ustawienia domowe")
                self.go_home()
            sys.exit(0)
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        log(f"start: {self.cfg.iface}, dom {self.home}, brama {self.cfg.home_gw}")
        while True:
            try:
                self.tick_home() if self.mode == "home" else self.tick_foreign()
            except Exception as e:      # usluga ma zyc dalej; blad trafia do journala
                log(f"blad: {e!r}")
            time.sleep(self.cfg.interval)
