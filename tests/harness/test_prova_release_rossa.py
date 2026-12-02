"""Prova TV-ARC-014 (W-ARC-014): test fallito voluto per verificare che la release sia bloccata.
Viene rimosso subito dopo la prova; non deve mai arrivare su main."""


def test_fallimento_voluto():
    assert False, "fallimento voluto: la release deve risultare bloccata"
