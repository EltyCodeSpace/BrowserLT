# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Rename Chromium to the product name in the branded interface strings.

Usage: rebrand_strings.py <chromium src dir>

The name is PRODUCT_SHORTNAME from chrome/app/theme/chromium/BRANDING (patch
0001). "BrowserLT", the project's earlier name, is renamed too, so a tree that
was rebranded before picks up the new name.

Rewrites chrome/app/chromium_strings.grd, every .grdp it includes,
components/components_chromium_strings.grd and the .xtb translation files they
list. Grit keys a translation by a hash of the English text, so changing the
English changes the message ID; the .xtb entries are moved to the new IDs so
no language falls back to English.

Prints changed=<n> (messages whose ID changed; 0 when the tree is already
rebranded) and exits 0. Exits 2 if the message lists before and after the
rewrite do not pair up by name.
"""

import pathlib
import re
import signal
import sys

GRDS = (
    "chrome/app/chromium_strings.grd",
    "components/components_chromium_strings.grd",
)

# Credit lines and other products keep the name. Translations write "Chromium OS"
# with a no-break space or in Cyrillic ("ОС").
_CHROMIUM = re.compile(
    r'Chromium(?! Authors|[  ]?(?:OS|ОС)| open source| Flex|<ph name="END_LINK_CHROMIUM)'
    r'|BrowserLT'
)
BRANDING = "chrome/app/theme/chromium/BRANDING"
# The text of the link to the Chromium project is a credit line. Translations
# inflect or quote it ("Chromiumi", "„Chromium“"), so keep the whole link text.
_CREDIT_LINK = re.compile(r'(<ph name="BEGIN_LINK_CHROMIUM".*?<ph name="END_LINK_CHROMIUM")', re.DOTALL)
# Attribute values may contain '>', so match quoted values as a unit.
_MESSAGE = re.compile(r'(<message\b(?:[^>"]|"[^"]*")*>)(.*?)(</message>)', re.DOTALL)
_TRANSLATION = re.compile(
    r'(<translation\b(?:[^>"]|"[^"]*")*?\bid=")([^"]+)("(?:[^>"]|"[^"]*")*>)(.*?)(</translation>)',
    re.DOTALL,
)


def rebrand_text(text, name):
    pieces = _CREDIT_LINK.split(text)  # odd indexes are credit links
    return "".join(p if i % 2 else _CHROMIUM.sub(name, p) for i, p in enumerate(pieces))


def product_name(src):
    for line in _read(pathlib.Path(src, BRANDING)).splitlines():
        if line.startswith("PRODUCT_SHORTNAME="):
            return line.split("=", 1)[1].strip()
    raise ValueError("PRODUCT_SHORTNAME not found in " + BRANDING)


def _parse(grd, grit_dir):
    # The build checks the source tree; importing grit must not leave .pyc
    # files in it.
    sys.dont_write_bytecode = True
    if str(grit_dir) not in sys.path:
        sys.path.insert(0, str(grit_dir))
    from grit import grd_reader

    # Validation evaluates every <if expr>, which fails without the build's
    # defines. Skip it: Preorder() walks every branch anyway, which is what we
    # want, since the translations of inactive branches must move too.
    return grd_reader.Parse(str(grd), skip_validation_checks=True)


def message_ids(grd, grit_dir):
    root = _parse(grd, grit_dir)
    from grit.node import message

    return [
        (node.attrs["name"], node.GetCliques()[0].GetMessage().GetId())
        for node in root.Preorder()
        if isinstance(node, message.MessageNode)
    ]


def _parts_and_translations(grd, grit_dir):
    root = _parse(grd, grit_dir)
    parts, xtbs = [], []
    for node in root.Preorder():
        if node.name == "part":
            parts.append(pathlib.Path(grd.parent, node.attrs["file"]))
        elif node.name == "file" and node.parent.name == "translations":
            xtbs.append(pathlib.Path(grd.parent, node.attrs["path"]))
    return parts, xtbs


def _rewrite_messages(text, name):
    return _MESSAGE.sub(lambda m: m.group(1) + rebrand_text(m.group(2), name) + m.group(3), text)


def rewrite_xtb(xtb_text, id_map, name):
    def sub(m):
        old = m.group(2)
        if old not in id_map:
            return m.group(0)
        return m.group(1) + id_map[old] + m.group(3) + rebrand_text(m.group(4), name) + m.group(5)

    return _TRANSLATION.sub(sub, xtb_text)


def _read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def _write_if_changed(path, old, new):
    if new != old:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new)


def _rebrand_grd(src, rel, grit_dir, name):
    grd = src / rel
    parts, xtbs = _parts_and_translations(grd, grit_dir)
    before = message_ids(grd, grit_dir)
    originals = {path: _read(path) for path in [grd] + parts}
    for path, text in originals.items():
        _write_if_changed(path, text, _rewrite_messages(text, name))
    after = message_ids(grd, grit_dir)

    def fail(reason):
        # Put the English back: left rewritten, a second run would find no
        # changed IDs and never move the translations.
        for path, text in originals.items():
            _write_if_changed(path, _read(path), text)
        print("%s: %s" % (rel, reason), file=sys.stderr)

    if [name for name, _ in before] != [name for name, _ in after]:
        return fail("message list changed during the rewrite")

    id_map = {}
    for (_, old), (_, new) in zip(before, after):
        if old != new and id_map.setdefault(old, new) != new:
            return fail("message ID %s maps to two new IDs" % old)

    for path in xtbs:
        text = _read(path)
        _write_if_changed(path, text, rewrite_xtb(text, id_map, name))
    return sum(1 for (_, old), (_, new) in zip(before, after) if old != new)


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        return 1
    src = pathlib.Path(argv[1]).resolve()
    grit_dir = src / "tools" / "grit"
    # Stopped between rewriting the English and moving the translations, a
    # rerun would find no changed IDs and leave the translations orphaned.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    name = product_name(src)
    total = 0
    for rel in GRDS:
        changed = _rebrand_grd(src, rel, grit_dir, name)
        if changed is None:
            return 2
        total += changed
    print("changed=%d" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
