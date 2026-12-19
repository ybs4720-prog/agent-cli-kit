import os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import unity

LOG = """[12:00:01] Start importing Assets/Old.cs
Assets/Old.cs(3,5): error CS0103: The name 'gone' does not exist in the current context
Reloading assemblies after forced synchronous recompile.
Assets/Scripts/Player.cs(12,9): error CS1002: ; expected
Assets/Scripts/Player.cs(12,9): error CS1002: ; expected
Scripts have compiler errors.
NullReferenceException: Object reference not set to an instance of an object
NullReferenceException: Object reference not set to an instance of an object
ArgumentException: bad value
just a normal line
"""


class UnityPure(unittest.TestCase):
    def test_only_errors_after_last_reload(self):
        comp, other = unity.summarize_log(LOG)
        self.assertEqual(comp, ["Assets/Scripts/Player.cs(12,9): error CS1002: ; expected",
                                "Scripts have compiler errors."])
        self.assertEqual(other["NullReferenceException: Object reference not set to an instance of an object"], 2)
        self.assertEqual(other["ArgumentException: bad value"], 1)

    def test_whole_log_includes_old_errors(self):
        comp, _ = unity.summarize_log(LOG, whole=True)
        self.assertTrue(any("CS0103" in l for l in comp))

    def test_clean_log(self):
        self.assertEqual(unity.summarize_log("Reloading assemblies\nall good\n"), ([], {}))

    def test_project_paths(self):
        cl = ('"X:\\Unity\\Editor\\Unity.exe" -projectpath "X:\\work\\My Game" -useHub\n'
              'Unity.exe -projectPath X:\\work\\Other -batchmode\n'
              'Unity.exe -projectPath X:\\work\\Other')
        self.assertEqual(unity.project_paths(cl), ["X:\\work\\My Game", "X:\\work\\Other"])

    def test_editor_version_and_lock(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(unity.editor_version(d))
            (Path(d) / "ProjectSettings").mkdir()
            (Path(d) / "ProjectSettings" / "ProjectVersion.txt").write_text(
                "m_EditorVersion: 2022.3.22f1\nm_EditorVersionWithRevision: 2022.3.22f1 (abc)\n")
            self.assertEqual(unity.editor_version(d), "2022.3.22f1")
            self.assertFalse(unity.is_open(d))            # no lock file
            (Path(d) / "Temp").mkdir()
            (Path(d) / "Temp" / "UnityLockfile").write_text("")
            self.assertFalse(unity.is_open(d))            # stale lock, nobody holds it


if __name__ == "__main__":
    unittest.main()
