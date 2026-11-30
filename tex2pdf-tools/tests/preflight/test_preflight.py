import json
import os
import shutil
import tempfile

import pytest

import tex2pdf_tools.preflight
from tex2pdf_tools.preflight import (
    UNICODE_TEX_PACKAGES,
    IssueType,
    PreflightResponse,
    generate_preflight_response,
    escape_nonprintable,
)

from .test_file_checks import create_test_png

_DIR = os.path.abspath(os.path.dirname(__file__))
FIXTURE_DIR = os.path.join(_DIR, "fixture")

monkeypatch = pytest.MonkeyPatch()


def test_preflight_0():
    """Test for empty/missing directory response."""
    dir_path = "/no/such/directory/should/exist"
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "error"
    assert pf.status.info == "No TeX files found"
    assert len(pf.detected_toplevel_files) == 0
    assert len(pf.tex_files) == 0

def test_preflight_0():
    """Test for empty/missing directory response."""
    dir_path = "/no/such/directory/should/exist"
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "error"
    assert pf.status.info == "No TeX files found"
    assert len(pf.detected_toplevel_files) == 0
    assert len(pf.tex_files) == 0

def test_preflight_1():
    dir_path = os.path.join(FIXTURE_DIR, "include_1")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.tex_files[0].used_other_files == ["ImageOfNobelPrize.jpg"]
    # check for correct detection of output==pdf when a jpg is included
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""

def test_preflight_single_tex_1():
    dir_path = os.path.join(FIXTURE_DIR, "single_tex_1")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""

def test_preflight_single_tex_2():
    dir_path = os.path.join(FIXTURE_DIR, "single_tex_2")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    # we do NOT check for 00README entries, so nothing is ignored
    assert len(pf.detected_toplevel_files) == 3
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""

def test_preflight_single_tex_3():
    """Test recursive inclusion."""
    dir_path = os.path.join(FIXTURE_DIR, "single_tex_3")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""
    for tf in pf.tex_files:
        if tf.filename == "fake-file-1.tex":
            assert tf.used_tex_files == ["fake-file-2.TEX", "fake-file-3.tex"]
        assert tf.language.value == "latex"

def test_preflight_single_tex_4():
    """Test recursive inclusion."""
    dir_path = os.path.join(FIXTURE_DIR, "single_tex_4")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 2
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""
    for tf in pf.tex_files:
        if tf.filename == "fake-file-1.tex":
            assert tf.used_tex_files == ["fake-file-2.TEX", "fake-file-3.tex"]
            assert tf.issues[0].info == "fake-package.sty"
            assert tf.issues[0].key.value == "file_not_found"
        assert tf.language.value == "latex"


def test_preflight_multi_tex_3():
    """Test multiple files, inclusions, plain tex."""
    dir_path = os.path.join(FIXTURE_DIR, "multi_tex_3")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 8
    found = False
    for tf in pf.detected_toplevel_files:
        if tf.filename == "main.tex":
            assert \
                tf.process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
                == \
                """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""
            found = True
            break
    assert found
    found = False
    for tf in pf.detected_toplevel_files:
        if tf.filename == "plain-main.tex":
            assert \
                tf.process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
                == \
                """{"engine":"tex","lang":"tex","output":"pdf","postp":"none"}"""
            found = True
            break
    assert found
    # make sure that we do not detect section3.tex as toplevel
    found = False
    for tf in pf.detected_toplevel_files:
        if tf.filename == "section3.tex":
            found = True
            break
    assert not found


def test_preflight_roundtrip():
    """Test roundtrip behavior from json response via PreFlightResponse to json."""
    dir_path = os.path.join(FIXTURE_DIR, "2311.03267")
    pf_json: str = generate_preflight_response(dir_path, json=True)
    pf_dict: dict = json.loads(pf_json)
    pf: PreflightResponse = PreflightResponse(**pf_dict)
    pf_json_roundtrip = pf.model_dump_json(exclude_none=True, exclude_defaults=True)
    assert pf_json, pf_json_roundtrip

def test_preflight_pre_postamble():
    """Test recursive inclusion."""
    dir_path = os.path.join(FIXTURE_DIR, "pre-postamble")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename, "main.tex"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""


def test_preflight_bye_no_newline():
    """Test recursive inclusion."""
    dir_path = os.path.join(FIXTURE_DIR, "bye-no-newline")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "main.tex"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"tex","output":"pdf","postp":"none"}"""


