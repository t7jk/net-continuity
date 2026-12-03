"""Czysta logika decyzji (bez sieci) - latwa do testow jednostkowych.

Zasady (uzgodnione z uzytkownikiem 2026-12-03):
- Wiekszosc kotwic odpowiada pod domowym IP -> siec bez zmian (nawet gdy router jest wylaczony).
- Kotwice milcza >= confirm_delay, DHCP oferuje INNA podsiec i wiekszosc znalezionych tam
  kotwic (po MAC) ma nowe IP -> nowy router/nowa siec: przelaczamy od razu.
- Bez dowodu z MAC przelaczamy dopiero po timeout (jak dawny netfallback).
- Brak oferty DHCP albo oferta w sieci domowej -> nic nie zmieniamy (np. brak pradu).
"""

STAY, WAIT, SWITCH = "stay", "wait", "switch"


def ratio(part, whole):
    return part / whole if whole else 0.0


def home_ok(anchors, answered, quorum):
    """anchors: {mac: ip}; answered: {mac: (ip, vendor)} z zapytania o domowe IP.
    Liczymy tylko odpowiedzi z tym samym MAC pod tym samym IP. Bez kotwic: nie wiemy -> True."""
    if not anchors:
        return True
    hits = sum(1 for mac, ip in anchors.items() if answered.get(mac, (None,))[0] == ip)
    return ratio(hits, len(anchors)) >= quorum


def moved_ratio(anchors, found_in_new_net):
    """Udzial kotwic znalezionych (po MAC) w nowej podsieci."""
    return ratio(sum(1 for mac in anchors if mac in found_in_new_net), len(anchors))


def decide_switch(silent_for, offer_is_foreign, moved, cfg):
    """silent_for: s od kiedy kotwice milcza; moved: wynik moved_ratio albo None (nie skanowano)."""
    if silent_for < cfg.confirm_delay:
        return WAIT
    if not offer_is_foreign:
        return STAY
    if moved is not None and moved >= cfg.quorum:
        return SWITCH
    if silent_for >= cfg.timeout:
        return SWITCH
    return WAIT
