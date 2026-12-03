"""Wywolania narzedzi systemowych (arp-scan, dhcpcd, ip). Jedyny modul, ktory dotyka sieci.

Pulapki:
- arp-scan dziala na surowym gniezdzie, wiec moze pytac o adresy z innej podsieci
  (--arpspa = adres z oferty DHCP), zanim serwer ma tam jakikolwiek adres.
- ARP zamiast ping: kamery i IoT czesto nie odpowiadaja na ICMP, a na ARP musza.
- dhcpcd -T powinien tylko pobrac oferte, ale 2026-12-03 sonda bez wyniku wyczyscila
  resolv.conf i zdjela adres z karty; dlatego nohook/persistent i przywracanie resolv.conf.
"""
import ipaddress
import subprocess

ARP_SCAN = "/usr/sbin/arp-scan"
DHCPCD = "/usr/sbin/dhcpcd"
OUI = "/usr/share/arp-scan/ieee-oui.txt"


def run(cmd, timeout=60):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout


def arp_scan(iface, targets, src_ip=None, retries=2):
    """Zwraca {mac: (ip, vendor)} dla odpowiadajacych. targets: lista IP albo CIDR."""
    if not targets:
        return {}
    cmd = [ARP_SCAN, "-I", iface, "-x", "-g", "-r", str(retries), f"--ouifile={OUI}"]
    if src_ip:
        cmd.append(f"--arpspa={src_ip}")
    _, out = run(cmd + [str(t) for t in targets], timeout=120)
    found = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            found[parts[1].lower()] = (parts[0], parts[2] if len(parts) > 2 else "")
    return found


def link_up(iface):
    try:
        return open(f"/sys/class/net/{iface}/carrier").read().strip() == "1"
    except OSError:
        return False


def read_file(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


def restore_file(path, content):
    """Przywraca tresc pliku, jesli ktos ja zmienil (content=None -> nic nie robi)."""
    if content is not None and read_file(path) != content:
        with open(path, "w") as f:
            f.write(content)


def dhcp_offer(iface, conf_file, resolv="/etc/resolv.conf"):
    """Oferta DHCP bez zmiany konfiguracji: dict(ip, cidr, router, dns) albo None."""
    with open(conf_file, "w") as f:
        f.write("option routers, domain_name_servers, subnet_mask\nnoipv4ll\npersistent\nnohook resolv.conf\n")
    saved = read_file(resolv)
    try:
        _, out = run([DHCPCD, "-f", conf_file, "-4", "-T", "-t", "20", iface], timeout=40)
    except subprocess.TimeoutExpired:
        return None
    finally:
        restore_file(resolv, saved)
    env = {}
    for line in out.splitlines():
        if line.startswith("new_") and "=" in line:
            k, v = line.split("=", 1)
            env[k[4:]] = v.strip("'")
    if "ip_address" not in env or "subnet_cidr" not in env:
        return None
    return {
        "ip": env["ip_address"],
        "cidr": int(env["subnet_cidr"]),
        "router": env.get("routers", "").split()[0] if env.get("routers") else None,
        "dns": env.get("domain_name_servers", "").split(),
    }


def add_addr(iface, iface_addr):
    run(["ip", "addr", "add", str(iface_addr), "brd", "+", "dev", iface])


def del_addr(iface, iface_addr):
    run(["ip", "addr", "del", str(iface_addr), "dev", iface])


def set_default_route(iface, gw):
    """Jedna trasa domyslna przez gw (usuwa inne na tej karcie)."""
    while run(["ip", "route", "del", "default", "dev", iface])[0] == 0:
        pass
    run(["ip", "route", "replace", "default", "via", gw, "dev", iface, "onlink"])


def default_gw(iface):
    _, out = run(["ip", "-4", "route", "show", "default", "dev", iface])
    parts = out.split()
    return parts[parts.index("via") + 1] if "via" in parts else None


def write_resolv(path, nameservers):
    with open(path, "w") as f:
        f.write("# net-continuity: DNS z nowej sieci\n")
        f.writelines(f"nameserver {ns}\n" for ns in nameservers)


def network_of(ip, cidr):
    return ipaddress.ip_interface(f"{ip}/{cidr}").network