def test_preflight_pdf_only_submission():
    """Test PDF only submission."""
    dir_path = os.path.join(FIXTURE_DIR, "single-pdf")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "hello-world.pdf"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"unknown","lang":"pdf","output":"unknown","postp":"none"}"""
    assert pf.detected_toplevel_files[0].process.compiler.compiler_string == "pdf_submission"


def test_preflight_html_only_submission():
    """Test HTML only submission."""
    dir_path = os.path.join(FIXTURE_DIR, "html_1")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "paper.html"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"unknown","lang":"html","output":"unknown","postp":"none"}"""
    assert pf.detected_toplevel_files[0].process.compiler.compiler_string == "html_submission"


def test_anc_files_submission():
    """Test submission with ancillary files."""
    dir_path = os.path.join(FIXTURE_DIR, "anc_files_1")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""
    assert len(pf.ancillary_files) == 2


def test_index_biblio_1():
    """Test index and bibliographies."""
    dir_path = os.path.join(FIXTURE_DIR, "index_test_1")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""
    assert \
        pf.detected_toplevel_files[0].process.index.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"pre_generated":true,"can_be_generated":false}"""
    assert \
        pf.detected_toplevel_files[0].process.bibliography.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"pre_generated":true,"can_be_generated":true}"""
    for tf in pf.tex_files:
        if tf.filename == "ms.tex":
            assert tf.used_tex_files == ["the-rest.tex"]
            assert tf.used_idx_files == ["ms.adx", "ms.bdx"]
            assert tf.used_ind_files == ["ms.and", "ms.bnd"]
        if tf.filename == "the-rest.tex":
            assert tf.used_bib_files == ["biblio.bib"]


def test_index_biblio_2():
    """Test index and bibliographies - missing index definition."""
    dir_path = os.path.join(FIXTURE_DIR, "index_test_2")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    for tf in pf.detected_toplevel_files:
        if tf.filename == "ms.tex":
            assert len(tf.issues) == 1
            assert tf.issues[0].info == "index definition for tag-b not found"


def test_preflight_no_hyperref():
    dir_path = os.path.join(FIXTURE_DIR, "single_tex_1")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value =="success"
    assert pf.detected_toplevel_files[0].hyperref_found == False

def test_preflight_with_hyperref():
    dir_path = os.path.join(FIXTURE_DIR, "use_hyperref")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert pf.detected_toplevel_files[0].hyperref_found == True

def test_eps_dvips():
    """Test dvips_ps2pdf selection when eps are included."""
    dir_path = os.path.join(FIXTURE_DIR, "eps-test")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "main.tex"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"dvi","postp":"dvips_ps2pdf"}"""

def test_eps_dvips_enable_pdfetex():
    """Test dvips_ps2pdf selection when eps are included."""
    dir_path = os.path.join(FIXTURE_DIR, "eps-test")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "main.tex"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"dvi","postp":"dvips_ps2pdf"}"""

def test_epsfig_dvips():
    """Test epsfig image extraction."""
    dir_path = os.path.join(FIXTURE_DIR, "epsfig-test")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "main.tex"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"dvi","postp":"dvips_ps2pdf"}"""
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            assert sorted(tf.used_other_files), ["bla.eps", "foo.eps"]


def test_mixed_images():
    """Test failure when mixing png and eps."""
    dir_path = os.path.join(FIXTURE_DIR, "mixed-images")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "main.tex"
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"xetex","lang":"latex","output":"pdf","postp":"none"}"""


def test_multi_include_cmds():
    """Test multiple consecutive include commands."""
    dir_path = os.path.join(FIXTURE_DIR, "multi-include-cmds")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    found_main = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_tex_files) == ["a.sty", "b.sty", "c.tex", "e.tex"]
            assert sorted(tf.used_other_files) == ["aa.jpg", "bb.jpg", "cc.jpg", "dd.png", "ee.jpg"]
    assert found_main

def test_no_final_newline():
    """Test whether detection of include command works with no final newline."""
    dir_path = os.path.join(FIXTURE_DIR, "last-line-no-newline")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert pf.detected_toplevel_files[0].filename == "main.tex"
    found_foo_tex = False
    for tf in pf.tex_files:
        if tf.filename == "foo.tex":
            found_foo_tex = True
            assert tf.used_tex_files == ["bla.tex"]
    assert found_foo_tex

def test_biber_good_version_32():
    """Test bbl version matching arXiv TeX version."""
    dir_path = os.path.join(FIXTURE_DIR, "bbl_version_good")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert tf.process.bibliography.pre_generated == True
    assert tf.process.bibliography.can_be_generated == True
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 1
    assert tf.issues[0].key == IssueType.bbl_version_needs_previous_version

def test_biber_good_version_33():
    """Test bbl version not matching arXiv TeX version."""
    dir_path = os.path.join(FIXTURE_DIR, "bbl_version_good_33")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert tf.process.bibliography.pre_generated == True
    assert tf.process.bibliography.can_be_generated == True
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0

