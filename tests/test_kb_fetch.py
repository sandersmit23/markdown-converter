"""De opdrachtregel `mdconv.kb_fetch` zet dezelfde bundel neer als de browserdownload.

Twee dingen worden hier vastgehouden. Ten eerste dat de map die het script schrijft
precies de vorm heeft die de kennisbank verwacht (`raw/<profiel>/<pad_id>.md`,
`.source.json`, `raw/source-evidence/<pad_id>/fetch.json` + bronbytes) en dat
`ophaal.json` de vraag aan de geland identiteit koppelt, ook wanneer die twee
verschillen (een geconsolideerde CELEX landt als haar basishandeling). Ten tweede
dat één mislukte ophaal de rest niet stopt maar wel de afloopcode 1 geeft.

Geen netwerk: `sources.from_link` wordt vervangen, zoals `AGENTS.md` voorschrijft.
"""

from __future__ import annotations

import base64
import hashlib
import json
import pathlib
import threading

import pytest

from mdconv import kb_fetch, net
from mdconv.errors import ConversionError
from mdconv.herkomst import Herkomst
from mdconv.source_structure import bind_structure
from mdconv.sources import Document


def _bewijs(bron: bytes, identifier: str, role: str = "document") -> dict:
    return {
        "schema_version": 1, "format": "binary-source", "source_format": "formex",
        "media_type": "application/zip;mtype=fmx4",
        "source_sha256": hashlib.sha256(bron).hexdigest(),
        "original_base64": base64.b64encode(bron).decode("ascii"),
        "source_url": f"https://example.test/{identifier}",
        "identifier": identifier, "language": "nl", "role": role,
    }


def _document(celex: str, bron: bytes, *, base_celex: str | None = None,
              markdown: str = "# Handeling") -> Document:
    herkomst = bind_structure(
        Herkomst(format="formex", celex=celex, base_celex=base_celex, language="nl",
                 requested_url=celex, source_url=f"https://example.test/{celex}",
                 waarschuwingen=("EUR-Lex is via de officiële Formex-manifestatie opgehaald.",)),
        markdown, [_bewijs(bron, celex)],
    )
    return Document(markdown=markdown, source=f"EUR-Lex • CELEX:{celex}", provenance=herkomst)


def test_de_bundel_landt_uitgepakt_en_ophaal_json_koppelt_vraag_aan_identiteit(tmp_path, monkeypatch):
    bron_a, bron_b = b"PK\x03\x04handeling a", b"PK\x03\x04geconsolideerd b"
    antwoorden = {
        "32022R1925": _document("32022R1925", bron_a),
        # Een geconsolideerde vraag landt als haar basishandeling (kb_bundle.identiteit).
        "02015R0848-20251106": _document("02015R0848-20251106", bron_b, base_celex="32015R0848"),
    }

    def nep_from_link(vraag, lang="NL"):
        if vraag not in antwoorden:
            raise ConversionError(f"Geen geldig CELEX-nummer: {vraag}")
        return antwoorden[vraag]

    monkeypatch.setattr(kb_fetch.sources, "from_link", nep_from_link)
    lijst = tmp_path / "set.txt"
    lijst.write_text("# query\tprofiel\tcategorie\treden\n"
                     "32022R1925\teurlex\tmodern\tproef\n"
                     "\n"
                     "02015R0848-20251106\teurlex\tgeconsolideerd\tproef  # commentaar\n"
                     "99999X9999\teurlex\tkapot\tbestaat niet\n", encoding="utf-8")
    uit = tmp_path / "holdout"

    code = kb_fetch.main(["--lijst", str(lijst), "--uit", str(uit)])

    assert code == 1  # één van de drie faalt, de andere twee zijn wel geschreven
    digest_a = hashlib.sha256(bron_a).hexdigest()
    assert (uit / "raw/eurlex/32022R1925.md").read_text(encoding="utf-8") == "# Handeling"
    assert (uit / "raw/eurlex/32022R1925.source.json").exists()
    assert (uit / f"raw/source-evidence/32022R1925/{digest_a}.fmx4.zip").read_bytes() == bron_a
    fetch = json.loads((uit / "raw/source-evidence/32022R1925/fetch.json").read_text(encoding="utf-8"))
    assert fetch["sha256"] == digest_a
    # De geconsolideerde vraag staat onder de basishandeling op schijf ...
    assert (uit / "raw/eurlex/32015R0848.md").exists()
    assert not (uit / "raw/eurlex/02015R0848-20251106.md").exists()

    ophaal = json.loads((uit / "ophaal.json").read_text(encoding="utf-8"))
    assert set(ophaal) == {"32022R1925", "02015R0848-20251106", "99999X9999"}
    assert ophaal["32022R1925"]["status"] == "ok"
    assert ophaal["32022R1925"]["pad_id"] == "32022R1925"
    assert ophaal["32022R1925"]["profiel"] == "eurlex"
    assert ophaal["32022R1925"]["sha256"] == digest_a
    assert ophaal["32022R1925"]["source_format"] == "formex"
    # ... en ophaal.json is de koppeling van vraag naar identiteit.
    assert ophaal["02015R0848-20251106"]["pad_id"] == "32015R0848"
    assert ophaal["99999X9999"]["status"] == "geweigerd"
    assert "Geen geldig CELEX-nummer" in ophaal["99999X9999"]["melding"]
    assert ophaal["99999X9999"]["pad_id"] is None


