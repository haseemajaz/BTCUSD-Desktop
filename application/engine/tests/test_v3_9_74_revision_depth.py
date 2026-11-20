"""Depth failures must remain validation errors without creating output."""
import json,tempfile,unittest,copy
from pathlib import Path
from unittest.mock import patch
import server
from runtime_utils import strict_json_loads,strict_json_read,atomic_json_write
from analysis_export import render_text,export_latest_to_desktop

def nested():
 p={};v=p
 for _ in range(15000):v['extra']={};v=v['extra']
 return p

def text():return '{"x":'+'['*15000+'0'+']'*15000+'}'

class DepthTests(unittest.TestCase):
 def test_nested_object_decode_is_valueerror(self):
  with self.assertRaisesRegex(ValueError,'nesting'):strict_json_loads(text())
 def test_nested_array_decode_is_valueerror(self):
  with self.assertRaisesRegex(ValueError,'nesting'):strict_json_loads('['*15000+'0'+']'*15000,require_object=False)
 def test_bounded_file_decode_is_valueerror(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'source.json';p.write_text(text())
   with self.assertRaisesRegex(ValueError,'nesting'):strict_json_read(p)
 def test_render_depth_is_valueerror(self):
  with self.assertRaises(ValueError):render_text(nested())
 def test_export_depth_creates_no_directory(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'absent'
   with self.assertRaises(ValueError):export_latest_to_desktop(output_directory=p,snapshot=nested())
   self.assertFalse(p.exists())
 def test_atomic_depth_preserves_existing_file(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'old.json';p.write_text('{"old":true}')
   with patch("runtime_utils.json.dumps",side_effect=RecursionError("depth")),self.assertRaisesRegex(ValueError,"nesting"):atomic_json_write(p,{"valid":True})
   self.assertEqual(p.read_text(),'{"old":true}');self.assertEqual(len(list(Path(d).iterdir())),1)
 def test_atomic_depth_creates_no_directory(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'absent'/'new.json'
   with patch("runtime_utils.json.dumps",side_effect=RecursionError("depth")),self.assertRaisesRegex(ValueError,"nesting"):atomic_json_write(p,{"valid":True})
   self.assertFalse(p.parent.exists())
 def test_depth_http_is_structured_422(self):
  saved=copy.deepcopy(server.state)
  try:
   server.state.update(history_quality={},timeframes_ready=8)
   with tempfile.TemporaryDirectory() as d:
    root=Path(d);(root/'latest_ai_export_source.json').write_text(text())
    with patch.object(server,'DATA_DIR',root),patch.object(server,'_publication_gate',return_value={'ready':True}),patch('analysis_export.desktop_directory') as dest,server.app.test_client() as c:res=c.post('/api/export-ai-analysis')
    self.assertEqual(res.status_code,422);self.assertFalse(res.get_json()['ok']);dest.assert_not_called()
  finally:server.state.clear();server.state.update(saved)
 def test_normal_json_unchanged(self):self.assertEqual(strict_json_loads('{"x":[1,2.5,null,true]}'),{'x':[1,2.5,None,True]})
 def test_duplicate_numeric_controls_remain_rejected(self):
  for value in ['{"a":1,"a":2}','{"x":NaN}','{"x":1e999}','{"x":1e-999}']:
   with self.subTest(value=value),self.assertRaises(ValueError):strict_json_loads(value)
