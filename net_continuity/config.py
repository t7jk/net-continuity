"""Konfiguracja net-continuity: wartosci domyslne + nadpisania z /etc/net-continuity.conf.

Plik konfiguracji to proste linie KLUCZ=wartosc (komentarze #). Konfiguracja jest poza
kodem, zeby ta sama usluga dzialala na innym serwerze/sieci bez zmian w Pythonie.
"""
from dataclasses import dataclass, field, fields
import ipaddress

CONF_PATH = "/etc/net-continuity.conf"


@dataclass
class Config:
    iface: str = "enp0s31f6"
    home_addr: str = "192.168.0.11/24"   # adres serwera w sieci domowej (jak w /etc/network/interfaces)
    home_gw: str = "192.168.0.1"
    host_part: int = 11                  # w nowej sieci probujemy X.X.X.<host_part>
    interval: int = 15                   # s miedzy sprawdzeniami kotwic
    scan_every: int = 600                # s miedzy pelnymi skanami sieci (budowa mapy)
    confirm_delay: int = 60              # s ciszy kotwic, po ktorych sprawdzamy DHCP i MAC-i
    timeout: int = 300                   # s ciszy, po ktorych przechodzimy na nowa siec bez dowodu z MAC
                                         # (reboot TP-Link trwa 120-240 s, nie skracac)
    quorum: float = 0.5                  # udzial kotwic: >= quorum odpowiada -> siec bez zmian
    anchor_score: float = 0.7            # min. wynik obecnosci (EWMA), by urzadzenie bylo kotwica
    anchor_min_seen: int = 3             # min. liczba skanow z urzadzeniem
    extra_anchors: list = field(default_factory=list)  # MAC-i zawsze traktowane jako kotwice
    state_dir: str = "/var/lib/net-continuity"
    run_dir: str = "/run/net-continuity"
    resolv: str = "/etc/resolv.conf"

    @property
    def home_iface(self):
        return ipaddress.ip_interface(self.home_addr)


def load(path=CONF_PATH):
    cfg = Config()
    types = {f.name: f.type for f in fields(Config)}
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except FileNotFoundError:
        return cfg
    for line in lines:
        line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        key, val = (s.strip() for s in line.split("=", 1))
        key = key.lower()
        if key not in types:
            continue
        cur = getattr(cfg, key)
        if isinstance(cur, list):
            val = [v.strip().lower() for v in val.split(",") if v.strip()]
        elif isinstance(cur, bool):
            val = val.lower() in ("1", "yes", "true")
        elif isinstance(cur, int):
            val = int(val)
        elif isinstance(cur, float):
            val = float(val)
        setattr(cfg, key, val)
    return cfg
