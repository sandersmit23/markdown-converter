"""Wat verandert een wijziging aan de PDF-route over een map PDF's? De converter van een git-ref tegen de werkboom.

Waarom dit bestaat (kb WP-138). Elke ingreep in de PDF-route is over alle PDF's van de kennisbank vergeleken, want een
stap die één document herstelt, kan een ander stil veranderen. Dat ging met een los script per werkpakket: het maakte de
oude kant elke keer opnieuw, en het deed de twee routes van één PDF na elkaar, zodat de grootste (NIST SP 800-53 Rev. 5,
492 pagina's) in zijn eentje het einde bepaalde.

    .venv/bin/python meetlat/pdf_vergelijk.py <map met pdf's>               # HEAD tegen de werkboom
    .venv/bin/python meetlat/pdf_vergelijk.py <map> --tegen 656c906         # een ander commit tegen de werkboom
    .venv/bin/python meetlat/pdf_vergelijk.py <map> --alleen 800-226 8062   # tijdens het bouwen: alleen deze

De PDF's worden recursief gezocht. Per PDF en per route (`document` en `paginas`) ontstaan de Markdown en het verslag van
`files.leesbare_pdf`; de verschillen staan in `meetlat/uitvoer/pdf/verschil.diff`. Afloopcode 0 = vergeleken (ook als er
iets verandert, want of dat goed is, zegt alleen de PDF); 2 = niets te vergelijken.

**Wanneer een uitkomst wordt hergebruikt.** Alleen als alles gelijk is wat haar bepaalt: elk bestand in `mdconv/`, de
Python-versie, de versie van elk geïnstalleerd pakket, de bytes van de PDF en de route. De som daarvan is de mapnaam in
`meetlat/cache/pdf/`. Beide kanten draaien uit een kopie van de code, dus een bewerking halverwege besmet de meting niet.
Twijfel? Gooi `meetlat/cache/pdf/` weg; hij is opnieuw te maken."""
import argparse
import concurrent.futures as cf
import difflib
import hashlib
import importlib
import importlib.metadata
import io
import json
import multiprocessing
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

WORTEL = pathlib.Path(__file__).resolve().parents[1]
CACHE = WORTEL / "meetlat" / "cache" / "pdf"
UITVOER = WORTEL / "meetlat" / "uitvoer" / "pdf"
ROUTES = ("document", "paginas")


def omgeving() -> str:
    pakketten = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    return "\n".join([sys.version, *pakketten])


def codesom(map_: pathlib.Path) -> str:
    """Som over elk bestand van `map_/mdconv` en de omgeving."""
    som = hashlib.sha256(omgeving().encode())
    for pad in sorted((map_ / "mdconv").rglob("*")):
        if pad.is_file() and "__pycache__" not in pad.parts and pad.name != ".DS_Store":
            som.update(f"\0{pad.relative_to(map_).as_posix()}\0".encode() + hashlib.sha256(pad.read_bytes()).digest())
    return som.hexdigest()[:20]


