# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from rebrand_strings import message_ids, rebrand_text, rewrite_xtb  # noqa: E402

GRIT_DIR = ROOT / "third_party/ungoogled-chromium-macos/build/src/tools/grit"
needs_grit = pytest.mark.skipif(not GRIT_DIR.is_dir(), reason="Chromium source tree not unpacked")


def test_product_name_replaced():
    assert rebrand_text("Set Chromium as your default browser", "LT") == "Set LT as your default browser"


def test_credit_lines_kept():
    assert rebrand_text("Copyright 2026 The Chromium Authors", "LT") == "Copyright 2026 The Chromium Authors"
    s = 'made possible by the <ph name="BEGIN_LINK_CHROMIUM">&lt;a&gt;</ph>Chromium<ph name="END_LINK_CHROMIUM">&lt;/a&gt;</ph> open source project'
    assert rebrand_text(s, "LT") == s


def test_other_products_kept():
    assert rebrand_text("Chromium OS", "LT") == "Chromium OS"
    assert rebrand_text("ChromiumOS", "LT") == "ChromiumOS"


def test_inflected_forms_replaced():  # translations attach suffixes
    assert rebrand_text("Chromiumu", "LT") == "LTu"


def test_earlier_name_renamed():  # trees rebranded as BrowserLT pick up the new name
    assert rebrand_text("Over BrowserLT", "LT") == "Over LT"


def test_rewrite_xtb_moves_ids_and_text():
    xtb = '<translation id="111">Over Chromium</translation>\n<translation id="222">Ander</translation>'
    out = rewrite_xtb(xtb, {"111": "999"}, "LT")
    assert '<translation id="999">Over LT</translation>' in out
    assert '<translation id="222">Ander</translation>' in out  # unmapped: untouched


def test_rewrite_xtb_leaves_unmapped_chromium_alone():
    xtb = '<translation id="333">Chromium</translation>'
    assert rewrite_xtb(xtb, {}, "LT") == xtb


def test_xtb_placeholders_survive():
    xtb = '<translation id="1">Chromium <ph name="BEGIN_LINK_CHROMIUM"/>Chromium<ph name="END_LINK_CHROMIUM"/></translation>'
    assert rewrite_xtb(xtb, {"1": "2"}, "LT") == (
        '<translation id="2">LT <ph name="BEGIN_LINK_CHROMIUM"/>Chromium<ph name="END_LINK_CHROMIUM"/></translation>'
    )


def test_translated_credit_link_kept():  # et, lt, iw inflect or quote the linked name
    for linked in ("Chromiumi", "„Chromium“", " Chromium‏"):
        s = 'Chromiumi pakkuda <ph name="BEGIN_LINK_CHROMIUM" />%s<ph name="END_LINK_CHROMIUM" /> projekt' % linked
        assert rebrand_text(s, "LT") == s.replace("Chromiumi pakkuda", "LTi pakkuda", 1)


def test_translated_chromium_os_kept():  # de uses a no-break space, sr Cyrillic
    assert rebrand_text("Chromium OS konnte die Chromium-Daten", "LT") == "Chromium OS konnte die LT-Daten"
    assert rebrand_text("Chromium ОС није", "LT") == "Chromium ОС није"


GRD = """<?xml version="1.0" encoding="UTF-8"?>
<grit latest_public_release="0" current_release="1" source_lang_id="en" enc_check="möl">
  <outputs>
    <output filename="grit/s.h" type="rc_header" />
  </outputs>
  <translations>
    <file path="s_nl.xtb" lang="nl" />
  </translations>
  <release seq="1">
    <messages fallback_to_english="true">
      <part file="s.grdp" />
      <if expr="undefined_flag">
        <then>
          <message name="IDS_A" desc="d">Google Chrome for Testing</message>
        </then>
        <else>
          <message name="IDS_A" desc="d">About Chromium</message>
        </else>
      </if>
      <message name="IDS_C" desc="d">The Chromium Authors</message>
    </messages>
  </release>
</grit>
"""
GRDP = """<?xml version="1.0" encoding="utf-8"?>
<grit-part>
  <message name="IDS_B" desc="d">Get help with Chromium</message>
</grit-part>
"""


def _tree(tmp_path):
    app = tmp_path / "chrome/app"
    app.mkdir(parents=True)
    (app / "chromium_strings.grd").write_text(GRD, encoding="utf-8")
    (app / "s.grdp").write_text(GRDP, encoding="utf-8")
    comp = tmp_path / "components"
    comp.mkdir()
    (comp / "components_chromium_strings.grd").write_text(
        GRD.replace('<file path="s_nl.xtb" lang="nl" />', "").replace('<part file="s.grdp" />', ""),
        encoding="utf-8",
    )
    theme = tmp_path / "chrome/app/theme/chromium"
    theme.mkdir(parents=True)
    (theme / "BRANDING").write_text("PRODUCT_FULLNAME=LT Browser\nPRODUCT_SHORTNAME=LT\n", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/grit").symlink_to(GRIT_DIR)
    return app / "chromium_strings.grd"


@needs_grit
def test_message_ids_cover_parts_and_every_if_branch(tmp_path):
    names = [name for name, _ in message_ids(_tree(tmp_path), GRIT_DIR)]
    assert names == ["IDS_B", "IDS_A", "IDS_A", "IDS_C"]


@needs_grit
def test_cli_moves_translations_and_second_run_changes_nothing(tmp_path):
    grd = _tree(tmp_path)
    old_id = message_ids(grd, GRIT_DIR)[2][1]  # IDS_A, <else> branch
    credit_id = message_ids(grd, GRIT_DIR)[3][1]
    xtb = grd.parent / "s_nl.xtb"
    xtb.write_text(
        '<?xml version="1.0" ?>\n<translationbundle lang="nl">\n'
        '<translation id="%s">Over Chromium</translation>\n'
        '<translation id="%s">De auteurs van Chromium</translation>\n'
        "</translationbundle>\n" % (old_id, credit_id),
        encoding="utf-8",
    )
    script = [sys.executable, str(ROOT / "scripts/rebrand_strings.py"), str(tmp_path)]

    first = subprocess.run(script, capture_output=True, text=True, check=True)
    assert first.stdout.strip() == "changed=3"  # IDS_B, IDS_A (else), and IDS_A (else) in components
    new_id = message_ids(grd, GRIT_DIR)[2][1]
    assert new_id != old_id
    out = xtb.read_text(encoding="utf-8")
    assert '<translation id="%s">Over LT</translation>' % new_id in out
    assert '<translation id="%s">De auteurs van Chromium</translation>' % credit_id in out
    assert "Google Chrome for Testing" in grd.read_text(encoding="utf-8")

    second = subprocess.run(script, capture_output=True, text=True, check=True)
    assert second.stdout.strip() == "changed=0"
    assert xtb.read_text(encoding="utf-8") == out
