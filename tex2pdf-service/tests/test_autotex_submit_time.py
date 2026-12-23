"""The submission time reaches autotex.pl as -U (it picks teTeX 2's texmf.cnf by it, as on CIT)."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tex2pdf import converter_driver, remote_call


class RemoteCallTsTest(unittest.TestCase):
    def post(self, service: str, ts: int | None) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "src.tar.gz")
            src.write_bytes(b"")
            with mock.patch.object(remote_call.requests, "post") as post:
                post.return_value = mock.Mock(status_code=500, text="stop", url=service)
                remote_call.convert_pdf_remote(
                    service, "hep-th/9901001v1", tmp, "t", str(src), False, 10, None, None, ts=ts
                )
            self.kwargs = post.call_args.kwargs
            return post.call_args.kwargs["params"]

    def test_autotex_service_gets_ts(self) -> None:
        self.assertEqual(self.post("https://autotex-api-te2.example/", 915148800)["ts"], 915148800)

    def test_no_ts_without_a_time(self) -> None:
        self.assertNotIn("ts", self.post("https://autotex-api-te2.example/", None))

    def test_convert_service_gets_ts(self) -> None:
        # an announced paper: the TeX Live backend skips unknown 00README.XXX keywords
        self.assertEqual(self.post("https://tex2pdf.example/convert/", 915148800)["ts"], 915148800)

    def test_read_timeout_outlives_the_budget(self) -> None:
        self.assertEqual(self.post("https://tex2pdf.example/convert/", None)["timeout"], 10)
        self.assertEqual(self.kwargs["timeout"], 10 + remote_call.REMOTE_TIMEOUT_MARGIN)


class AutoTeXDriverSubmitTimeTest(unittest.TestCase):
    def args(self, submit_time: int | None) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            driver = converter_driver.AutoTeXConverterDriver(
                tmp, "src.tar.gz", tag="hep-th/9901001v1", submit_time=submit_time
            )
            with mock.patch.object(converter_driver.subprocess, "Popen", side_effect=RuntimeError("stop")) as popen:
                with self.assertRaises(RuntimeError):
                    driver.generate_pdf()
            return popen.call_args.args[0]

    def test_submit_time_becomes_U(self) -> None:
        args = self.args(915148800)
        self.assertEqual(args[args.index("-U") + 1], "915148800")

    def test_no_U_without_a_time(self) -> None:
        self.assertNotIn("-U", self.args(None))


if __name__ == "__main__":
    unittest.main()
