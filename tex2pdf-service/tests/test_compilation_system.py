from unittest import mock

import tex2pdf
from tex2pdf import tex2pdf_api
from tex2pdf_tools.zerozeroreadme import ZeroZeroReadMe

KEYS = {"autotex-te2": "te2", "autotex-te3": "te3", "autotex-tl2023": "autotex-tl2023", "tl2023": "tl2023"}
# as the production default: AutoTeX and TL2023 side by side until 2026-05-22 (SWORD without 00README.json)
SCOPES = "autotex-te2:1162425600:autotex-te3:1262217600:autotex-tl2023,tl2023:1779408000"
JSON = '{"sources": [{"filename": "main.tex", "usage": "toplevel"}]}'
TS_2006 = 1162425599
TS_2025 = 1747065174  # 2405.08171v6, 2025-05-12
TS_SWORD = 1761579570  # 2210.07380v6, SWORD deposit 2025-10-27, built by AutoTeX
TS_JSON = 1779439842  # 2504.01733v5, 2026-05-22, the first SWORD deposit with a 00README.json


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


def test_sword_without_00readme_json_until_2026_05_22_goes_to_autotex(tmp_path):
    # SWORD deposits got no 00README.json until 2026-05-21; AutoTeX TL2023 built them
    assert route(tmp_path, "00README.XXX", "nostamp\n", TS_SWORD) == "autotex-tl2023"
    assert route(tmp_path, None, "", TS_SWORD) == "autotex-tl2023"


def test_no_00readme_json_after_2026_05_22_is_current(tmp_path):
    assert route(tmp_path, None, "", TS_JSON) == "current"


def test_default_scopes_end_autotex_at_2026_05_22():
    assert tex2pdf.TEX2PDF_DEFAULT_SCOPES.endswith("autotex-tl2023,tl2023:1779408000")
