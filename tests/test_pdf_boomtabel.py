"""Een tabel uit de structuurboom van een PDF (`pdf_boom`, `pdf_boomtabel`; kb WP-133).

De fixture is bijlage A van NIST CSWP 40, zes pagina's: Table 1 en vijf pagina's van de Core-tabel, met drie
paginagrenzen waar een cel of een categorie doorloopt."""

import pathlib
import re
from collections import Counter

import pytest

from mdconv.sources import files, pdf_boomtabel, pdf_marge
from mdconv.sources.pdf_boom import NietLeesbaar, _Teken, _voeg_samen, lees_boom

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "pdf"
CORE = (FIXTURE / "nist-cswp-40-uittreksel.pdf").read_bytes()
CODE = re.compile(r"[A-Z]{2}\.[A-Z]{2}-P\d+:")


@pytest.fixture(autouse=True)
def _lege_cache():
    pdf_boomtabel._cache.clear()
    yield
    pdf_boomtabel._cache.clear()


@pytest.fixture(scope="module")
def document():
    return files._convert_pdf(CORE)


# --------------------------------------------------------------------------
# De Core-tabel
# --------------------------------------------------------------------------

def test_elke_uitkomst_staat_heel_op_een_eigen_regel(document):
    regels = [r for r in document.split("\n\n") if CODE.match(r)]
    assert len(regels) == len({CODE.match(r).group(0) for r in regels}) == 69
    assert ("ID.RA-P3: Potential problematic data actions and associated problems are identified and "
            "monitored.") in regels
    assert "ID.DE-P1: Moved to GV.DE-P1" in regels
    assert ("ID.RA-P2: This Subcategory has been WITHDRAWN to keep Privacy Framework 1.1 Core outcomes "
            "technology-neutral.") in regels


def test_volgorde_van_de_tabel(document):
    regels = document.split("\n\n")
    plek = [next(i for i, r in enumerate(regels) if r.startswith(begin)) for begin in (
        "Function Category Subcategory", "IDENTIFY-P (ID-P):", "Inventory and Mapping (ID.IM-P):", "ID.IM-P1:",
        "ID.IM-P8:", "Business Environment (ID.BE-P):", "ID.BE-P1:", "ID.BE-P4:", "Risk Assessment (ID.RA-P):",
        "ID.RA-P1:", "COMMUNICATE-P (CM-P):", "PROTECT-P (PR-P):", "PR.PT-P4:")]
    assert plek == sorted(plek)


def test_het_merkteken_staat_achter_de_tekst_waar_het_bij_hoort(document):
    regels = document.split("\n\n")
    assert any(r.startswith("ID.RA-P5:") and r.endswith("implemented. A") for r in regels)
    assert any(r.startswith("PR.AA-P2:") and r.endswith("interactions. I") for r in regels)
    assert any(r.startswith("ID.RA-P6:") and r.endswith("assessment process.") for r in regels)
    assert any(r.startswith("IDENTIFY-P") and r.endswith("data processing. A") for r in regels)


def test_een_cel_over_een_paginagrens_is_een_regel(document):
    assert ("used and maintained to increase predictability consistent with the organization’s risk strategy to "
            "protect individuals’ privacy.\n") in document


def test_spaties_en_koppeltekens_zoals_op_de_pagina(document):
    assert "management of privacy risk.\n" in document       # niet "risk ."
    assert "local devices, privacy-preserving cryptography" in document
    assert "renamed GV.DE-P.\n" in document                  # afgebroken als "GV.DE-" / "P."


def test_table_1_is_een_gewone_tabel_met_de_kolommen_van_de_kopregel(document):
    assert "|Function Unique Identifier|Function|Category Unique Identifier|Category|\n|---|---|---|---|\n" in document
    assert "|ID-P|Identify-P|ID.IM-P|Inventory and Mapping|\n|||ID.BE-P|Business Environment|\n" in document