def test_biber_bad_version_31():
    """Test bbl version not matching arXiv TeX version."""
    dir_path = os.path.join(FIXTURE_DIR, "bbl_version_mismatch")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert tf.process.bibliography.pre_generated == True
    assert tf.process.bibliography.can_be_generated == True
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 1
    issue = tf.issues[0]
    assert issue.key == IssueType.bbl_version_mismatch
    assert issue.filename == "bla.bbl"

def test_multi_usepackage():
    """Test usepackage with multiple entries."""
    dir_path = os.path.join(FIXTURE_DIR, "multi-usepackage")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    found_main = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_tex_files) == ["a.sty", "b.sty", "c.sty"]
    assert found_main

def test_svg_compiler_detection():
    """Test correct compiler detection despite unsupported img extension."""
    dir_path = os.path.join(FIXTURE_DIR, "svg-include-compiler")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert \
        pf.detected_toplevel_files[0].process.compiler.model_dump_json(exclude_none=True, exclude_defaults=True) \
        == \
        """{"engine":"tex","lang":"latex","output":"pdf","postp":"none"}"""


def test_overlapping_filenames():
    """Test same filename for multiple file types."""
    dir_path = os.path.join(FIXTURE_DIR, "overlapping-filenames")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    found_main = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_tex_files) == ["article.tex"]
    assert found_main

def test_overpic_filenames():
    """Test overpic environment detection."""
    dir_path = os.path.join(FIXTURE_DIR, "overpic")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    found_main = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_other_files) == ["foo.jpg"]
    assert found_main

def test_addplot_filenames():
    """Test addplot environment detection."""
    dir_path = os.path.join(FIXTURE_DIR, "addplot")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    found_main = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_other_files) == ["data1.txt", "data2.txt"]
    assert found_main

def test_addplot_2():
    """Test addplot environment detection."""
    dir_path = os.path.join(FIXTURE_DIR, "addplot-2")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 1
    assert pf.tex_files[0].used_other_files == ['something.csv']

def test_quoted_arguments():
    """Test quoted arguments to commands."""
    dir_path = os.path.join(FIXTURE_DIR, "quoted-arguments")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    found_main = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_other_files) == ["bla bla.jpg", "foo.png"]
    assert found_main

def test_bbl_bib():
    """Test submission with bbl and bib present."""
    dir_path = os.path.join(FIXTURE_DIR, "bbl-bib")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert tf.process.bibliography.pre_generated == True
    assert tf.process.bibliography.can_be_generated == True
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    assert tf.used_bib_files == ["xxx.bib"]
    assert tf.used_other_files == []


def test_bbl_no_bib():
    """Test submission with bbl but without bib present."""
    dir_path = os.path.join(FIXTURE_DIR, "bbl-no-bib")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert tf.process.bibliography.pre_generated
    assert tf.process.bibliography.can_be_generated == False
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    assert tf.used_bib_files == []
    assert tf.used_other_files == ["main.bbl"]


def test_bib_no_bbl():
    """Test submission with bib but without bbl present."""
    dir_path = os.path.join(FIXTURE_DIR, "bib-no-bbl")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert tf.process.bibliography.pre_generated == False
    assert tf.process.bibliography.can_be_generated
    # bbl is missing, but we have bib around
    assert len(tf.issues) == 0
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    assert tf.used_bib_files == ["xxx.bib"]
    assert tf.used_other_files == []


def test_multi_bib_no_bbl():
    """Test submission with multiple bib, no bbl, one bib missing."""
    dir_path = os.path.join(FIXTURE_DIR, "multi-bib-no-bbl")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert not tf.process.bibliography.pre_generated
    assert not tf.process.bibliography.can_be_generated
    # bbl is missing, but we have bib around
    assert len(tf.issues) == 2
    assert \
        sorted([issue.key for issue in tf.issues]) \
        == \
        [IssueType.bbl_bib_file_missing, IssueType.issue_in_subfile]
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 1
    assert tf.issues[0].key == IssueType.file_not_found
    assert tf.issues[0].filename == "yyy.bib"
    assert tf.used_bib_files == ["xxx.bib"]
    assert tf.used_other_files == []


def test_no_bbl_no_bib():
    """Test submission with no bib nor bbl present."""
    dir_path = os.path.join(FIXTURE_DIR, "no-bbl-no-bib")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert not tf.process.bibliography.pre_generated
    assert len(tf.issues) == 2
    assert \
        sorted([issue.key for issue in tf.issues]) \
        == \
        [IssueType.bbl_bib_file_missing, IssueType.issue_in_subfile]
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 1
    assert tf.issues[0].key == IssueType.file_not_found
    assert tf.issues[0].filename == "xxx.bib"
    assert tf.used_bib_files == []
    assert tf.used_other_files == []


