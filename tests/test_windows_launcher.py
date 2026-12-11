"""Check the launcher text through cmd.exe without running installers or the app."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

class WindowsLauncherTests(unittest.TestCase):
    def test_windows_batch_files_use_crlf_and_keep_final_window_open(self):
        for name in ('setup-windows.cmd','start.bat'):
            content=(ROOT/name).read_bytes()
            self.assertNotIn(b'\n',content.replace(b'\r\n',b''),name)
        text=(ROOT/'setup-windows.cmd').read_text(encoding='utf-8')
        self.assertIn(':end\necho.',text)
        self.assertIn('pause >nul',text)

    @unittest.skipUnless(os.name=='nt','Requires Windows cmd.exe')
    def test_chinese_startup_messages_are_parsed_as_echo_commands(self):
        text=(ROOT/'setup-windows.cmd').read_text(encoding='utf-8')
        # Only echo statements from the real launcher: no installation or mutation.
        lines=['@echo off','chcp 65001 >nul']+[line for line in text.splitlines() if line.startswith('echo ')]
        lines.append('echo LAUNCHER_TEXT_OK')
        with tempfile.TemporaryDirectory() as folder:
            script=Path(folder)/'messages.cmd'
            script.write_bytes(('\r\n'.join(lines)+'\r\n').encode('utf-8'))
            result=subprocess.run(['cmd.exe','/d','/c',str(script)],capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0)
        self.assertEqual(result.stderr,b'')
        self.assertIn(b'LAUNCHER_TEXT_OK',result.stdout)

if __name__=='__main__':
    unittest.main()
