"""`meetlat/pdf_vergelijk.py`: ziet het elke verandering, en hergebruikt het nooit een uitkomst van andere code? (kb WP-138)

Met een nagemaakte `mdconv` van één bestand, zodat de test over het vergelijken gaat en niet over pdf-inspector."""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
FILES = '''
def _convert_pdf(data):
    if data == b"stuk":
        raise ValueError("geen tekstlaag")
    return data.decode() + "{staart}"
def convert_pdf_pages(data):
    return [data.decode(), "tweede"]
def leesbare_pdf(data, route):
    return data, {{"route": route, "lengte": len(data){verslag}}}
'''


@pytest.fixture
def v(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("pdf_vergelijk", ROOT / "meetlat" / "pdf_vergelijk.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setitem(__import__("sys").modules, "pdf_vergelijk", module)
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "meetlat"))
    monkeypatch.syspath_prepend(str(ROOT / "meetlat"))
    (tmp_path / "cache").mkdir()
    return module


def _code(v, tmp_path, naam, staart="", verslag=""):
    map_ = tmp_path / naam / "mdconv" / "sources"
    map_.mkdir(parents=True)
    (map_.parent / "__init__.py").write_text("")
    (map_ / "__init__.py").write_text("")
    (map_ / "files.py").write_text(FILES.format(staart=staart, verslag=verslag))
    return v.bewaar_code(tmp_path / naam, tmp_path / "cache")


def _pdfs(tmp_path, *inhoud):
    uit = []
    for i, tekst in enumerate(inhoud):
        pad = tmp_path / "pdf" / f"doc{i}" / "a.pdf"
        pad.parent.mkdir(parents=True)
        pad.write_bytes(tekst)
        uit.append(pad)
    return uit


def test_dezelfde_code_is_gelijk_en_wordt_een_keer_omgezet(v, tmp_path):
    oud, nieuw = _code(v, tmp_path, "oud"), _code(v, tmp_path, "nieuw")
    assert oud == nieuw
    pdfs = _pdfs(tmp_path, b"een", b"twee")
    eerst = v.vergelijk(oud, nieuw, pdfs, 2)
    assert (eerst["anders"], eerst["omgezet"], eerst["hergebruikt"]) == ({}, 4, 4)
    assert v.vergelijk(oud, nieuw, pdfs, 2)["omgezet"] == 0


def test_andere_tekst_en_een_ander_verslag_worden_gezien(v, tmp_path):
    oud = _code(v, tmp_path, "oud")
    pdfs = _pdfs(tmp_path, b"een")
    uit = v.vergelijk(oud, _code(v, tmp_path, "tekst", staart="!"), pdfs, 1)
    assert uit["anders"] == {"doc0/a": ["document.md"]} and "+een!" in uit["diff"]
    uit = v.vergelijk(oud, _code(v, tmp_path, "verslag", verslag=', "x": 1'), pdfs, 1)
    assert uit["anders"] == {"doc0/a": ["document.json", "paginas.json"]}
    assert uit["hergebruikt"] == 2   # alleen de oude kant, twee routes


def test_een_andere_pdf_onder_dezelfde_naam_wordt_opnieuw_omgezet(v, tmp_path):
    code = _code(v, tmp_path, "oud")
    pdfs = _pdfs(tmp_path, b"een")
    v.vergelijk(code, code, pdfs, 1)
    pdfs[0].write_bytes(b"anders")
    assert v.vergelijk(code, code, pdfs, 1)["omgezet"] == 2


def test_een_ander_pakket_geeft_een_andere_som(v, tmp_path, monkeypatch):
    code = _code(v, tmp_path, "oud")
    voor = v.codesom(code)
    monkeypatch.setattr(v, "omgeving", lambda: "pdf-inspector==9.9")
    assert v.codesom(code) != voor


def test_een_nieuwe_weigering_is_een_verschil_met_naam(v, tmp_path):
    code = _code(v, tmp_path, "oud")
    uit = v.vergelijk(code, code, _pdfs(tmp_path, b"stuk"), 1)
    assert uit["anders"] == {} and len(uit["fouten"]) == 1 and "geen tekstlaag" in uit["fouten"][0]


def test_een_afgebroken_omzetting_telt_niet_als_klaar(v, tmp_path):
    code = _code(v, tmp_path, "oud")
    pdfs = _pdfs(tmp_path, b"een")
    v.vergelijk(code, code, pdfs, 1)
    next((code / "uitkomst").glob("*.document.md")).unlink()
    assert v.vergelijk(code, code, pdfs, 1)["omgezet"] == 1


def test_zonder_pdf_is_er_niets_vergeleken(v, tmp_path):
    assert v.main([str(tmp_path)]) == 2
