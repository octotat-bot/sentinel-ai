import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch

from sentinel.start import preflight,ready


class StartTests(unittest.TestCase):
    @patch("sentinel.start.socket.socket")
    @patch("sentinel.start.subprocess.check_output",return_value="v22.0.0")
    @patch("sentinel.start.shutil.which",return_value="/bin/tool")
    @patch("sentinel.start.importlib.util.find_spec",return_value=object())
    def test_preflight(self,spec,which,version,socket):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            failures=preflight(root,{})
            self.assertEqual(len(failures),2)
            model=root/"artifacts/live_ml/models.joblib"
            model.parent.mkdir(parents=True)
            model.touch()
            (root/"frontend/node_modules/next").mkdir(parents=True)
            self.assertEqual(preflight(root,{}),[])
            socket.return_value.__enter__.return_value.bind.side_effect=OSError("busy")
            self.assertEqual(len(preflight(root,{})),2)

    def test_readiness_exited(self):
        proc=Mock()
        proc.poll.return_value=2
        proc.returncode=2
        with self.assertRaisesRegex(RuntimeError,"exited with code 2"):
            ready(proc,"http://127.0.0.1:8000/health",lambda:False)

    def test_readiness_cancelled(self):
        with self.assertRaisesRegex(RuntimeError,"interrupted"):
            ready(Mock(),"http://127.0.0.1:8000/health",lambda:True)