def _woorden(tekst):
    return Counter(re.findall(r"\w+", tekst))


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_er_verdwijnt_alleen_kopregel_en_lopende_kop(route):
    met = files._convert_pdf(CORE) if route == "document" else "\n".join(files.convert_pdf_pages(CORE))
    oud = pdf_marge._markdown(CORE, route)
    oud = oud if isinstance(oud, str) else "\n".join(oud.values())
    weg, bij = _woorden(oud) - _woorden(met), _woorden(met) - _woorden(oud)
    vier = _woorden("NIST CSWP 40 NIST Privacy Framework 1.1 December 8, 2026 Function Category Subcategory")
    assert not bij
    assert weg == sum((vier for _ in range(4)), Counter())


def test_per_pagina_staat_een_uitkomst_op_haar_pagina():
    paginas = files.convert_pdf_pages(CORE)
    assert len(paginas) == 6
    for nr, code in ((2, "ID.BE-P3:"), (3, "ID.BE-P4:"), (4, "CM.AW-P2:"), (5, "CM.AW-P3:"), (6, "PR.DS-P10:")):
        assert [i for i, p in enumerate(paginas, 1) if f"\n{code}" in f"\n{p}"] == [nr]


def test_verslag():
    data, verslagen = files.leesbare_pdf(CORE, "document")
    assert data == CORE  # de bytes blijven gelijk
    een, twee = verslagen["boomtabel"]["tabellen"]
    assert (een["vorm"], een["paginas"], een["rijen"]) == ("tabel", [1], 21)
    assert (twee["vorm"], twee["paginas"], twee["rijen"], twee["uitkomsten"]) == ("regels", [2, 3, 4, 5, 6], 71, 69)
    assert een["tegenspraak"]["codes_in_meer_kolommen"] == 1
    assert twee["tegenspraak"]["twee_codes_in_een_rij"] > 0
    assert twee["tegenspraak"]["code_zonder_tekst"] > 0


# --------------------------------------------------------------------------
# Wanneer niet
# --------------------------------------------------------------------------

def _met_markdown(monkeypatch, wijzig):
    """Wat de stap doet als pdf-inspector iets anders gelezen had."""
    echt = pdf_marge._markdown(CORE, "document")
    monkeypatch.setattr(pdf_marge, "_markdown", lambda data, route: wijzig(echt))
    pdf_boomtabel._cache.clear()
    return pdf_boomtabel.boomtabellen(CORE, "document")


@pytest.mark.parametrize("wijzig", [
    lambda md: md.replace("risk responses", "", 1).replace("Risk responses", "", 1),   # een woord minder
    lambda md: md.replace("Risk responses", "Risk responses responses", 1),             # een woord meer
])
def test_andere_woorden_dan_de_boom_geeft_de_oude_lezing(monkeypatch, wijzig):
    uit = _met_markdown(monkeypatch, wijzig)
    core = uit.verslag["tabellen"][1]
    assert core["niet_vervangen"].startswith("de woorden van de tabel in de boom zijn niet die van")
    assert "vorm" not in core
    assert len(uit.vervangingen[None]) == 1  # Table 1 klopt nog wel


def test_tekst_die_de_boom_mist_houdt_de_vervanging_tegen(monkeypatch):
    # Een alinea midden in de tabel waar de boom niets over zegt, mag niet stil verdwijnen.
    def met_zin(md):
        i = md.index("\n\n", md.index("ID.RA-P3:"))
        return md[:i] + "\n\nEen vergeten zin." + md[i:]

    uit = _met_markdown(monkeypatch, met_zin)
    assert "niet_vervangen" in uit.verslag["tabellen"][1]