def test_biber_bibtex_mix():
    """Test submission with no bib nor bbl present."""
    dir_path = os.path.join(FIXTURE_DIR, "bibtex-and-biber")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert len(tf.issues) == 1
    assert tf.issues[0].key == IssueType.multiple_bibliography_types
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    assert tf.used_bib_files == ["xxx.bib", "xxx.bib"]
    assert tf.used_other_files == []

def test_biblatex_with_bibliography():
    r"""Test submission with using biblatex and \bibliography."""
    dir_path = os.path.join(FIXTURE_DIR, "biblatex-bibliography")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert len(tf.issues) == 0
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    assert tf.used_bib_files == ["xxx.bib"]
    assert tf.used_other_files == []

def test_double_slash_normalization():
    """Test double slash normalization present."""
    dir_path = os.path.join(FIXTURE_DIR, "double-slash-normalization")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    found_main = False
    found_sub = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_other_files) == ["subdir/img.png"]
            assert sorted(tf.used_tex_files) == ["subdir/bla.tex"]
        if tf.filename == "subdir/bla.tex":
            found_sub = True
    assert found_main
    assert found_sub


def test_file_arguments_reach_kpse_search_as_written():
    """File arguments go to kpse_search.lua one per line and come back unchanged.

    \\includegraphics{\\elslogo}, as in Elsevier's template, is reported missing as written, with one
    backslash. A newline, as from a redefined \\includegraphics, stays escaped, so the files after it
    are still found, a non-ASCII name included.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        with open(os.path.join(tmpdir, "main.tex"), "w", encoding="utf-8") as f:
            f.write(
                "\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\n"
                "\\includegraphics{\\elslogo}\n\\includegraphics{fig\nure}\n"
                "\\includegraphics{figür}\n\\includegraphics{plain}\n\\end{document}\n"
            )
        create_test_png(os.path.join(tmpdir, "figür.png"), 10, 10)
        create_test_png(os.path.join(tmpdir, "plain.png"), 10, 10)
        pf: PreflightResponse = generate_preflight_response(tmpdir)
    [tf] = [tf for tf in pf.tex_files if tf.filename == "main.tex"]
    assert [issue.info for issue in tf.issues] == ["\\elslogo", "fig\\nure"]
    assert sorted(tf.used_other_files) == ["figür.png", "plain.png"]


@pytest.mark.parametrize(
    "text, shown",
    [("\\elslogo", "\\elslogo"), ("fig\nure.png", "fig\\nure.png"), ("figür.png", "figür.png")],
)
def test_only_characters_that_are_not_printable_are_escaped(text, shown):
    """A redefined \\includegraphics can put a newline in a file argument."""
    assert escape_nonprintable(text) == shown


def test_plain_tex_sub():
    """Test plain tex files with sub files."""
    dir_path = os.path.join(FIXTURE_DIR, "plain-tex-sub")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    tf = pf.detected_toplevel_files[0]
    assert tf.process.compiler.engine == "tex"
    assert tf.process.compiler.lang == "tex"
    assert tf.process.compiler.output == "pdf"
    assert tf.process.compiler.postp == "none"

def test_plain_tex_sub_enable_pdfetex():
    """Test plain tex files with sub files."""
    dir_path = os.path.join(FIXTURE_DIR, "plain-tex-sub")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    tf = pf.detected_toplevel_files[0]
    assert tf.process.compiler.engine == "tex"
    assert tf.process.compiler.lang == "tex"
    assert tf.process.compiler.output == "pdf"
    assert tf.process.compiler.postp == "none"


def test_plain_no_bye():
    r"""Test plain tex files without \bye."""
    dir_path = os.path.join(FIXTURE_DIR, "plain-tex-no-bye")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    tf = pf.detected_toplevel_files[0]
    assert tf.process.compiler.engine == "tex"
    assert tf.process.compiler.lang == "tex"
    assert tf.process.compiler.output == "pdf"
    assert tf.process.compiler.postp == "none"

def test_tikz_pgf_library_0():
    """Test tikzlibrary loading system pgfarrow.meta."""
    dir_path = os.path.join(FIXTURE_DIR, "arrowmeta")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0

def test_tikz_pgf_library_1():
    """Test tikzlibrary loading tikzfoobar.code.tex."""
    dir_path = os.path.join(FIXTURE_DIR, "tikzlib-1")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    found_main = False
    found_tikz = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_tex_files) == ["tikzlibraryfoobar.code.tex"]
        if tf.filename == "tikzlibraryfoobar.code.tex":
            found_tikz = True
    assert found_main
    assert found_tikz

def test_tikz_pgf_library_2():
    """Test tikzlibrary loading pgffoobar.code.tex."""
    dir_path = os.path.join(FIXTURE_DIR, "tikzlib-2")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    found_main = False
    found_tikz = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_tex_files) == ["pgflibraryfoobar.code.tex"]
        if tf.filename == "pgflibraryfoobar.code.tex":
            found_tikz = True
    assert found_main
    assert found_tikz

def test_tikz_pgf_library_3():
    """Test tikzlibrary loading tikzfoobar.code.tex when both present."""
    dir_path = os.path.join(FIXTURE_DIR, "tikzlib-3")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 3
    tf = pf.tex_files[0]
    assert len(tf.issues) == 0
    found_main = False
    found_tikz = False
    found_pgf = False
    for tf in pf.tex_files:
        if tf.filename == "main.tex":
            found_main = True
            assert sorted(tf.used_tex_files) == ["tikzlibraryfoobar.code.tex"]
        if tf.filename == "pgflibraryfoobar.code.tex":
            found_pgf = True
        if tf.filename == "tikzlibraryfoobar.code.tex":
            found_tikz = True
    assert found_main
    assert found_tikz
    assert found_pgf

def test_latex209():
    """Test submission in latex209 format."""
    dir_path = os.path.join(FIXTURE_DIR, "latex209")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    tf = pf.detected_toplevel_files[0]
    assert len(tf.issues) == 1
    assert tf.issues[0].key == IssueType.unsupported_compiler_type_latex209


def test_amstex_documentstyle():
    """Test documentstyle from amstex."""
    dir_path = os.path.join(FIXTURE_DIR, "amstex-documentstyle")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    tf = pf.detected_toplevel_files[0]
    assert tf.process.compiler.engine == "tex"
    assert tf.process.compiler.lang == "tex"
    assert tf.process.compiler.output == "pdf"
    assert tf.process.compiler.postp == "none"

def test_unicode_tex_packages():
    """Test submission with unicode packages."""
    for pkg in UNICODE_TEX_PACKAGES:
        dir_path = os.path.join(FIXTURE_DIR, f"unicode-tex-{pkg}")
        pf: PreflightResponse = generate_preflight_response(dir_path)
        assert pf.status.key.value == "success"
        assert len(pf.detected_toplevel_files) == 1
        assert len(pf.tex_files) == 1
        tf = pf.detected_toplevel_files[0]
        assert tf.process.compiler.engine == "xetex"
        assert tf.process.compiler.lang == "latex"
        assert tf.process.compiler.output == "pdf"
        assert tf.process.compiler.postp == "none"


def test_img_in_cls():
    """Test detection of images loaded in cls files."""
    dir_path = os.path.join(FIXTURE_DIR, "img-in-cls")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 2
    found_cls: bool = False
    for tf in pf.tex_files:
        if tf.filename == "rsproca_new.cls":
            found_cls = True
            assert \
                sorted(tf.used_other_files) \
                == \
                sorted([
                    "RS_Pubs_Logo_Line_CMYK.pdf", "RSTA_OpenAccesslogo_RGB.pdf",
                    "RS_crossmark_logo.pdf", "PROCEEDINGS_A_RGB.pdf"
                ])
    assert found_cls

def test_tcblibrary():
    """Test detection of tcblibrary loaded files."""
    dir_path = os.path.join(FIXTURE_DIR, "tcblibrary")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 1
    assert len(pf.tex_files[0].issues) == 0

def test_bst_included():
    """Test detection of bst files included in submission."""
    dir_path = os.path.join(FIXTURE_DIR, "bst-detection")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 1
    assert len(pf.tex_files[0].issues) == 0
    assert pf.tex_files[0].used_other_files == ["ieeetr.bst"]

def test_bst_system():
    """Test detection of bst files from system tree."""
    dir_path = os.path.join(FIXTURE_DIR, "bst-detection-system")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 1
    assert len(pf.tex_files[0].issues) == 0
    assert pf.tex_files[0].used_other_files == []

def test_pdf_with_javascript():
    """Test detection of PDF file with javascript embedded."""
    dir_path = os.path.join(FIXTURE_DIR, "pdf-with-javascript")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    # javascript is a warning, so the submission still succeeds ...
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 0
    # ... but the finding is surfaced as a (non-blocking) issue on the PDF toplevel
    tlf = pf.detected_toplevel_files[0]
    assert [i.info for i in tlf.issues] == ["pdf-contains-js"]
    assert tlf.issues[0].key.value == "pdf_javascript"
    assert tlf.issues[0].filename == "main.pdf"

def test_fontspec_font_detection():
    """Test detection of font files used by fontspec commands."""
    dir_path = os.path.join(FIXTURE_DIR, "fontspec-font-detection")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    assert len(pf.tex_files) == 1
    tf = pf.tex_files[0]
    assert tf.used_other_files == [ "texgyrepagella-bold-as-batman.otf" ]
    assert sorted([x.info for x in tf.issues]) == \
        sorted([
            "texgyrepagella-reverseitalic.ttf", "texgyrepagella-italic2.otf", "texgyrepagella-italic3.otf",
            "CharisSIL-notfound.ttf", "texgyrepagella-superregular.otf", "missing1.otf",
        ])

def test_exe_detection():
    """Test detection of exe files."""
    dir_path = os.path.join(FIXTURE_DIR, "detect-exe")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "error"
    assert pf.status.info == "QA check failed: exe-in-submission"
    assert len(pf.detected_toplevel_files) == 0
    assert len(pf.tex_files) == 0


def test_pngcheck_available():
    """Test that pngcheck is available on the system.

    This is a prerequisite for the pdftex fast-copy tests to work correctly.
    """
    import shutil

    pngcheck_path = shutil.which("pngcheck")
    assert pngcheck_path is not None, "pngcheck binary is not available in PATH"


def test_pdftex_fast_copy_oversized_images():
    """Test that large PNG images with pdftex-fast-copy support are not marked as oversized.

    This test verifies the behavior where:
    - Large PNG images that support pdftex fast copy (simple RGB) are NOT marked as oversized
    - Large PNG images without fast copy support (with alpha/problematic chunks) ARE marked as oversized
    - Small images are never marked as oversized regardless of fast copy support
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create a minimal LaTeX file that includes the images
        tex_content = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