def test_een_tweede_ophaal_laat_geen_weeszip_achter_en_houdt_de_rest_van_ophaal_json(tmp_path, monkeypatch):
    """De zip-container krijgt bij elke download een nieuw tijdstip en dus een nieuwe
    hash; twee zips in één bewijsmap laten `structure_gate` niet kiezen welke de bron
    is. Een vervangen id mag ook niet de koppeling van de andere documenten wissen."""
    eerste, tweede = b"PK\x03\x04eerste download", b"PK\x03\x04tweede download"
    uit = tmp_path / "holdout"

    monkeypatch.setattr(kb_fetch.sources, "from_link", lambda v, lang="NL": _document(v, eerste))
    assert kb_fetch.main(["--uit", str(uit), "32022R1925", "32022R2065"]) == 0
    bewijsmap = uit / "raw/source-evidence/32022R1925"
    (bewijsmap / "processing").mkdir()  # werkartefacten van een eerdere plaatsing blijven staan
    (bewijsmap / "processing" / "evidence.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(kb_fetch.sources, "from_link", lambda v, lang="NL": _document(v, tweede))
    assert kb_fetch.main(["--uit", str(uit), "32022R1925"]) == 0

    zips = sorted(p.name for p in bewijsmap.glob("*.fmx4.zip"))
    assert zips == [hashlib.sha256(tweede).hexdigest() + ".fmx4.zip"]
    assert (bewijsmap / "processing" / "evidence.json").exists()
    ophaal = json.loads((uit / "ophaal.json").read_text(encoding="utf-8"))
    assert set(ophaal) == {"32022R1925", "32022R2065"}
    assert ophaal["32022R1925"]["sha256"] == hashlib.sha256(tweede).hexdigest()
    assert ophaal["32022R2065"]["sha256"] == hashlib.sha256(eerste).hexdigest()


def test_een_document_zonder_kennisbankidentiteit_is_een_fout_geen_stille_overslag(tmp_path, monkeypatch):
    monkeypatch.setattr(kb_fetch.sources, "from_link",
                        lambda v, lang="NL": Document("# Notitie", "test",
                                                      provenance=Herkomst(format="pasted", bestandsnaam="n.md")))
    uit = tmp_path / "uit"
    assert kb_fetch.main(["--uit", str(uit), "iets"]) == 1
    ophaal = json.loads((uit / "ophaal.json").read_text(encoding="utf-8"))
    assert ophaal["iets"]["status"] == "fout"
    assert "kennisbankidentiteit" in ophaal["iets"]["melding"]
    assert not (uit / "raw").exists()


def test_lees_lijst_weigert_een_dubbele_vraag(tmp_path):
    lijst = tmp_path / "set.txt"
    lijst.write_text("32022R1925\teurlex\n32022R1925\teurlex\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="twee keer"):
        kb_fetch.lees_lijst(lijst)


# `--bewaar-weigering` (kb WP-147): de bytes, de melding en de hash van een weigering.

OP = pathlib.Path(__file__).parent / "fixtures" / "op"
STB = (OP / "staatsblad.xml").read_bytes()
STB_META = (OP / "stb-2026-187.metadata.xml").read_bytes()
KOOP = "https://zoek.officielebekendmakingen.nl"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _Antwoord:
    def __init__(self, status: int, content: bytes = b"", url: str = ""):
        self.status_code, self.content, self.url = status, content, url
        self.text, self.encoding = content.decode("latin-1"), "latin-1"


def _netwerk(monkeypatch, antwoorden: dict[str, bytes]):
    class Sessie:
        @staticmethod
        def get(url, **kwargs):
            return _Antwoord(200, antwoorden[url], url) if url in antwoorden else _Antwoord(404, url=url)
    monkeypatch.setattr(net, "documents", lambda: Sessie)


def _staatsblad(*nummers: int) -> dict[str, bytes]:
    uit = {}
    for n in nummers:
        uit[f"{KOOP}/stb-2026-{n}.xml"] = STB.replace(b"eigen bouw", b"eigen bouw %d" % n)
        uit[f"{KOOP}/stb-2026-{n}/metadata.xml"] = STB_META.replace(b"stb-2026-187", b"stb-2026-%d" % n)
    return uit


def _lees(uit: pathlib.Path, naam: str) -> tuple[dict, set[str]]:
    map_ = uit / naam
    return json.loads((map_ / "weigering.json").read_text(encoding="utf-8")), {p.name for p in map_.iterdir()}


def test_een_geweigerd_op_stuk_laat_zijn_bytes_en_melding_achter(tmp_path, monkeypatch, capsys):
    antwoorden = _staatsblad(187)
    xml, meta = antwoorden[f"{KOOP}/stb-2026-187.xml"], antwoorden[f"{KOOP}/stb-2026-187/metadata.xml"]
    _netwerk(monkeypatch, antwoorden)
    assert kb_fetch.main(["--uit", str(tmp_path), "--bewaar-weigering", "stb-2026-187"]) == 1

    regel = json.loads((tmp_path / "ophaal.json").read_text(encoding="utf-8"))["stb-2026-187"]
    assert regel["status"] == "geweigerd" and regel["weigering"] == "raw/weigeringen/stb-2026-187"
    assert "bytes bewaard in raw/weigeringen/stb-2026-187" in capsys.readouterr().out
    verslag, namen = _lees(tmp_path, regel["weigering"])
    assert namen == {f"{_sha(xml)}.xml", f"{_sha(meta)}.metadata.xml", "weigering.json"}
    assert (tmp_path / regel["weigering"] / f"{_sha(xml)}.xml").read_bytes() == xml
    assert (tmp_path / regel["weigering"] / f"{_sha(meta)}.metadata.xml").read_bytes() == meta
    assert verslag.pop("tijd").endswith("+00:00")
    assert verslag == {
        "vraag": "stb-2026-187", "taal": "NL", "status": "geweigerd", "melding": regel["melding"], "bronnen": [
            {"rol": "document", "bestand": f"{_sha(xml)}.xml", "sha256": _sha(xml), "formaat": "op-xml",
             "url": f"{KOOP}/stb-2026-187.xml"},
            {"rol": "metadata", "bestand": f"{_sha(meta)}.metadata.xml", "sha256": _sha(meta), "formaat": "op-metadata",
             "url": f"{KOOP}/stb-2026-187/metadata.xml"}]}
    assert "geen enkel <kamerstuk>" in regel["melding"]
    # Niets dat op een geslaagde bundel lijkt.
    assert sorted(p.name for p in (tmp_path / "raw").iterdir()) == ["weigeringen"]
    assert not list(tmp_path.rglob("fetch.json"))


def test_een_link_landt_onder_het_id_en_vervangt_de_vorige_weigering(tmp_path, monkeypatch):
    _netwerk(monkeypatch, _staatsblad(187))
    kb_fetch.main(["--uit", str(tmp_path), "--bewaar-weigering", "stb-2026-187"])
    nieuw = {u: d.replace(b"eigen bouw 187", b"een nieuwe versie") for u, d in _staatsblad(187).items()}
    _netwerk(monkeypatch, nieuw)
    link = f"{KOOP}/stb-2026-187.html"
    assert kb_fetch.main(["--uit", str(tmp_path), "--bewaar-weigering", link]) == 1
    ophaal = json.loads((tmp_path / "ophaal.json").read_text(encoding="utf-8"))
    assert ophaal[link]["weigering"] == "raw/weigeringen/stb-2026-187"
    assert [p.name for p in (tmp_path / "raw/weigeringen").iterdir()] == ["stb-2026-187"]
    verslag, namen = _lees(tmp_path, ophaal[link]["weigering"])
    assert verslag["vraag"] == link and len(namen) == 3
    assert f"{_sha(nieuw[f'{KOOP}/stb-2026-187.xml'])}.xml" in namen


def test_zonder_vlag_en_zonder_bytes_komt_er_geen_map(tmp_path, monkeypatch):
    _netwerk(monkeypatch, _staatsblad(187))
    assert kb_fetch.main(["--uit", str(tmp_path / "a"), "stb-2026-187"]) == 1
    regel = json.loads((tmp_path / "a/ophaal.json").read_text(encoding="utf-8"))["stb-2026-187"]
    assert set(regel) == {"pad_id", "profiel", "fetched_at", "sha256", "source_format", "status", "melding", "lang", "seconden"}
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["ophaal.json"]

    assert kb_fetch.main(["--uit", str(tmp_path / "b"), "--bewaar-weigering", "stb-2026-999"]) == 1   # 404
    regel = json.loads((tmp_path / "b/ophaal.json").read_text(encoding="utf-8"))["stb-2026-999"]
    assert "404" in regel["melding"] and "weigering" not in regel
    assert [p.name for p in (tmp_path / "b").iterdir()] == ["ophaal.json"]


def test_een_geweigerde_formex_landt_onder_haar_celex(tmp_path, monkeypatch):
    from test_formex_source import ACT, formex_zip
    data = formex_zip(act=ACT.replace(b"<P>Gedaan te Brussel.</P>", b"<ONBEKEND.ELEMENT>x</ONBEKEND.ELEMENT>"))
    _netwerk(monkeypatch, {"http://publications.europa.eu/resource/celex/32022R1925": data})
    vraag = "https://eur-lex.europa.eu/legal-content/NL/TXT/?uri=CELEX:32022R1925"
    assert kb_fetch.main(["--uit", str(tmp_path), "--bewaar-weigering", vraag]) == 1
    regel = json.loads((tmp_path / "ophaal.json").read_text(encoding="utf-8"))[vraag]
    assert "ONBEKEND.ELEMENT" in regel["melding"] and regel["weigering"] == "raw/weigeringen/32022R1925"
    verslag, namen = _lees(tmp_path, regel["weigering"])
    assert namen == {f"{_sha(data)}.fmx4.zip", "weigering.json"}
    assert [(b["rol"], b["formaat"]) for b in verslag["bronnen"]] == [("document", "formex")]


def test_een_weigering_van_de_bundel_bewaart_de_bronnen_uit_de_herkomst(tmp_path, monkeypatch):
    """`zet_neer()` weigert pas na de omzetting: dan hangt er niets aan de exceptie. Zonder bruikbaar id is de
    mapnaam een hash van de vraag, want een vraag met een `/` mag geen pad worden."""
    bron = b"PK\x03\x04zonder identiteit"
    for identifier, verwacht in ((None, None), ("..", None), ("OJ:L/2024/1", "OJ-L-2024-1")):
        uit, vraag = tmp_path / str(identifier).replace("/", "-"), "https://example.test/a/../b"
        document = Document("# Stuk", "test", provenance=bind_structure(
            Herkomst(format="formex", bestandsnaam="x"), "# Stuk", [{**_bewijs(bron, "x"), "identifier": identifier}]))
        monkeypatch.setattr(kb_fetch.sources, "from_link", lambda v, lang="NL": document)
        assert kb_fetch.main(["--uit", str(uit), "--bewaar-weigering", vraag]) == 1
        regel = json.loads((uit / "ophaal.json").read_text(encoding="utf-8"))[vraag]
        assert "kennisbankidentiteit" in regel["melding"]
        assert regel["weigering"] == f"raw/weigeringen/{verwacht or _sha(vraag.encode())[:16]}"
        assert _lees(uit, regel["weigering"])[1] == {f"{_sha(bron)}.fmx4.zip", "weigering.json"}


def test_bytes_die_niet_te_bewaren_zijn_verbergen_de_melding_niet(tmp_path, monkeypatch):
    kapot = {**_bewijs(b"x", "32022R1925"), "source_format": "onbekend"}

    def weiger(vraag, lang="NL"):
        fout = ConversionError("de reden zelf")
        fout.vastgelegde_bronnen = [kapot]
        raise fout
    monkeypatch.setattr(kb_fetch.sources, "from_link", weiger)
    regel = kb_fetch.haal_op("32022R1925", tmp_path, "NL", bewaar=True)
    assert regel["status"] == "geweigerd" and regel["melding"].startswith("de reden zelf (bytes niet bewaard: ")
    assert "weigering" not in regel and not (tmp_path / "raw").exists()


def test_twee_werkers_krijgen_elk_hun_eigen_bronnen(tmp_path, monkeypatch):
    """Beide vragen staan tegelijk in de omzetting (de barrière), dus gedeelde bronnen zouden zich mengen."""
    from mdconv.sources import officiele_bekendmakingen as ob
    antwoorden, samen, echt = _staatsblad(11, 12), threading.Barrier(2, timeout=20), ob.omzetten

    def omzetten(*args):
        samen.wait()
        return echt(*args)
    _netwerk(monkeypatch, antwoorden)
    monkeypatch.setattr(ob, "omzetten", omzetten)
    assert kb_fetch.main(["--uit", str(tmp_path), "--bewaar-weigering", "--werkers", "2", "stb-2026-11", "stb-2026-12"]) == 1
    for n in (11, 12):
        verslag, namen = _lees(tmp_path, f"raw/weigeringen/stb-2026-{n}")
        assert verslag["vraag"] == f"stb-2026-{n}" and "geen enkel <kamerstuk>" in verslag["melding"]
        assert namen == {f"{_sha(antwoorden[f'{KOOP}/stb-2026-{n}.xml'])}.xml",
                         f"{_sha(antwoorden[f'{KOOP}/stb-2026-{n}/metadata.xml'])}.metadata.xml", "weigering.json"}


def test_de_vlag_gaat_niet_samen_met_een_hudoc_map(tmp_path, capsys):
    with pytest.raises(SystemExit) as fout:
        kb_fetch.main(["--uit", str(tmp_path), "--hudoc-map", str(tmp_path), "--bewaar-weigering"])
    assert fout.value.code == 2 and "--bewaar-weigering gaat niet samen met --hudoc-map" in capsys.readouterr().err
