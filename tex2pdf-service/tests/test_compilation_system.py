from unittest import mock

from tex2pdf import tex2pdf_api
from tex2pdf_tools.zerozeroreadme import ZeroZeroReadMe

KEYS = {"autotex-te2": "te2", "autotex-te3": "te3", "autotex-tl2023": "autotex-tl2023", "tl2023": "tl2023"}
# as the production default: AutoTeX and TL2023 side by side until the TL2025 cutover
SCOPES = "autotex-te2:1162425600:autotex-te3:1262217600:autotex-tl2023,tl2023:1757894400"
JSON = '{"sources": [{"filename": "main.tex", "usage": "toplevel"}]}'
TS_2006 = 1162425599
TS_2025 = 1747065174  # 2405.08171v6, 2025-05-12


def route(tmp_path, readme: str | None, content: str, ts: int | None, auto_detect: bool = False) -> str:
    if readme:
        (tmp_path / readme).write_text(content)
    with mock.patch.multiple(tex2pdf_api, TEX2PDF_KEYS_TO_URLS=KEYS, TEX2PDF_SCOPES=SCOPES):
        return tex2pdf_api.determine_compilation_system(ts, ZeroZeroReadMe(str(tmp_path)), auto_detect)


def test_classic_00readme_xxx_routes_by_date(tmp_path):
    # quant-ph/0611124v1, 2006: an AutoTeX 00README.XXX goes to teTeX 2, not TL2023
    assert route(tmp_path, "00README.XXX", "fig1.ps ignore\n", TS_2006) == "te2"


def test_classic_00readme_xxx_side_by_side_goes_to_autotex(tmp_path):
    # 2405.08171v6 (00README.XXX: nostamp) was built by AutoTeX; tl2023 refuses it
    assert route(tmp_path, "00README.XXX", "nostamp\n", TS_2025) == "autotex-tl2023"


def test_classic_00readme_xxx_without_time_routes_like_no_00readme(tmp_path):
    assert route(tmp_path, None, "", None) == "current"
    assert route(tmp_path, "00README.XXX", "nostamp\n", None) == "current"


def test_00readme_json_without_texlive_version_is_tl2023(tmp_path):
    assert route(tmp_path, "00README.json", JSON, TS_2006) == "tl2023"
    assert route(tmp_path, "00README.json", JSON, TS_2025) == "tl2023"


def test_no_00readme_routes_by_date(tmp_path):
    assert route(tmp_path, None, "", TS_2006 + 1) == "te3"
    assert route(tmp_path, None, "", TS_2025) == "autotex-tl2023"


def test_auto_detect_side_by_side_goes_to_tl2023(tmp_path):
    assert route(tmp_path, None, "", TS_2025, auto_detect=True) == "tl2023"