Test document with images.
\includegraphics{large_fast_copy.png}
\includegraphics{large_no_fast_copy.png}
\includegraphics{small_image.png}
\end{document}
"""
        tex_file = os.path.join(tmpdir, "main.tex")
        with open(tex_file, "w") as f:
            f.write(tex_content)

        # Create large PNG that supports fast copy (simple RGB, no problematic chunks)
        # 7000x7000 = 49MP which exceeds the 34MP threshold
        large_fast_copy = os.path.join(tmpdir, "large_fast_copy.png")
        create_test_png(large_fast_copy, 7000, 7000, color_type=2)

        # Create large PNG that does NOT support fast copy (has alpha channel)
        # 7000x7000 = 49MP which exceeds the 34MP threshold
        large_no_fast_copy = os.path.join(tmpdir, "large_no_fast_copy.png")
        create_test_png(large_no_fast_copy, 7000, 7000, color_type=6)  # color_type=6 is RGBA

        # Create small PNG (below threshold)
        # 1000x1000 = 1MP which is well below the 34MP threshold
        small_image = os.path.join(tmpdir, "small_image.png")
        create_test_png(small_image, 1000, 1000, color_type=2)

        # Run preflight
        pf: PreflightResponse = generate_preflight_response(tmpdir)

        # The preflight should succeed (warnings don't cause failure)
        assert pf.status.key.value == "success"

        # We should have at least one detected toplevel file
        assert len(pf.detected_toplevel_files) > 0

        # Check image_files field in the PreflightResponse
        assert len(pf.image_files) == 3, "Should have info about all 3 images"

        # Find each image in the image_files list
        large_fast_info = next((img for img in pf.image_files if img.filename == "large_fast_copy.png"), None)
        large_no_fast_info = next((img for img in pf.image_files if img.filename == "large_no_fast_copy.png"), None)
        small_info = next((img for img in pf.image_files if img.filename == "small_image.png"), None)

        assert large_fast_info is not None, "Should find large_fast_copy.png in image_files"
        assert large_no_fast_info is not None, "Should find large_no_fast_copy.png in image_files"
        assert small_info is not None, "Should find small_image.png in image_files"

        # Verify dimensions
        assert large_fast_info.width == 7000
        assert large_fast_info.height == 7000
        assert large_fast_info.megapixels == 49.0

        assert large_no_fast_info.width == 7000
        assert large_no_fast_info.height == 7000
        assert large_no_fast_info.megapixels == 49.0

        assert small_info.width == 1000
        assert small_info.height == 1000
        assert small_info.megapixels == 1.0

        # Check pdftex-fast-copy field - pngcheck should be available
        assert large_fast_info.pdftex_fast_copy is True, "Simple RGB PNG should support fast copy"
        assert large_no_fast_info.pdftex_fast_copy is False, "PNG with alpha should not support fast copy"

        # The key check: only large_no_fast_copy should be marked as oversized
        assert not large_fast_info.is_oversized, \
            "Large PNG with fast copy support should NOT be marked as oversized"
        assert large_no_fast_info.is_oversized, \
            "Large PNG without fast copy support SHOULD be marked as oversized"
        assert not small_info.is_oversized, \
            "Small image should NOT be marked as oversized"

        # Check that we have an oversized warning issue for exactly 1 image
        has_oversized_warning = False
        for issue in pf.detected_toplevel_files[0].issues:
            if issue.key.value == "oversized_image":
                has_oversized_warning = True
                # The warning info should mention 1 oversized image
                assert "1" in issue.info

        # We should have found the oversized warning
        assert has_oversized_warning, "Expected to find oversized image warning in preflight issues"


def test_pdftex_fast_copy_with_problematic_chunks():
    """Test that large PNG images with problematic chunks are marked as oversized.

    This test verifies that PNG images with chunks that prevent fast copy
    (gAMA, sRGB, cHRM, iCCP, etc.) are correctly identified and marked as oversized
    when they exceed the size threshold.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create a minimal LaTeX file
        tex_content = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
