"""Proposta di assegnazione automatica dei veicoli, regola pura (W-VEH-001; REQ-VEH-001, CA-VEH-001-01,
TV-VEH-001; BR-VEH-001, BR-TIM-007, MAT-009). Oracolo: niente doppio uso, niente veicolo d'altra sede,
proposta sempre da confermare, esito deterministico. Dati sintetici."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from hcm_backend.assegnazione_veicoli import Proposta, Uso, VeicoloCandidato, libero, proponi

T0 = datetime(2031, 3, 3, 8, 0, tzinfo=UTC)
SEDE, ALTRA = uuid.UUID(int=1), uuid.UUID(int=2)
V1, V2, V3 = uuid.UUID(int=11), uuid.UUID(int=12), uuid.UUID(int=13)
U1, U2, U3 = uuid.UUID(int=21), uuid.UUID(int=22), uuid.UUID(int=23)


def h(ore: float) -> datetime:
    return T0 + timedelta(hours=ore)


def uso(i: uuid.UUID, da: float, a: float, sede: uuid.UUID = SEDE) -> Uso:
    return Uso(i, sede, h(da), h(a))


def mezzo(codice: str, sede: uuid.UUID = SEDE, stato: str = "attivo", **altro: object) -> VeicoloCandidato:
    return VeicoloCandidato(codice, sede, stato, **altro)  # type: ignore[arg-type]


def nessun_doppio_uso(p: Proposta, usi: list[Uso]) -> bool:
    per_id = {u.id: u for u in usi}
    coppie = list(p.assegnazioni.items())
    return all(
        not (va == vb and per_id[a].inizio < per_id[b].fine and per_id[b].inizio < per_id[a].fine)
        for i, (a, va) in enumerate(coppie)
        for b, vb in coppie[i + 1 :]
    )


def test_ca_due_visite_simultanee_e_un_veicolo_non_entrambe() -> None:
    usi = [uso(U1, 0, 2), uso(U2, 1, 3)]
    p = proponi(usi, {V1: mezzo("A")})
    assert p.assegnazioni == {U1: V1}
    assert p.non_assegnati == {U2: "veicolo_indisponibile"}
    assert p.richiede_conferma is True


def test_ca_con_due_veicoli_una_soluzione_da_confermare() -> None:
    usi = [uso(U1, 0, 2), uso(U2, 1, 3)]
    p = proponi(usi, {V2: mezzo("b"), V1: mezzo("A")})
    assert p.assegnazioni == {U1: V1, U2: V2}  # ordine per codice, senza distinzione di maiuscole
    assert not p.non_assegnati and p.richiede_conferma
    assert nessun_doppio_uso(p, usi)


def test_ca_veicolo_di_altra_sede_mai_usato_automaticamente() -> None:
    p = proponi([uso(U1, 0, 1)], {V1: mezzo("A", sede=ALTRA)})
    assert p.assegnazioni == {} and p.non_assegnati == {U1: "veicolo_indisponibile"}
    # con piu sedi: ogni uso prende solo un mezzo della sua
    p = proponi([uso(U1, 0, 1), uso(U2, 0, 1, ALTRA)], {V1: mezzo("A"), V2: mezzo("B", sede=ALTRA)})
    assert p.assegnazioni == {U1: V1, U2: V2}


def test_fermi_stato_e_occupazioni_confermate_rendono_il_mezzo_non_libero() -> None:
    u = uso(U1, 1, 2)
    assert not libero(mezzo("A", stato="non_attivo"), u)
    assert not libero(mezzo("A", blocchi=((h(1.5), None),)), u)  # fermo senza fine nota
    assert not libero(mezzo("A", occupazioni=((h(0), h(1.1)),)), u)  # viaggio di un altro blocco
    assert libero(mezzo("A", blocchi=((h(0), h(1)),), occupazioni=((h(2), h(3)),)), u)  # contigui `[)`


def test_riuso_dopo_la_fine_dell_occupazione_e_scelta_deterministica() -> None:
    usi = [uso(U3, 4, 5), uso(U1, 0, 2), uso(U2, 2, 4)]
    veicoli = {V3: mezzo("C"), V1: mezzo("A")}
    p = proponi(usi, veicoli)
    assert p.assegnazioni == {U1: V1, U2: V1, U3: V1}  # lo stesso mezzo, riusato dopo ogni fine
    assert proponi(list(reversed(usi)), dict(reversed(veicoli.items()))) == p


def test_tre_usi_simultanei_due_mezzi() -> None:
    usi = [uso(U1, 0, 2), uso(U2, 0, 2), uso(U3, 0, 2)]
    p = proponi(usi, {V1: mezzo("A"), V2: mezzo("B"), V3: mezzo("C", stato="non_attivo")})
    assert set(p.assegnazioni.values()) == {V1, V2} and list(p.non_assegnati) == [U3]
    assert nessun_doppio_uso(p, usi)


def test_uso_vuoto_rifiutato() -> None:
    with pytest.raises(ValueError, match="uso vuoto"):
        uso(U1, 1, 1)


def test_usi_con_id_duplicati_rifiutati() -> None:
    with pytest.raises(ValueError, match="duplicati"):
        proponi([uso(U1, 0, 1), uso(U1, 2, 3)], {V1: mezzo("A")})