def test_zonder_tegenspraak_blijft_de_lezing_van_pdf_inspector(monkeypatch):
    # Dezelfde tabellen, goed gelezen: dan is er niets te vervangen en niets te melden.
    goed = files._convert_pdf(CORE)
    kop = "|Function|Category|Subcategory|\n|---|---|---|\n"
    i = goed.index("Function Category Subcategory")
    rest = [r for r in goed[i:].split("\n\n")[1:] if r.strip()]
    tabel = kop + "\n".join(f"|||{r.strip()}|" if CODE.match(r) else f"||{r.strip()}||" for r in rest)
    assert _met_markdown(monkeypatch, lambda md: goed[:i] + tabel) == pdf_boomtabel.Resultaat(CORE)


def test_een_verwijzing_is_geen_tegenspraak():
    blok = pdf_boomtabel._Blok(None, 0, 0, "|Code|Was|\n|---|---|\n|AB.CD-P1: Eerste|ook AB.CD-P2|\n|AB.CD-P2: Tweede||")
    assert not any(pdf_boomtabel._tegenspraak([blok], [["AB.CD-P1: Eerste", "AB.CD-P2: Tweede"]]).values())


def test_alleen_codes_in_een_cel_zijn_twee_codes():
    blok = pdf_boomtabel._Blok(None, 0, 0, "|Code|Naam|\n|---|---|\n|AB.CD-P AB.CE-P|Eerste Tweede|")
    assert pdf_boomtabel._tegenspraak([blok], [["AB.CD-P", "AB.CE-P"]])["twee_codes_in_een_rij"] == 1


def test_de_vorm_per_regel_vraagt_in_een_kolom_alleen_unieke_codes():
    def tabel(teksten):
        rijen = [{0: pdf_boomtabel._Cel(t, 1)} for t in teksten]
        return pdf_boomtabel._Tabel(["Uitkomst", "x"], rijen, [1], Counter(), 0, 0)

    assert pdf_boomtabel._als_regels(tabel(["AB.CD-P1: een", "AB.CD-P2: twee"]))
    assert pdf_boomtabel._als_regels(tabel(["AB.CD-P1: een", "zonder code"])) is None
    assert pdf_boomtabel._als_regels(tabel(["AB.CD-P1: een", "AB.CD-P1: nog eens"])) is None


@pytest.mark.parametrize("naam", ["nist-sp-800-226-uittreksel.pdf", "nist-sp-800-188-figuren.pdf",
                                  "nist-sp-800-53b-uittreksel.pdf"])
def test_een_andere_pdf_blijft_gelijk(naam):
    data = (FIXTURE / naam).read_bytes()
    for route in pdf_marge.ROUTES:
        assert pdf_boomtabel.boomtabellen(data, route) == pdf_boomtabel.Resultaat(data)


def test_geen_pdf_en_onbekende_route():
    assert pdf_boomtabel.boomtabellen(b"%PDF-1.4 nep").verslag is None
    with pytest.raises(ValueError):
        pdf_boomtabel.boomtabellen(CORE, "anders")


# --------------------------------------------------------------------------
# De boomlezer
# --------------------------------------------------------------------------

def _pdf(boom: str, inhoud: list[str], extra: str = "") -> bytes:
    """Een PDF van een of meer pagina's met `boom` als objecten vanaf 20 (20 is `StructTreeRoot`)."""
    paginas = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(inhoud)))
    objecten = {1: "<< /Type /Catalog /Pages 2 0 R /StructTreeRoot 20 0 R >>",
                2: f"<< /Type /Pages /Kids [{paginas}] /Count {len(inhoud)} >>",
                19: "<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"}
    for i, stroom in enumerate(inhoud):
        objecten[3 + 2 * i] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents {4 + 2 * i} 0 R "
                               "/Resources << /Font << /F 19 0 R >> /XObject << /X 40 0 R >> >> >>")
        objecten[4 + 2 * i] = f"<< /Length {len(stroom)} >>\nstream\n{stroom}\nendstream"
    for m in re.finditer(r"(\d+): (.+?)(?=\n\d+: |\Z)", boom + extra, re.S):
        objecten[int(m.group(1))] = m.group(2)
    uit, plaatsen = b"%PDF-1.7\n", {}
    for nr, tekst in sorted(objecten.items()):
        plaatsen[nr] = len(uit)
        uit += f"{nr} 0 obj\n{tekst}\nendobj\n".encode()
    start = len(uit)
    uit += b"xref\n" + b"".join(f"{nr} 1\n{p:010d} 00000 n\r\n".encode() for nr, p in sorted(plaatsen.items()))
    return uit + f"trailer\n<< /Size 60 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()


