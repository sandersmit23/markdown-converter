"""Links naar zichzelf in een tabelcel van pdf-inspector (kb WP-129).

De rijen zijn eigen tekst in de vormen die pdf-inspector 1.17 in NIST SP 800-53 Rev. 5 maakte:
een link die de celscheiding en de paginacel opslokt (Errata), een link met alleen de slotpijp
erin (literatuurlijst), een link binnen één cel, en de rij uit Figure 1 die meer cellen heeft
dan haar tabel en dat ook zonder link houdt.
"""

from __future__ import annotations

import pytest

from mdconv.sources import files
from mdconv.sources.pdf_tabellinks import _cellen, zonder_tabellinks

KOP = "|DATUM|SOORT|WIJZIGING|PAGINA|\n|---|---|---|---|\n"


def test_link_over_een_celgrens_wordt_tekst_als_de_rij_dan_klopt():
    rij = "|1-1-2026|Redactioneel|Lees [https://example.org/a.html”|12|](https://example.org/a.html”|12|)"
    uit, n = zonder_tabellinks(KOP + rij + "\n")
    assert n == 1
    assert uit == KOP + "|1-1-2026|Redactioneel|Lees https://example.org/a.html”|12|\n"
    assert _cellen(uit.splitlines()[2]) == 4


def test_slotpijp_in_de_link():
    tabel = "|BRON|TITEL|\n|---|---|\n|[A]|Een norm, 2019. [https://example.org/n|](https://example.org/n|)\n"
    uit, n = zonder_tabellinks(tabel)
    assert n == 1
    assert uit.splitlines()[2] == "|[A]|Een norm, 2019. https://example.org/n|"


def test_link_binnen_een_cel():
    rij = "|2-1-2026|Redactioneel|Zie [https://example.org/b](https://example.org/b).|13|"
    uit, n = zonder_tabellinks(KOP + rij + "\n")
    assert n == 1
    assert uit.splitlines()[2] == "|2-1-2026|Redactioneel|Zie https://example.org/b.|13|"


def test_rij_die_ook_zonder_link_niet_klopt_houdt_haar_link():
    # Figure 1: pdf-inspector voegde figuur en lopende tekst samen tot een rij met te veel cellen.
    # Zonder de link heeft de rij nog steeds niet het aantal van de tabel, dus de `|` in de link
    # zijn niet bewezen celscheidingen.
    rij = "|[https://doi.example/x||(1](https://doi.example/x||(1)|a|b|c|d|"
    uit, n = zonder_tabellinks(KOP + rij + "\n")
    assert n == 0
    assert uit == KOP + rij + "\n"


def test_rij_die_al_klopte_houdt_een_link_met_pijp():
    # Met de link telt de rij toevallig vier cellen, zonder twee: de link blijft.
    rij = "|a|[https://example.org/p|](https://example.org/p|)"
    assert _cellen(rij) == 4
    uit, n = zonder_tabellinks(KOP + rij + "\n")
    assert n == 0


@pytest.mark.parametrize("tekst", [
    "Zie [https://example.org](https://example.org) in de lopende tekst.\n",
    KOP + "|a|b|[de website](https://example.org)|1|\n",
    KOP + "|a|b|[ftp://example.org](ftp://example.org)|1|\n",
    "|geen|tabel|[https://example.org](https://example.org)|\n",
])
def test_blijft_gelijk(tekst):
    assert zonder_tabellinks(tekst) == (tekst, 0)


def test_kopregel_telt_mee():
    tabel = "|BRON|[https://example.org](https://example.org)|\n|---|---|\n|a|b|\n"
    uit, n = zonder_tabellinks(tabel)
    assert n == 1
    assert uit.splitlines()[0] == "|BRON|https://example.org|"


class _Resultaat:
    pdf_type = "text_based"

    def __init__(self, markdown):
        self.markdown = markdown


class _Pagina:
    def __init__(self, markdown):
        self.markdown = markdown


def test_beide_routes(monkeypatch):
    rij = "|1-1-2026|Redactioneel|Lees [https://example.org/a.html”|12|](https://example.org/a.html”|12|)"
    md = KOP + rij

    class _Inspector:
        @staticmethod
        def process_pdf_bytes(data):
            return _Resultaat(md)

        @staticmethod
        def classify_pdf_bytes(data):
            return _Resultaat("")

        @staticmethod
        def extract_pages_markdown_bytes(data):
            class R:
                pages = [_Pagina(md)]
            return R

    import sys
    monkeypatch.setitem(sys.modules, "pdf_inspector", _Inspector)
    monkeypatch.setattr(files, "leesbare_pdf", lambda data, route: (data, {}))
    verwacht = KOP + "|1-1-2026|Redactioneel|Lees https://example.org/a.html”|12|"
    assert files._convert_pdf(b"%PDF") == verwacht + "\n"
    assert files.convert_pdf_pages(b"%PDF") == [verwacht]
