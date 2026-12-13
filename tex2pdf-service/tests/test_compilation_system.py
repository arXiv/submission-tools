from unittest import mock

from tex2pdf import tex2pdf_api
from tex2pdf_tools.zerozeroreadme import ZeroZeroReadMe

KEYS = {"autotex-te2": "te2", "autotex-te3": "te3", "tl2023": "tl2023"}
SCOPES = "autotex-te2:1162425600:autotex-te3:1262217600:tl2023:9999999999"


def route(tmp_path, readme: str | None, content: str, ts: int | None) -> str:
    if readme:
        (tmp_path / readme).write_text(content)
    with mock.patch.multiple(tex2pdf_api, TEX2PDF_KEYS_TO_URLS=KEYS, TEX2PDF_SCOPES=SCOPES):
        return tex2pdf_api.determine_compilation_system(ts, ZeroZeroReadMe(str(tmp_path)), False)


def test_classic_00readme_xxx_routes_by_date(tmp_path):
    # quant-ph/0611124v1, 2006: an AutoTeX 00README.XXX goes to teTeX 2, not TL2023
    assert route(tmp_path, "00README.XXX", "fig1.ps ignore\n", 1162425599) == "te2"


def test_classic_00readme_xxx_without_time_stays_tl2023(tmp_path):
    assert route(tmp_path, "00README.XXX", "fig1.ps ignore\n", None) == "tl2023"


def test_00readme_json_without_texlive_version_is_tl2023(tmp_path):
    content = '{"sources": [{"filename": "main.tex", "usage": "toplevel"}]}'
    assert route(tmp_path, "00README.json", content, 1162425599) == "tl2023"


def test_no_00readme_routes_by_date(tmp_path):
    assert route(tmp_path, None, "", 1162425600) == "te3"