def _tekst(mcid: int, tekst: str, y: int = 700) -> str:
    return f"/P << /MCID {mcid} >> BDC BT /F 12 Tf 50 {y} Td ({tekst}) Tj ET EMC"


def test_pagina_erft_en_een_stuk_kan_een_andere_noemen():
    data = _pdf("20: << /Type /StructTreeRoot /K 21 0 R /RoleMap << /Cel /Vak /Vak /TD >> >>\n"
                "21: << /S /TR /Pg 3 0 R /K [22 0 R 23 0 R] >>\n"
                "22: << /S /Cel /K 0 >>\n"
                "23: << /S /TD /K [1 << /Type /MCR /Pg 5 0 R /MCID 0 >>] >>",
                [_tekst(0, "een") + "\n" + _tekst(1, "twee", 680), _tekst(0, "drie")])
    boom = lees_boom(data)
    boom.lees([1, 2])
    rij, = boom.wortel.zoek("TR")
    een, twee = rij.zoek("TD")  # `Cel` is via twee stappen `TD`
    assert (boom.tekst(een), boom.tekst(twee)) == ("een", "twee drie")
    assert boom.begin(een) == (1, 50.0)


def test_tekst_in_een_object_heeft_haar_eigen_nummers():
    stroom = _tekst(0, "in het object")
    data = _pdf("20: << /Type /StructTreeRoot /K 21 0 R >>\n"
                "21: << /S /P /Pg 3 0 R /K << /Type /MCR /Stm 40 0 R /MCID 0 >> >>\n"
                "22: << /S /P >>",
                [_tekst(0, "op de pagina", 600) + "\n/X Do"],
                f"\n40: << /Type /XObject /Subtype /Form /BBox [0 0 600 800] /Resources << /Font << /F 19 0 R >> >> "
                f"/Length {len(stroom)} >>\nstream\n{stroom}\nendstream")
    boom = lees_boom(data)
    boom.lees([1])
    alinea, = boom.wortel.zoek("P")
    assert boom.tekst(alinea) == "in het object"
    assert boom.regels_buiten(1) == ["op de pagina"]


def test_geen_boom_of_een_boom_in_een_kring():
    assert lees_boom((FIXTURE / "nist-sp-800-188-uittreksel.pdf").read_bytes()) is None
    with pytest.raises(NietLeesbaar):
        lees_boom(_pdf("20: << /Type /StructTreeRoot /K 21 0 R >>\n21: << /S /P /K 21 0 R >>", [_tekst(0, "x")]))


def _tekens(*regels):
    return [_Teken(c, x + i * 6, y, x + i * 6 + 6, 12) for x, y, t in regels for i, c in enumerate(t)]


@pytest.mark.parametrize("regels, verwacht", [
    ([(0, 10, "privacy"), (42, 10, "."), ], "privacy."),
    ([(0, 10, "twee"), (30, 10, "woorden")], "twee woorden"),
    ([(0, 20, "privacy-"), (0, 8, "related")], "privacy-related"),
    ([(0, 20, "privacy- "), (0, 8, "related")], "privacy-related"),
    ([(0, 20, "een zin"), (0, 8, "gaat door")], "een zin gaat door"),
    ([(0, 20, "een -"), (0, 8, "los streepje")], "een - los streepje"),
    ([(0, 10, "ﬁn")], "fin"),
])
def test_tekens_samenvoegen(regels, verwacht):
    assert _voeg_samen(_tekens(*regels)) == verwacht
