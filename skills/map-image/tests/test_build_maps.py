"""Offline synthetic inputs only; no real API key or network requests."""
import base64
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_maps
import staticmap

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")


class RenderMaps(unittest.TestCase):
    def data(self):
        return {"name":"合成测试","coordinateSystem":"gcj02",
                "pois":[{"name":f"测试点{i+1}","lng":117+i/100,"lat":36} for i in range(12)],
                "days":[{"title":"合成一天","pointIndexes":[10,1]}]}

    def test_day_scope_global_numbers_and_no_key_in_manifest(self):
        requests=[]
        def opener(request,timeout):
            requests.append(request.full_url)
            return io.BytesIO(PNG)
        with tempfile.TemporaryDirectory() as directory:
            result=build_maps.render_maps(self.data(),directory,key="SYNTHETIC-PRIVATE",opener=opener)
            self.assertEqual(result["maps"][0]["numbers"],[11,2])
            self.assertEqual(result["maps"][0]["pointIndexes"],[10,1])
            self.assertEqual(Path(result["maps"][0]["path"]).read_bytes(),PNG)
            labels=parse_qs(urlsplit(requests[0]).query)["labels"][0].split("|")
            self.assertEqual([part.split(",",1)[0] for part in labels],["11","2"])
            text=Path(directory,"manifest.json").read_text()
            self.assertNotIn("SYNTHETIC-PRIVATE",text)
            self.assertNotIn("restapi.amap.com",text)
            self.assertNotIn("<",text)
            with self.assertRaises(FileExistsError):
                build_maps.render_maps(self.data(),directory,key="SYNTHETIC-PRIVATE",opener=opener)
            self.assertEqual(len(requests),1)

    def test_invalid_groups_fail_before_network_or_files(self):
        cases=[]
        item=self.data(); item["days"][0]["pointIndexes"]=list(range(11)); cases.append(item)
        item=self.data(); item["coordinateSystem"]="wgs84"; cases.append(item)
        item=self.data(); item["days"][0]["pointIndexes"]=[0,0]; cases.append(item)
        item=self.data(); item["pois"][0]["lng"]=float("nan"); cases.append(item)
        for item in cases:
            with tempfile.TemporaryDirectory() as directory:
                with self.assertRaises(ValueError):
                    build_maps.render_maps(item,Path(directory,"out"),key="SYNTHETIC",opener=lambda *a,**k:self.fail("network called"))
                self.assertFalse(Path(directory,"out").exists())

    def test_api_json_is_not_saved_as_png_or_echoed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeError) as failure:
                build_maps.render_maps(self.data(),directory,key="SYNTHETIC-PRIVATE",opener=lambda *a,**k:io.BytesIO(b'{"error":"SYNTHETIC-PRIVATE"}'))
            self.assertNotIn("SYNTHETIC-PRIVATE",str(failure.exception))
            self.assertFalse(list(Path(directory).glob("*.png")))

    def test_explicit_existing_mcp_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory,"mcp.json")
            path.write_text(json.dumps({"mcpServers":{"amap-maps":{"url":"https://example.invalid/mcp?key=SYNTHETIC"}}}))
            before=path.read_bytes()
            with patch.dict(os.environ,{},clear=True):
                self.assertEqual(staticmap.load_key(str(path)),"SYNTHETIC")
            self.assertEqual(path.read_bytes(),before)


if __name__=="__main__":
    unittest.main()
