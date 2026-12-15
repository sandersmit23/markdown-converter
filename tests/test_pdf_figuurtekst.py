"""Tekst in een geplakte figuur hoort niet in de zin ernaast (kb WP-132).

Twee uittreksels met de vormen uit de aanleiding (zie `fixtures/pdf/README.md`): onzichtbare tekst in
NIST SP 800-188 en de labels van de piramide in SP 800-226. De tegenvoorbeelden, waar de tekst moet
blijven staan, zijn hier gemaakt: kleine PDF's met één of twee objecten en een structuurboom.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pdf_inspector = pytest.importorskip("pdf_inspector")

from mdconv import sources  # noqa: E402
from mdconv.sources import files, pdf_figuurtekst as fig, pdf_ligaturen, pdf_marge  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "pdf"
ONZICHTBAAR = pdf_ligaturen.met_ligaturen((FIXTURES / "nist-sp-800-188-figuren.pdf").read_bytes()).data
PIRAMIDE = (FIXTURES / "nist-sp-800-226-uittreksel.pdf").read_bytes()


# --------------------------------------------------------------------------
# De twee gevallen uit de aanleiding
# --------------------------------------------------------------------------

def test_de_oude_lezing_zet_de_tekst_in_de_zin():
    md = pdf_inspector.process_pdf_bytes(ONZICHTBAAR).markdown
    assert "data releaseperforming" in md and "DDEE--IIDENTIFYING" in md
    assert "includesSide Channels" in pdf_inspector.process_pdf_bytes(PIRAMIDE).markdown


def test_onzichtbare_tekst_gaat_weg():
    r = fig.zonder_figuurtekst(ONZICHTBAAR, "paginas")
    assert r.data.startswith(ONZICHTBAAR)  # incrementele update: het origineel staat vooraan
    assert [(w["pagina"], w["soort"], w["tekens"]) for w in r.verslag["weggelaten"]] == [
        (1, "onzichtbaar", 2332), (3, "onzichtbaar", 135), (4, "onzichtbaar", 1461)]
    # Van onzichtbare tekst staan alleen de eerste woorden in het verslag.
    assert r.verslag["weggelaten"][0]["begin"].startswith("NIST SP 800-188 DE-IDENTIFYING")
    assert all("tekst" not in w for w in r.verslag["weggelaten"])
    md = "\n".join(files.convert_pdf_pages(ONZICHTBAAR))
    for weg in ("SP800 800", "by31thean", "IIDENTIFYING", "releaseperforming"):
        assert weg not in md
    for n in (1, 2, 3, 4):
        assert len(re.findall(rf"Fig\. {n}\.", md)) == 1


def test_een_afbreking_die_weer_opengaat_houdt_het_origineel():
    """In het hele document staat "scientific" vaker; in dit uittreksel alleen in de onzichtbare tekst, en
    zonder haar voegt pdf-inspector "sci- entific" niet meer samen. Dat is een ander woord, dus weigeren."""
    r = fig.zonder_figuurtekst(ONZICHTBAAR, "document")
    assert r.data is ONZICHTBAAR
    assert "'sci'" in r.verslag["niet_weggelaten"][0]


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_figuurlabels_gaan_weg_en_staan_in_het_verslag(route):
    r = fig.zonder_figuurtekst(PIRAMIDE, route)
    (weg,) = r.verslag["weggelaten"]
    assert (weg["pagina"], weg["soort"], weg["tekens"]) == (1, "figuur", 172)
    assert {"Section 2", "Unit of Privacy", "Side Channels", "Data Collection Exposure"} <= set(weg["tekst"])
    assert "volgorde_anders" not in r.verslag


def test_omzetting_van_de_piramide_in_beide_routes():
    for md in (files._convert_pdf(PIRAMIDE), "\n".join(files.convert_pdf_pages(PIRAMIDE))):
        assert "This includes every possible outcome" in md
        assert "Section 2" not in md and "Side Channels" not in md


def test_verslag_in_het_zijbestand():
    extra = sources._leg_pdf_vast(PIRAMIDE, "tekst", None, None, route="document")
    assert extra["figuurtekst"]["weggelaten"][0]["soort"] == "figuur"


@pytest.mark.parametrize("naam", ["nist-sp-800-53b-uittreksel.pdf", "nist-sp-800-53r5-uittreksel.pdf",
                                  "nist-sp-800-188-uittreksel.pdf"])
def test_een_pdf_zonder_tekst_in_objecten_blijft_gelijk(naam):
    data = (FIXTURES / naam).read_bytes()
    r = fig.zonder_figuurtekst(data)
    assert r.data is data and r.verslag is None


# --------------------------------------------------------------------------
# Wat in aanmerking komt: gemaakte PDF's
# --------------------------------------------------------------------------

ZIN = "De zin van de pagina zelf blijft staan."


def tekst(woorden: str, x: int = 10, y: int = 10) -> bytes:
    return f"BT /F1 12 Tf {x} {y} Td ({woorden}) Tj ET".encode()


def maak(paginas: list[bytes], objecten: dict[str, tuple[bytes, str]], merken: list[list[str]] | None = None,
         *, xrefstroom: bool = False) -> bytes:
    """Een PDF met `paginas` (inhoudsstromen) en Form XObjects {naam: (stroom, extra woordenboek)}.

    `merken[i]` noemt per MCID op pagina i het element in de boom; sleutel 100 in de boom hoort bij een
    object met `/StructParents 100` en heeft één `Figure`. Zonder `merken` is er geen boom."""
    inhoud: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]

    def nieuw(stuk: bytes) -> int:
        inhoud.append(stuk)
        return len(inhoud)

    def stroom(woordenboek: str, data: bytes) -> bytes:
        return f"<< {woordenboek} /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"

    eerste = len(inhoud) + 1
    namen = " ".join(f"/{n} {eerste + i} 0 R" for i, n in enumerate(objecten))
    bronnen = f"/Resources << /Font << /F1 3 0 R >> /XObject << {namen} >> >>"
    for data, extra in objecten.values():
        if "/BBox" not in extra:
            extra += " /BBox [0 0 400 100]"
        nieuw(stroom(f"/Type /XObject /Subtype /Form {bronnen} {extra}", data))
    kinderen, takken = [], []
    wortel = None
    if merken is not None:
        wortel = nieuw(b"")
        for i, rij in enumerate(merken):
            refs = [f"{nieuw(f'<< /Type /StructElem /S /{s} /P {wortel} 0 R >>'.encode())} 0 R" for s in rij]
            takken.append(f"{i} [{' '.join(refs)}]")
        plaatje = nieuw(f"<< /Type /StructElem /S /Plaatje /P {wortel} 0 R >>".encode())
        takken.append(f"100 [{plaatje} 0 R]")
        inhoud[wortel - 1] = ("<< /Type /StructTreeRoot /RoleMap << /Plaatje /Figure >> "
                              f"/ParentTree << /Nums [{' '.join(takken)}] >> >>").encode()
    for i, data in enumerate(paginas):
        c = nieuw(stroom("", data))
        kinderen.append(nieuw(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] {bronnen} "
                              f"/Contents {c} 0 R /StructParents {i} >>".encode()))
    boom = f"/StructTreeRoot {wortel} 0 R" if wortel else ""
    inhoud[0] = f"<< /Type /Catalog /Pages 2 0 R {boom} >>".encode()
    inhoud[1] = (f"<< /Type /Pages /Count {len(kinderen)} /Kids [{' '.join(f'{k} 0 R' for k in kinderen)}] >>").encode()
    uit, plaatsen = bytearray(b"%PDF-1.7\n"), []
    for nr, stuk in enumerate(inhoud, 1):
        plaatsen.append(len(uit))
        uit += f"{nr} 0 obj\n".encode() + stuk + b"\nendobj\n"
    start, size = len(uit), len(inhoud) + 1
    if xrefstroom:
        rijen = b"\0" * 7 + b"".join(b"\1" + p.to_bytes(4, "big") + b"\0\0" for p in (*plaatsen, start))
        uit += f"{size} 0 obj\n".encode() + stroom(f"/Type /XRef /Size {size + 1} /W [1 4 2] /Root 1 0 R", rijen)
        uit += b"\nendobj\n"
    else:
        uit += f"xref\n0 {size}\n0000000000 65535 f\r\n".encode()
        uit += b"".join(f"{p:010d} 00000 n\r\n".encode() for p in plaatsen)
        uit += f"trailer\n<< /Size {size} /Root 1 0 R >>\n".encode()
    return bytes(uit + f"startxref\n{start}\n%%EOF\n".encode())


def pagina(*gebruiken: tuple[str, str], zin: str = ZIN) -> bytes:
    """Een zin met markering 0, en daarna elk object ({naam, merk}) op een eigen plek met markering 1, 2, …"""
    delen = [b"/P << /MCID 0 >> BDC " + tekst(zin, 72, 700) + b" EMC"]
    for i, (naam, merk) in enumerate(gebruiken, 1):
        delen.append(f"/{merk} << /MCID {i} >> BDC q 1 0 0 1 72 {600 - 120 * i} cm /{naam} Do Q EMC".encode())
    return b"\n".join(delen)


def gelezen(data: bytes) -> str:
    return " ".join(i.text for i in pdf_inspector.extract_text_with_positions_bytes(data))


@pytest.mark.parametrize("xrefstroom", [False, True])
def test_object_in_een_figuur(xrefstroom):
    data = maak([pagina(("Fm", "Figure"))], {"Fm": (tekst("Aslabel"), "/Matrix [1 0 0 1 0 0]")}, [["P", "Figure"]],
                xrefstroom=xrefstroom)
    assert "Aslabel" in gelezen(data)
    r = fig._bepaal(data, "document")
    assert r.verslag["weggelaten"] == [{"pagina": 1, "soort": "figuur", "tekens": 7, "tekst": ["Aslabel"]}]
    assert gelezen(r.data) == ZIN


def test_de_rolnaam_van_de_maker_telt():
    data = maak([pagina(("Fm", "Figure"))], {"Fm": (tekst("Aslabel"), "")}, [["P", "Plaatje"]])
    assert fig._bepaal(data, "document").verslag["weggelaten"][0]["soort"] == "figuur"


@pytest.mark.parametrize("merken", [None, [["P", "P"]]])
def test_lopende_tekst_in_een_object_blijft_staan(merken):
    """Zonder boom, of met een boom die `P` zegt: een maker kan zijn hele pagina in een object zetten."""
    data = maak([pagina(("Fm", "P"))], {"Fm": (tekst("Lopende tekst van de pagina."), "")}, merken)
    r = fig._bepaal(data, "document")
    assert r.data is data
    assert "weggelaten" not in r.verslag and r.verslag["behouden"]["paginas"] == [1]


def test_de_naam_van_de_markering_alleen_is_geen_bewijs():
    data = maak([pagina(("Fm", "Figure"))], {"Fm": (tekst("Lopende tekst"), "")}, [["P", "P"]])
    assert fig._bepaal(data, "document").data is data


@pytest.mark.parametrize("x, y, soort", [
    (10, 10, None),              # geheel binnen
    (300, 300, "onzichtbaar"),   # geheel buiten
    (80, 10, None),              # het eerste stuk binnen, de rest buiten
    (10, -5, None),              # alleen de bovenkant van de letters steekt erin
])
def test_een_zichtbaar_teken_houdt_het_object(x, y, soort):
    data = maak([pagina(("Fm", "P"))], {"Fm": (tekst("Oude concepttekst", x, y), "/BBox [0 0 100 50]")}, [["P", "P"]])
    r = fig._bepaal(data, "document")
    if soort is None:
        assert r.data is data
    else:
        assert r.verslag["weggelaten"][0]["soort"] == soort and gelezen(r.data) == ZIN


def test_een_spatie_binnen_de_uitsnede_telt_niet():
    stroom = tekst("Concept", 300, 300) + b" " + tekst(" ", 10, 10)
    data = maak([pagina(("Fm", "P"))], {"Fm": (stroom, "/BBox [0 0 100 50]")})
    assert fig._bepaal(data, "document").verslag["weggelaten"][0]["soort"] == "onzichtbaar"


@pytest.mark.parametrize("knip, onzichtbaar", [(b"0 0 50 50 re W n", True), (b"0 0 500 500 re W n", False)])
def test_een_knippad_op_de_pagina_telt_mee(knip, onzichtbaar):
    inhoud = tekst(ZIN, 72, 700) + b" q " + knip + b" 1 0 0 1 72 300 cm /Fm Do Q"
    data = maak([inhoud], {"Fm": (tekst("Concept"), "")})
    r = fig._bepaal(data, "document")
    assert ("weggelaten" in r.verslag) is onzichtbaar


def test_een_knippad_geldt_tot_de_stand_terugkomt():
    inhoud = tekst(ZIN, 72, 700) + b" q 0 0 50 50 re W n Q q 1 0 0 1 72 300 cm /Fm Do Q"
    data = maak([inhoud], {"Fm": (tekst("Zichtbaar"), "")})
    assert fig._bepaal(data, "document").data is data


def test_gedeeld_object_met_een_gebruik_buiten_een_figuur():
    objecten = {"Fm": (tekst("Gedeeld"), "")}
    paginas = [pagina(("Fm", "Figure")), pagina(("Fm", "P"))]
    data = maak(paginas, objecten, [["P", "Figure"], ["P", "P"]])
    r = fig._bepaal(data, "document")
    assert r.data is data and r.verslag["behouden"]["paginas"] == [1, 2]
    r = fig._bepaal(maak(paginas, objecten, [["P", "Figure"], ["P", "Figure"]]), "document")
    assert [w["pagina"] for w in r.verslag["weggelaten"]] == [1, 2]
    assert "Gedeeld" not in gelezen(r.data)


def test_gedeeld_object_dat_ergens_te_zien_is():
    inhoud = (tekst(ZIN, 72, 700) + b" q 0 0 50 50 re W n 1 0 0 1 72 300 cm /Fm Do Q"
              b" q 1 0 0 1 72 400 cm /Fm Do Q")
    data = maak([inhoud], {"Fm": (tekst("Gedeeld"), "")})
    r = fig._bepaal(data, "document")
    assert r.data is data and r.verslag["behouden"]["paginas"] == [1]


def test_genest_object_hoort_bij_zijn_figuur():
    objecten = {"Buiten": (tekst("Buitenste") + b" q 1 0 0 1 100 0 cm /Binnen Do Q", ""), "Binnen": (tekst("Binnenste"), "")}
    r = fig._bepaal(maak([pagina(("Buiten", "Figure"))], objecten, [["P", "Figure"]]), "document")
    assert r.verslag["weggelaten"][0]["tekst"] == ["Buitenste", "Binnenste"]
    assert gelezen(r.data) == ZIN


def test_genest_object_dat_ook_los_staat_blijft():
    """Het buitenste object houdt zijn `/Resources`, anders raakt het geneste zoek."""
    objecten = {"Buiten": (tekst("Buitenste") + b" q 1 0 0 1 100 0 cm /Binnen Do Q", ""), "Binnen": (tekst("Binnenste"), "")}
    data = maak([pagina(("Buiten", "Figure"), ("Binnen", "P"))], objecten, [["P", "Figure", "P"]])
    r = fig._bepaal(data, "document")
    assert r.verslag["weggelaten"][0]["tekst"] == ["Buitenste"]
    assert r.verslag["behouden"]["paginas"] == [1]
    assert gelezen(r.data).count("Binnenste") == 2 and "Buitenste" not in gelezen(r.data)


def test_object_dat_zijn_eigen_tekst_in_een_figuur_zet():
    """800-226 p. 66: het gebruik heeft geen MCID, de tekst in het object wel (`/StructParents`)."""
    inhoud = tekst(ZIN, 72, 700) + b" /Figure << >> BDC q 1 0 0 1 72 300 cm /Fm Do Q EMC"
    gemerkt = b"/Span << /MCID 0 >> BDC " + tekst("Noisy") + b" EMC"
    r = fig._bepaal(maak([inhoud], {"Fm": (gemerkt, "/StructParents 100")}, [["P"]]), "document")
    assert r.verslag["weggelaten"][0]["tekst"] == ["Noisy"]
    data = maak([inhoud], {"Fm": (gemerkt + b" " + tekst("Los", 10, 50), "/StructParents 100")}, [["P"]])
    assert fig._bepaal(data, "document").data is data


# --------------------------------------------------------------------------
# De ingreep en de controle
# --------------------------------------------------------------------------

def test_alleen_de_tekstoperatoren_gaan_uit_de_stroom():
    stroom = (b"q 0 0 5 5 re f\nBT /F1 9 Tf [(a\\)b) -20 <41>] TJ 1 0 Td (c(d)) Tj\n"
              b"(e) '\n2 3 (f) \" ET\nBI /W 1 /H 1 /BPC 8 ID (Tj EI\n/Im0 Do Q")
    assert fig._zonder_tekst(stroom) == (b"q 0 0 5 5 re f\nBT /F1 9 Tf  1 0 Td \n"
                                         b"\n2 Tw 3 Tc ET\nBI /W 1 /H 1 /BPC 8 ID (Tj EI\n/Im0 Do Q")


def test_woorden_die_vastzaten_aan_figuurtekst():
    figuur = {"Side", "by", "the", "an", "31"}
    c = fig.Counter
    assert fig._onverklaard(c(["includesSide", "by31thean"]), c(["includes"]), figuur) is None
    assert "'sci'" in fig._onverklaard(c(["scientific"]), c(["sci", "entific"]), figuur)
    assert "verdwijnen" in fig._onverklaard(c(["identifiers"]), c(), figuur)
    assert "'includes'" in fig._onverklaard(c(), c(["includes"]), figuur)


def test_een_andere_leesvolgorde_wordt_geteld():
    assert fig._verplaatst("een twee Label drie vier", "een twee drie vier", {"Label"}) == 0
    assert fig._verplaatst("een tweeLabel drie", "een twee drie", {"Label"}) == 0
    assert fig._verplaatst("een twee drie vier", "een drie vier twee", set()) == 1


def test_paginacijfers_lopen_mee():
    class Item:
        def __init__(self, text, y):
            self.text, self.y = text, y

    per = {nr: [Item(f"{nr - 14} ", 50.4), Item("7", 300 + nr)] for nr in range(40, 46)}
    assert fig._paginacijfers(per) == {nr: str(nr - 14) for nr in range(40, 46)}
    assert fig._paginacijfers({1: [Item("7", 50)], 2: [Item("7", 90)]}) == {}


def test_tekst_van_de_pagina_die_verdwijnt_geeft_het_origineel(monkeypatch):
    """De controle ziet het als de ingreep ook iets van de pagina zelf meeneemt."""
    data = maak([pagina(("Fm", "Figure"))], {"Fm": (tekst("Aslabel"), "")}, [["P", "Figure"]])
    echt = fig._update
    monkeypatch.setattr(fig, "_update", lambda d, doc, s: echt(d, doc, s).replace(b"(" + ZIN.encode(), b"(" + ZIN[:-8].encode() + b" " * 8))
    r = fig._bepaal(data, "document")
    assert r.data is data and "weggelaten" not in r.verslag
    assert "verdwijnen andere tekens" in r.verslag["niet_weggelaten"][0]


def test_onzichtbaar_moet_pdfium_ook_vinden(monkeypatch):
    data = maak([pagina(("Fm", "P"))], {"Fm": (tekst("Zichtbaar"), "")})
    monkeypatch.setattr(fig, "_raakt", lambda vlak, klip: False)
    r = fig._bepaal(data, "document")
    assert r.data is data and "ziet er zonder de onzichtbare tekst anders uit" in r.verslag["niet_weggelaten"][0]
