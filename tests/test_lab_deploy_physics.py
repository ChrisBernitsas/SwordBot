from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from diagnostics.deploy_lab import (
    LAB_NAME, RECORDER_NAME, active_swordbot, digest, install_lunar, install_oneclient, verify,
)


def make_jar(path, cls, marker):
    with ZipFile(path, "w") as jar:
        jar.writestr(f"com/example/{cls}.class", marker)


class LabDeploymentTests(unittest.TestCase):
    def test_lunar_replacement_backs_up_only_swordbot_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            mods = base / "mods"
            mods.mkdir()
            artifact = base / LAB_NAME
            make_jar(artifact, "LocalLab", b"swordbotlocallab")
            obsolete = mods / "arbitrarily-renamed.jar"
            make_jar(obsolete, "Recorder", b"combatrecorder")
            old_digest = digest(obsolete)
            unrelated = mods / "examplemod-1.0.0.jar"
            make_jar(unrelated, "OtherMod", b"examplemod")
            backups = base / "backup"
            install_lunar(mods, artifact, backups)
            install_lunar(mods, artifact, backups)
            self.assertEqual(active_swordbot(mods), [mods / LAB_NAME])
            self.assertEqual(digest(mods / LAB_NAME), digest(artifact))
            self.assertTrue(unrelated.is_file())
            self.assertEqual([digest(path) for path in backups.iterdir()], [old_digest])

    def test_lunar_switches_between_lab_and_passive_recorder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mods = root / "mods"
            mods.mkdir()
            lab = root / LAB_NAME
            passive = root / RECORDER_NAME
            make_jar(lab, "LocalLab", b"swordbotlocallab")
            make_jar(passive, "Recorder", b"combatrecorder")
            backups = root / "backups"
            with redirect_stdout(io.StringIO()):
                for source in (lab, passive, passive, lab):
                    install_lunar(mods, source, backups)
                    verify(mods, digest(source), source.name)
            self.assertEqual(sorted(digest(path) for path in backups.iterdir()),
                             sorted((digest(lab), digest(passive))))

    def test_oneclient_deferred_import_is_verified_and_noop_on_rerun(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cluster = root / "clusters/1.8.9 Fabric"
            mods = cluster / "mods"
            mods.mkdir(parents=True)
            manifest = cluster / ".oneclient-mods.json"
            manifest.write_text(json.dumps({"version": 1, "cluster_id": 1, "entries": []}))
            source = root / LAB_NAME
            make_jar(source, "LocalLab", b"swordbotlocallab")
            expected = digest(source, "sha1")
            package = {"file_name": LAB_NAME, "enabled": True, "hash": expected}
            cache = root / "metadata/packages/mods/local/imported" / expected[:16] / LAB_NAME
            packages = []
            imports = []

            def cli(*args):
                if args[4] == "list":
                    return json.dumps({"packages": packages})
                self.assertEqual(args[4:], ("import", str(source)))
                imports.append(args[-1])
                packages.append(package)
                cache.parent.mkdir(parents=True)
                shutil.copyfile(source, cache)

            with patch("diagnostics.deploy_lab.call", cli), redirect_stdout(io.StringIO()):
                install_oneclient("oneclient", mods, source, root / "backups")
                install_oneclient("oneclient", mods, source, root / "backups")
                verify(mods, digest(source))
            self.assertEqual(imports, [str(source)])
            self.assertEqual((mods / LAB_NAME).resolve(), cache.resolve())
            self.assertEqual(json.loads(manifest.read_text())["entries"],
                             [{"path": "mods/recorder-lab.jar", "hash": expected}])
