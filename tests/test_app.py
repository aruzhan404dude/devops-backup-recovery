import tempfile, unittest, zipfile, threading, urllib.request, urllib.parse, re, json
from pathlib import Path
from app import BackupService, make_server

class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name); self.source=self.root/"source"; self.source.mkdir()
        (self.source/"a.txt").write_text("original")
        self.s=BackupService(self.root/"data",self.source)
    def tearDown(self): self.tmp.cleanup()
    def test_backup_exists(self):
        n=self.s.backup()
        self.assertTrue((self.s.archives/n).is_file())
        self.assertEqual(self.s.list_backups(),[n])
    def test_recovery_original_file(self):
        n=self.s.backup()
        (self.source/"a.txt").write_text("changed")
        p,count=self.s.restore(n)
        self.assertEqual((p/"source/a.txt").read_text(),"original")
        self.assertEqual((self.source/"a.txt").read_text(),"changed")
    def test_database_snapshot(self):
        self.s.add_record("Before snapshot"); n=self.s.backup(); self.s.add_record("After snapshot")
        p,count=self.s.restore(n)
        self.assertEqual(count,2)
        self.assertEqual(len(self.s.records()),3)
        self.assertEqual(self.s.records(p/"records.db")[-1][1],"Before snapshot")
    def test_checksum_failure(self):
        n=self.s.backup(); p=self.s.archives/n
        with zipfile.ZipFile(p) as z: data={k:z.read(k) for k in z.namelist()}
        data["source/a.txt"]=b"tampered"
        with zipfile.ZipFile(p,"w") as z:
            for k,v in data.items(): z.writestr(k,v)
        with self.assertRaises(ValueError): self.s.restore(n)
        self.assertFalse(list(self.s.restored.iterdir()))
    def test_traversal_rejected(self):
        with self.assertRaises(ValueError): self.s.restore("../secret.zip")
    def test_missing_backup(self):
        with self.assertRaises(ValueError): self.s.restore("backup-20260101T000000Z-abcdef12.zip")
    def test_metrics(self):
        n=self.s.backup(); self.s.restore(n)
        self.assertIn("backup_success_total 1",self.s.metrics())
        self.assertIn("restore_success_total 1",self.s.metrics())
    def test_logs(self):
        self.s.backup()
        self.assertEqual(json.loads((self.s.root/"events.jsonl").read_text().splitlines()[-1])["event"],"backup_ok")
    def test_validation(self):
        with self.assertRaises(ValueError): self.s.add_record(" ")
    def test_http(self):
        server=make_server(self.s,port=0)
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        base=f"http://127.0.0.1:{server.server_port}"
        try:
            self.assertEqual(urllib.request.urlopen(base+"/health").read(),b"ok\n")
            page=urllib.request.urlopen(base).read().decode()
            token=re.search('name="csrf" value="([^"]+)"',page)[1]
            data=urllib.parse.urlencode({"csrf":token}).encode()
            self.assertEqual(urllib.request.urlopen(base+"/backup",data=data).status,200)
            self.assertEqual(len(self.s.list_backups()),1)
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base+"/backup",data=b"csrf=bad")
            self.assertEqual(error.exception.code,403)
        finally: server.shutdown(); server.server_close(); thread.join()
if __name__=="__main__": unittest.main()