Test document.
\includegraphics{large_with_gamma.png}
\includegraphics{large_with_srgb.png}
\end{document}
"""
        tex_file = os.path.join(tmpdir, "main.tex")
        with open(tex_file, "w") as f:
            f.write(tex_content)

        # Create large PNG with gAMA chunk (prevents fast copy)
        # 7000x7000 = 49MP which exceeds the 34MP threshold
        large_with_gamma = os.path.join(tmpdir, "large_with_gamma.png")
        create_test_png(large_with_gamma, 7000, 7000, color_type=2, extra_chunks=[b"gAMA"])

        # Create large PNG with sRGB chunk (prevents fast copy)
        large_with_srgb = os.path.join(tmpdir, "large_with_srgb.png")
        create_test_png(large_with_srgb, 7000, 7000, color_type=2, extra_chunks=[b"sRGB"])

        # Run preflight
        pf: PreflightResponse = generate_preflight_response(tmpdir)

        # Should succeed with warnings
        assert pf.status.key.value == "success"
        assert len(pf.detected_toplevel_files) > 0

        # Check that both images are in image_files
        assert len(pf.image_files) == 2, "Should have info about both images"

        gamma_info = next((img for img in pf.image_files if img.filename == "large_with_gamma.png"), None)
        srgb_info = next((img for img in pf.image_files if img.filename == "large_with_srgb.png"), None)

        assert gamma_info is not None
        assert srgb_info is not None

        # Both should be marked as oversized
        assert gamma_info.is_oversized, "PNG with gAMA chunk should be marked as oversized"
        assert srgb_info.is_oversized, "PNG with sRGB chunk should be marked as oversized"

        # Verify fast-copy is False for both
        assert not gamma_info.pdftex_fast_copy, "PNG with gAMA should not support fast copy"
        assert not srgb_info.pdftex_fast_copy, "PNG with sRGB should not support fast copy"

        # Check that we have an oversized warning issue
        has_oversized_warning = False
        for issue in pf.detected_toplevel_files[0].issues:
            if issue.key.value == "oversized_image":
                has_oversized_warning = True

        assert has_oversized_warning, "Expected to find oversized image warning"


def test_pdftex_fast_copy_all_small_images():
    """Test that when all images are below the threshold, no oversized warning is issued."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create a minimal LaTeX file
        tex_content = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
