"""net-continuity [run|status] - usluga pilnujaca, by serwer byl osiagalny po zmianie sieci przez router."""
import json
import os
import sys
import time

from . import config
from .inventory import Inventory


def show_status(cfg):
    try:
        st = json.load(open(os.path.join(cfg.run_dir, "status.json")))
        age = int(time.time()) - st.get("time", 0)
        print(f"tryb: {st.get('mode')}  (stan sprzed {age} s)")
        if st.get("anchors") is not None:
            print(f"kotwice odpowiadajace pod domowym IP: {st.get('answered')}/{st.get('anchors')}")
        if st.get("foreign"):
            print(f"nowa siec: {st['foreign']}")
    except FileNotFoundError:
        print("usluga nie dziala (brak status.json)")
    inv = Inventory(os.path.join(cfg.state_dir, "inventory.json"))
    anchors = inv.anchors(cfg.anchor_score, cfg.anchor_min_seen, cfg.extra_anchors)
    print(f"\nmapa sieci: {len(inv.devices)} urzadzen, skanow {inv.scans}")
    for mac, d in sorted(inv.devices.items(), key=lambda x: tuple(map(int, x[1]["ip"].split(".")))):
        mark = "K" if mac in anchors else " "
        print(f" {mark} {d['ip']:<15} {mac}  {d['score']:.2f}  {d.get('vendor', '')}")
    print("\nK = kotwica (prawie zawsze obecna)")


def main():
    cfg = config.load()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "run":
        from .service import Service
        Service(cfg).run()
    elif cmd == "status":
        show_status(cfg)
    else:
        sys.exit("uzycie: net-continuity [run|status]")


if __name__ == "__main__":
    main()
