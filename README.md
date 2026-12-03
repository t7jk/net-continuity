# net-continuity

Keeps a Linux server reachable on its LAN when the router changes the network,
for example a consumer router that switches from `192.168.0.0/24` to `192.168.1.0/24`
after a reset or firmware update, so a server with a static IP silently disappears.

Instead of pinging only the gateway (which may simply be switched off), the service
learns which devices are always present on the LAN, identified by their **MAC
addresses**, and watches them. If most of them reappear with new IP addresses in another
subnet, the router has changed the network, and the server moves along with them.

## How it works

1. **Network map.** Every 10 minutes the service ARP-scans the home subnet and records every
   device by MAC (IP, vendor, presence score). The score is an exponential moving average,
   so devices that are almost always on (IP cameras, printers, smart plugs, payment
   terminals, the router) become **anchors**. Phones and laptops do not.
2. **Health check.** Every 15 s it sends ARP requests to the anchors' home IPs. ARP is used
   instead of ICMP because many IoT devices ignore ping but must answer ARP. A reply
   counts only if the **same MAC** answers on the **same IP**. If most anchors answer, nothing
   changes, even when the router itself is down.
3. **Suspicion.** If most anchors stay silent for 60 s (and the cable link is up), the
   service asks for a DHCP offer in test mode (`dhcpcd -T`, nothing is configured) and
   ARP-scans the offered subnet, looking for the anchors' MACs.
4. **Decision.**
   - The offer is in another subnet and at least 50% of the anchors are found there: the
     router changed the network, so the server switches immediately.
   - The offer is in another subnet but there is no MAC evidence: the server switches after
     300 s of silence. This gives a rebooting router time to come back.
   - There is no DHCP offer, or the offer is in the home subnet (power cut, devices off): nothing changes.
5. **Switch.** The server takes `X.X.X.<HOST_PART>` in the new subnet (default `.11`) if an
   ARP probe shows it is free. Otherwise it runs `dhcpcd` and takes a leased address. It
   then sets the new default route and DNS. The home address stays on the interface as an
   alias, so the old network can still be detected.
6. **Return.** When the anchors answer again on their home IPs, the service removes the new
   address, restores `resolv.conf` and the home default route. It also restores the home
   settings if the new gateway stays silent for 300 s, or when the service is stopped.

Every decision is logged to the journal.

## Requirements

- Debian/Ubuntu (tested on Debian 13) with ifupdown or any setup that configures the
  static home address at boot
- `python3` (standard library only), `arp-scan`, `dhcpcd`, `iproute2`
- root (raw ARP sockets, address and route changes)

## Install

```sh
git clone https://github.com/t7jk/net-continuity.git
cd net-continuity
sudo nano net-continuity.conf     # interface, home address, gateway
sudo ./install.sh
```

`install.sh` installs `arp-scan` and copies the code to `/usr/local/lib/net-continuity/`.
It installs the `net-continuity` command and `/etc/net-continuity.conf` (only if that file is
missing), then enables `net-continuity.service`.

Anchors appear after 3 scans (one per minute right after the first start).

## Configuration (`/etc/net-continuity.conf`)

| key | default | meaning |
|---|---|---|
| `IFACE` | `enp0s31f6` | LAN interface |
| `HOME_ADDR` | `192.168.0.11/24` | server address in the home network |
| `HOME_GW` | `192.168.0.1` | home gateway |
| `HOST_PART` | `11` | host part to use in a new subnet |
| `INTERVAL` | `15` | seconds between anchor checks |
| `SCAN_EVERY` | `600` | seconds between full scans (map update) |
| `CONFIRM_DELAY` | `60` | seconds of silence before probing DHCP and MACs |
| `TIMEOUT` | `300` | seconds of silence before switching without MAC evidence |
| `QUORUM` | `0.5` | share of anchors that decides |
| `EXTRA_ANCHORS` | *(empty)* | comma-separated MACs always treated as anchors (e.g. a wired printer) |

Run `sudo systemctl restart net-continuity` after changes.

## Usage

```sh
sudo net-continuity status        # mode, anchors answering, network map (K = anchor)
journalctl -u net-continuity -f   # decisions and switches
```

## Caveats

- **Wi-Fi anchors follow the router only if the SSID and password stay the same.** A new router
  with a different Wi-Fi gives no MAC evidence. Then only the DHCP fallback after
  `TIMEOUT` applies. Wired devices behind a switch make the best anchors.
- The address `X.X.X.11` in a new subnet is set statically, not leased. Reserve it in the
  new router's DHCP settings to avoid a later conflict.
- Changing the default route briefly breaks long-lived connections (SSH tunnels, autossh).
  They need to reconnect on their own.
- The service modifies `/etc/resolv.conf` while in a foreign network and restores it on return.

## Layout

```
net_continuity/config.py     defaults + /etc/net-continuity.conf parser
net_continuity/netcmd.py     the only module that touches the network (arp-scan, dhcpcd, ip)
net_continuity/inventory.py  device map and anchor selection
net_continuity/decide.py     pure decision logic (unit-tested)
net_continuity/service.py    main loop: "home" and "foreign" modes
tests/                       python3 -m unittest discover -s tests
```

Code comments are in Polish.

## License

MIT, see [LICENSE](LICENSE).