Test document.
\includegraphics{small1.png}
\includegraphics{small2.png}
\end{document}
"""
        tex_file = os.path.join(tmpdir, "main.tex")
        with open(tex_file, "w") as f:
            f.write(tex_content)

        # Create small PNG images (well below 34MP threshold)
        small1 = os.path.join(tmpdir, "small1.png")
        create_test_png(small1, 2000, 2000, color_type=2)  # 4MP

        small2 = os.path.join(tmpdir, "small2.png")
        create_test_png(small2, 3000, 3000, color_type=6)  # 9MP, has alpha but small enough

        # Run preflight
        pf: PreflightResponse = generate_preflight_response(tmpdir)

        # Should succeed
        assert pf.status.key.value == "success"
        assert len(pf.detected_toplevel_files) > 0

        # should contain image info
        assert len(pf.image_files) == 2, "image_files fields should always be included"

        for img in pf.image_files:
            assert not img.is_oversized, f"Small image {img.filename} should not be marked as oversized"

        # Should not have any issues reported
        assert not pf.detected_toplevel_files[0].issues, \
            f"Should not have any issues at all but found {pf.detected_toplevel_files[0].issues}"


_SIMPLE_TEX = r"""\documentclass{article}
\usepackage{graphicx}
\begin{document}
Hello world.
\end{document}
"""

_VALID_PDF = os.path.join(FIXTURE_DIR, "single-pdf", "hello-world.pdf")


def test_pdf_are_pdf_no_pdf_files():
    """Preflight on a submission with no .pdf files: check is a no-op and passes."""
    with tempfile.TemporaryDirectory() as tmpdir:
        with open(os.path.join(tmpdir, "main.tex"), "w") as f:
            f.write(_SIMPLE_TEX)

        pf: PreflightResponse = generate_preflight_response(tmpdir)
        assert pf.status.key.value == "success"
        all_issues = [i for tf in pf.detected_toplevel_files for i in tf.issues]
        assert not any(i.key == IssueType.pdf_not_pdf for i in all_issues)


def test_pdf_are_pdf_valid_pdf_passes():
    """A real PDF included as a figure is accepted without errors."""
    with tempfile.TemporaryDirectory() as tmpdir:
        shutil.copy(_VALID_PDF, os.path.join(tmpdir, "figure.pdf"))
        tex = _SIMPLE_TEX.replace(r"\end{document}", r"\includegraphics{figure}" + "\n" + r"\end{document}")
        with open(os.path.join(tmpdir, "main.tex"), "w") as f:
            f.write(tex)

        pf: PreflightResponse = generate_preflight_response(tmpdir)
        assert pf.status.key.value == "success"
        all_issues = [i for tf in pf.detected_toplevel_files for i in tf.issues]
        assert not any(i.key == IssueType.pdf_not_pdf for i in all_issues)


def test_pdf_are_pdf_nonpdf_renamed_detected():
    """A text file renamed to .pdf is detected and causes an error status."""
    with tempfile.TemporaryDirectory() as tmpdir:
        with open(os.path.join(tmpdir, "fake.pdf"), "w") as f:
            f.write("This is definitely not a PDF file.\n")
        with open(os.path.join(tmpdir, "main.tex"), "w") as f:
            f.write(_SIMPLE_TEX)

        pf: PreflightResponse = generate_preflight_response(tmpdir)
        assert pf.status.key.value == "error"
        assert "QA check failed" in pf.status.info
        assert "PDF" in pf.status.info


def test_pdf_are_pdf_nonpdf_renamed_detected_single_pdf():
    """A text file renamed to .pdf is detected and causes an error status."""
    with tempfile.TemporaryDirectory() as tmpdir:
        with open(os.path.join(tmpdir, "fake.pdf"), "w") as f:
            f.write("This is definitely not a PDF file.\n")

        pf: PreflightResponse = generate_preflight_response(tmpdir)
        assert pf.status.key.value == "error"
        assert "QA check failed" in pf.status.info
        assert "PDF" in pf.status.info


def test_graphics_driver_dvipdfm():
    """Test that dvipdfm driver option on graphicx is flagged as unsupported."""
    dir_path = os.path.join(FIXTURE_DIR, "graphics-driver-dvipdfm")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    driver_issues = [i for tf in pf.tex_files for i in tf.issues if i.key == IssueType.graphics_driver_unsupported]
    assert len(driver_issues) == 1
    assert "dvipdfm" in driver_issues[0].info
    assert "not supported" in driver_issues[0].info


def test_graphics_driver_explicit():
    """Test that explicit driver option on graphicx generates a warning."""
    dir_path = os.path.join(FIXTURE_DIR, "graphics-driver-dvips")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    driver_issues = [i for tf in pf.tex_files for i in tf.issues if i.key == IssueType.graphics_driver_option]
    assert len(driver_issues) == 1
    assert "dvips" in driver_issues[0].info
    assert "auto-detected" in driver_issues[0].info


def test_graphics_no_driver_option():
    """Test that graphicx without driver option produces no driver warnings."""
    dir_path = os.path.join(FIXTURE_DIR, "graphics-driver-none")
    pf: PreflightResponse = generate_preflight_response(dir_path)
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    driver_issues = [
        i for tf in pf.tex_files for i in tf.issues
        if i.key in (IssueType.graphics_driver_option, IssueType.graphics_driver_unsupported)
    ]
    assert len(driver_issues) == 0


def test_preflight_unsupported_zzrm_format(tmp_path):
    """An uploaded 00README.yaml should produce an unsupported_zzrm_format issue."""
    (tmp_path / "main.tex").write_text(
        r"\documentclass{article}\begin{document}hello\end{document}"
    )
    (tmp_path / "00README.yaml").write_text("process:\n  compiler: pdflatex\n")
    pf: PreflightResponse = generate_preflight_response(str(tmp_path))
    assert pf.status.key.value == "success"
    assert len(pf.detected_toplevel_files) == 1
    issues = pf.detected_toplevel_files[0].issues
    assert any(
        i.key == IssueType.unsupported_zzrm_format and i.filename == "00README.yaml"
        for i in issues
    )

