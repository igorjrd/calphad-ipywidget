import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from calphad_ipywidget.core.catalog import CatalogError, DatabaseCatalog, normalize_url

EXAMPLES = Path(__file__).parent.parent / "examples"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=EXAMPLES))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def only(spec):
    (source,) = DatabaseCatalog.from_any(spec)
    return source


def test_single_path():
    source = only(EXAMPLES / "demo.tdb")
    assert source.name == "demo.tdb"
    assert "DEMO.TDB" in source.read()


def test_catalog_file_resolves_relative_paths():
    source = only(str(EXAMPLES / "catalog.json"))
    assert source.name == "DEMO"
    assert Path(source.location) == EXAMPLES / "demo.tdb"


def test_catalog_url_resolves_relative_links(server):
    source = only(f"{server}/catalog.json")
    assert source.location == f"{server}/demo.tdb"
    assert "DEMO.TDB" in source.read()


def test_database_url(server):
    assert "DEMO.TDB" in only(f"{server}/demo.tdb").read()


@pytest.mark.parametrize(
    "spec",
    [
        {"A": "a.tdb", "B": {"url": "https://example.org/b.dat"}},
        [{"name": "A", "path": "a.tdb"}, {"name": "B", "url": "https://example.org/b.dat"}],
        {"databases": {"A": "a.tdb", "B": "https://example.org/b.dat"}},
        json.dumps({"A": "a.tdb", "B": "https://example.org/b.dat"}),
    ],
)
def test_catalog_shapes(spec):
    catalog = DatabaseCatalog.from_any(spec)
    assert [(s.name, s.fmt) for s in catalog] == [("A", "tdb"), ("B", "dat")]


def test_database_named_like_a_key_is_not_mistaken_for_an_entry():
    source = only({"path": {"url": "https://example.org/x.tdb"}})
    assert source.name == "path"


@pytest.mark.parametrize("link", ["file:///etc/passwd", "C:\\secret.tdb"])
def test_remote_catalog_cannot_reach_local_files(link):
    with pytest.raises(CatalogError):
        DatabaseCatalog.from_json(json.dumps({"x": link}), "https://example.org/catalog.json")


def test_invalid_entries():
    with pytest.raises(CatalogError):
        DatabaseCatalog.from_any("{not json")
    with pytest.raises(CatalogError):
        DatabaseCatalog.from_any([{"name": "no link"}])
    with pytest.raises(CatalogError):
        DatabaseCatalog.from_any(42)


def test_github_page_link_becomes_raw_link():
    assert (
        normalize_url("https://github.com/org/repo/blob/main/db/a.tdb")
        == "https://raw.githubusercontent.com/org/repo/main/db/a.tdb"
    )


@pytest.mark.parametrize("newline", ["\r\n", "\r"])
def test_windows_and_old_mac_line_endings_are_normalized(tmp_path, newline):
    path = tmp_path / "crlf.tdb"
    path.write_bytes(newline.join(["$ comment", "ELEMENT VA", ""]).encode())
    assert only(path).read() == "$ comment\nELEMENT VA\n"
    assert only({"content": f"a{newline}b", "name": "x"}).read() == "a\nb"