def bewaar_code(bron: pathlib.Path, cache: pathlib.Path) -> pathlib.Path:
    """Een kopie van `bron/mdconv` in de cache, onder haar som; geeft de map van die versie."""
    tijdelijk = pathlib.Path(tempfile.mkdtemp(dir=cache))
    shutil.copytree(bron / "mdconv", tijdelijk / "mdconv", ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
    doel = cache / codesom(tijdelijk)   # de som van de kopie, niet van de bron: die kan intussen veranderd zijn
    if doel.exists():
        shutil.rmtree(tijdelijk)
    else:
        tijdelijk.rename(doel)
    return doel


def code_van_ref(ref: str, cache: pathlib.Path) -> pathlib.Path:
    tar = subprocess.run(["git", "-C", str(WORTEL), "archive", ref, "mdconv"], capture_output=True, check=True).stdout
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(tmp, filter="data")
        return bewaar_code(pathlib.Path(tmp), cache)


def _laad(code: str):
    """`mdconv.sources.files` uit `code`. Een werker kan van versie wisselen, dus eerst elke oude module weg."""
    files = sys.modules.get("mdconv.sources.files")
    if files is None or not files.__file__.startswith(code + os.sep):
        for naam in [n for n in sys.modules if n == "mdconv" or n.startswith("mdconv.")]:
            del sys.modules[naam]
        sys.path[:] = [code] + [p for p in sys.path if pathlib.Path(p or ".").resolve() != WORTEL
                                and pathlib.Path(p or ".").resolve().parent != CACHE]
        importlib.invalidate_caches()
        files = importlib.import_module("mdconv.sources.files")
        if not files.__file__.startswith(code + os.sep):
            raise RuntimeError(f"verkeerde mdconv geladen: {files.__file__}")
    return files


def zet_om(code: str, pdf: str, route: str, doel: str) -> float:
    """Eén PDF langs één route; schrijft `<doel>.md` en `<doel>.json`. Geeft de seconden."""
    begin = time.monotonic()
    files = _laad(code)
    data = pathlib.Path(pdf).read_bytes()
    try:
        tekst = (files._convert_pdf if route == "document" else files.convert_pdf_pages)(data)
        verslag = files.leesbare_pdf(data, route)[1]
    except Exception as fout:  # noqa: BLE001 - een weigering is ook uitvoer die gelijk moet blijven
        tekst, verslag = "FOUT " + repr(fout), {}
    if isinstance(tekst, list):
        tekst = "\f".join(tekst)
    pathlib.Path(doel).parent.mkdir(parents=True, exist_ok=True)
    # De .md komt als laatste: zij zegt dat de uitkomst af is, ook als een eerdere run werd afgebroken.
    for eind, inhoud in ((".json", json.dumps(verslag, ensure_ascii=False, indent=1)), (".md", str(tekst))):
        half = pathlib.Path(f"{doel}{eind}.{os.getpid()}")
        half.write_text(inhoud, encoding="utf-8")
        half.replace(doel + eind)
    return time.monotonic() - begin


def vergelijk(oud: pathlib.Path, nieuw: pathlib.Path, pdfs: list[pathlib.Path], werkers: int) -> dict:
    """Maak wat nog ontbreekt en leg oud naast nieuw. Beide zijn mappen uit `bewaar_code`."""
    werk, paren = {}, []
    for pdf in pdfs:
        som = hashlib.sha256(pdf.read_bytes()).hexdigest()
        for route in ROUTES:
            doelen = [str(code / "uitkomst" / f"{som}.{route}") for code in (oud, nieuw)]
            paren.append((f"{pdf.parent.name}/{pdf.stem[:8]}", route, *doelen))
            for code, doel in zip((oud, nieuw), doelen):
                if not pathlib.Path(doel + ".md").exists():
                    werk[doel] = (pdf.stat().st_size, (str(code), str(pdf), route, doel))
    # De grootste eerst: anders begint die als laatste en wachten alle kernen op hem.
    rij = [t for _, t in sorted(werk.values(), key=lambda x: -x[0])]
    if rij:
        with cf.ProcessPoolExecutor(min(werkers, len(rij)), mp_context=multiprocessing.get_context("spawn")) as pool:
            for klaar in [pool.submit(zet_om, *t) for t in rij]:
                klaar.result()
    anders, diff, fouten = {}, [], []
    for naam, route, a, b in paren:
        for eind in (".md", ".json"):
            ta, tb = (pathlib.Path(x + eind).read_text(encoding="utf-8") for x in (a, b))
            if eind == ".md" and tb.startswith("FOUT "):
                fouten.append(f"{naam} ({route}): {tb[:160]}")
            if ta != tb:
                anders.setdefault(naam, []).append(route + eind)
                diff += [r.rstrip("\n") for r in difflib.unified_diff(
                    ta.split("\n"), tb.split("\n"), f"oud/{naam}.{route}{eind}", f"nieuw/{naam}.{route}{eind}", n=1)]
    return {"pdfs": len(pdfs), "omgezet": len(rij), "hergebruikt": 2 * len(paren) - len(rij), "anders": anders,
            "diff": diff, "fouten": fouten}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("map", type=pathlib.Path, help="map met PDF's, recursief")
    p.add_argument("--tegen", default="HEAD", metavar="REF", help="het commit dat als oud geldt (standaard HEAD)")
    p.add_argument("--alleen", nargs="+", default=[], metavar="DEEL", help="alleen PDF's met een van deze stukken in hun pad")
    p.add_argument("--werkers", type=int, default=max(1, (os.cpu_count() or 4) - 2))
    args = p.parse_args(argv)
    pdfs = sorted(x for x in args.map.rglob("*.pdf") if not args.alleen or any(d in str(x.relative_to(args.map)) for d in args.alleen))
    if not pdfs:
        print(f"geen PDF's in {args.map}" + (f" met {args.alleen}" if args.alleen else ""), file=sys.stderr)
        return 2
    CACHE.mkdir(parents=True, exist_ok=True)
    begin = time.monotonic()
    uit = vergelijk(code_van_ref(args.tegen, CACHE), bewaar_code(WORTEL, CACHE), pdfs, args.werkers)
    UITVOER.mkdir(parents=True, exist_ok=True)
    (UITVOER / "verschil.diff").write_text("\n".join(uit["diff"]) + "\n", encoding="utf-8")
    print(f"{uit['pdfs']} PDF's, {args.tegen} tegen de werkboom: {uit['pdfs'] - len(uit['anders'])} gelijk, {len(uit['anders'])} anders "
          f"({uit['omgezet']} omzettingen, {uit['hergebruikt']} hergebruikt, {time.monotonic() - begin:.0f} s)")
    for naam, wat in uit["anders"].items():
        print(f"  anders: {naam}: {', '.join(wat)}")
    for f in uit["fouten"]:
        print(f"  geweigerd: {f}")
    if args.alleen:
        print("LET OP: dit is een deel van de PDF's; draai voor het verslag zonder --alleen.")
    print(f"Verschillen: {(UITVOER / 'verschil.diff').relative_to(WORTEL)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
