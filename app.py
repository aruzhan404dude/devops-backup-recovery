"""BackupGuard: local teaching prototype; dependency-free Python."""
import hashlib, json, os, re, secrets, shutil, sqlite3, threading, time, uuid, zipfile
from datetime import datetime, timezone
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from html import escape
from tempfile import TemporaryDirectory

ID = re.compile(r"backup-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}\.zip")
MAX_BYTES = 25 * 1024 * 1024

def digest(data):
    return hashlib.sha256(data).hexdigest()

class BackupService:
    def __init__(self, root, source):
        self.root, self.source = Path(root), Path(source)
        self.lock = threading.RLock()
        self.db = self.root / "records.db"
        self.archives = self.root / "archives"
        self.restored = self.root / "restored"
        self.stats = {"backup_success_total":0,"backup_failure_total":0,
                      "restore_success_total":0,"restore_failure_total":0,
                      "http_requests_total":0,"backup_last_duration_seconds":0,
                      "restore_last_duration_seconds":0,"backup_last_success_timestamp_seconds":0}
        for p in (self.root,self.archives,self.restored): p.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY, content TEXT NOT NULL)")
            if c.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0:
                c.execute("INSERT INTO records(content) VALUES (?)", ("DevOps demonstration record",))
    def add_record(self, content):
        if not 1 <= len(content.strip()) <= 200: raise ValueError("1–200 таңба қажет")
        with self.lock, closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO records(content) VALUES (?)", (content.strip(),))
    def records(self, db=None):
        with closing(sqlite3.connect(db or self.db)) as c:
            return c.execute("SELECT id,content FROM records ORDER BY id").fetchall()
    def list_backups(self):
        return sorted((p.name for p in self.archives.iterdir() if ID.fullmatch(p.name)), reverse=True)
    def log(self, event, detail):
        entry = {"time":datetime.now(timezone.utc).isoformat(),"event":event,"detail":str(detail)}
        with (self.root/"events.jsonl").open("a",encoding="utf-8") as f: f.write(json.dumps(entry,ensure_ascii=False)+"\n")
        print(json.dumps(entry,ensure_ascii=False),flush=True)
    def backup(self):
        start=time.perf_counter()
        with self.lock:
            name="backup-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8]+".zip"
            temp=self.archives/(name+".tmp")
            try:
                with TemporaryDirectory(dir=self.root) as work:
                    snapshot=Path(work)/"records.db"
                    with closing(sqlite3.connect(self.db)) as src, closing(sqlite3.connect(snapshot)) as dst: src.backup(dst)
                    files={"records.db":snapshot.read_bytes()}
                    for p in sorted(self.source.rglob("*")):
                        if p.is_file() and not p.is_symlink():
                            rel=p.relative_to(self.source).as_posix()
                            if any(x.is_symlink() for x in p.parents if x != self.source.parent): continue
                            if p.stat().st_size + sum(map(len, files.values())) > MAX_BYTES: raise ValueError("Source file too large")
                            files["source/"+rel]=p.read_bytes()
                    if sum(map(len,files.values()))>MAX_BYTES: raise ValueError("Backup too large")
                    manifest={k:digest(v) for k,v in files.items()}
                    with zipfile.ZipFile(temp,"w",zipfile.ZIP_DEFLATED) as z:
                        for k,v in files.items(): z.writestr(k,v)
                        z.writestr("manifest.json",json.dumps(manifest,sort_keys=True))
                    os.replace(temp,self.archives/name)
                self.stats["backup_success_total"]+=1
                self.stats["backup_last_success_timestamp_seconds"]=time.time()
                self.stats["backup_last_duration_seconds"]=time.perf_counter()-start
                self.log("backup_ok",name)
                return name
            except Exception as e:
                temp.unlink(missing_ok=True)
                self.stats["backup_failure_total"]+=1
                self.log("backup_error",type(e).__name__)
                raise
    def restore(self, name):
        start=time.perf_counter()
        with self.lock:
            try:
                if not ID.fullmatch(name): raise ValueError("Invalid backup name")
                path=self.archives/name
                if not path.is_file(): raise ValueError("Backup not found")
                with zipfile.ZipFile(path) as z:
                    members=z.infolist()
                    if sum(i.file_size for i in members)>MAX_BYTES+1024*1024: raise ValueError("Archive too large")
                    names=[i.filename for i in members]
                    if len(names)!=len(set(names)) or "manifest.json" not in names: raise ValueError("Invalid manifest")
                    manifest=json.loads(z.read("manifest.json"))
                    if not isinstance(manifest,dict) or set(names)!=(set(manifest)|{"manifest.json"}) or "records.db" not in manifest: raise ValueError("Manifest mismatch")
                    if "manifest.json" in manifest: raise ValueError("Invalid manifest")
                    data={}
                    for k,h in manifest.items():
                        parts=k.split("/")
                        if k!="records.db" and (not k.startswith("source/") or any(x in ("",".","..") for x in parts) or "\\" in k or ":" in k): raise ValueError("Unsafe path")
                        b=z.read(k)
                        if digest(b)!=h: raise ValueError("Checksum mismatch")
                        data[k]=b
                dest=self.restored/(name[:-4]+"-"+uuid.uuid4().hex[:8])
                try:
                    for k,b in data.items():
                        p=dest/k; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b)
                    with closing(sqlite3.connect(dest/"records.db")) as c:
                        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok": raise ValueError("Database integrity failure")
                        count=c.execute("SELECT COUNT(*) FROM records").fetchone()[0]
                except Exception:
                    shutil.rmtree(dest,ignore_errors=True); raise
                self.stats["restore_success_total"]+=1
                self.stats["restore_last_duration_seconds"]=time.perf_counter()-start
                self.log("restore_ok",f"{dest.name}; records={count}")
                return dest,count
            except Exception as e:
                self.stats["restore_failure_total"]+=1
                self.log("restore_error",type(e).__name__)
                raise
    def metrics(self):
        with self.lock:
            values=dict(self.stats)
            values["backup_archive_count"]=len(self.list_backups())
            values["backup_archive_bytes"]=sum((self.archives/n).stat().st_size for n in self.list_backups())
            values["process_cpu_seconds_total"]=time.process_time()
            try:
                import resource
                rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                values["process_peak_resident_memory_bytes"]=rss*1024 if os.name=="posix" and __import__("sys").platform!="darwin" else rss
            except ImportError: pass
            return "\n".join(f"# TYPE {k} {'counter' if k.endswith('_total') else 'gauge'}\n{k} {v}" for k,v in values.items())+"\n"

def make_server(service, host="127.0.0.1", port=8080):
    token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def send(self, status, body, kind="text/html; charset=utf-8"):
            b=body.encode("utf-8"); self.send_response(status)
            self.send_header("Content-Type",kind); self.send_header("Content-Length",str(len(b)))
            self.send_header("Cache-Control","no-store"); self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
            self.end_headers(); self.wfile.write(b)
        def page(self, message="Жүйе дайын",status=200):
            backups=service.list_backups()
            opts="".join(f'<option>{escape(n)}</option>' for n in backups)
            records="".join(f"<li>{i}: {escape(t)}</li>" for i,t in service.records())
            recent=sorted(service.restored.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True)[:5]
            restored=""
            for p in recent:
                if (p/"records.db").is_file():
                    snapshot=service.records(p/"records.db")
                    details="".join(f"<li>{i}: {escape(t)}</li>" for i,t in snapshot)
                    restored+=f"<li>{escape(p.name)} — {len(snapshot)} жазба<ul>{details}</ul></li>"
            hidden=f'<input type="hidden" name="csrf" value="{token}">'
            self.send(status,f"""<!doctype html><html lang="kk"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>BackupGuard</title>
<style>body{{font:16px system-ui;background:#eff6ff;color:#18334b;margin:0}} header{{background:#163f68;color:white;padding:28px}} main{{max-width:1000px;margin:auto;padding:24px}} section{{background:white;border:1px solid #dce8f5;border-radius:12px;padding:20px;margin:16px 0}} h1,h2{{margin:0 0 12px}} button{{background:#1765a2;border:0;color:white;padding:12px;border-radius:6px}} input,select{{padding:10px;max-width:100%;border:1px solid #9eb8d2;border-radius:6px}} .status{{background:#dceefc;padding:12px;border-radius:8px}} li{{margin:8px 0;overflow-wrap:anywhere}} a{{color:#1765a2}}</style>
<header><h1>BackupGuard</h1>DevOps | Резервтік көшіру және қалпына келтіру</header><main>
<p class="status">{escape(message)} · Архивтер: {len(backups)}</p>
<section><h2>Деректер базасы</h2><ul>{records}</ul><form method="post" action="/record">{hidden}<input name="content" maxlength="200" required placeholder="Демонстрациялық жазба"><button>Қосу</button></form></section>
<section><h2>Резервтік көшіру</h2><p>SQLite және source файлдары, SHA-256 бақылау сомасы.</p><form method="post" action="/backup">{hidden}<button>Резервтік көшірме жасау</button></form></section>
<section><h2>Қалпына келтіру</h2><p>Көшірме бөлек каталогқа ашылады, бастапқы деректер өзгермейді.</p><form method="post" action="/restore">{hidden}<select name="name" required>{opts}</select><button {'disabled' if not backups else ''}>Қалпына келтіру</button></form><ul>{restored}</ul></section>
<p><a href="/health">Health</a> · <a href="/metrics">Prometheus метрикалары</a></p></main></html>""")
        def do_GET(self):
            with service.lock: service.stats["http_requests_total"]+=1
            path=urlparse(self.path).path
            if path=="/health": self.send(200,"ok\n","text/plain")
            elif path=="/metrics": self.send(200,service.metrics(),"text/plain; version=0.0.4")
            elif path=="/": self.page()
            else: self.send(404,"Not found","text/plain")
        def do_POST(self):
            with service.lock: service.stats["http_requests_total"]+=1
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=4096: raise ValueError("Invalid request size")
                form=parse_qs(self.rfile.read(n).decode(),keep_blank_values=True)
                if not secrets.compare_digest(form.get("csrf",[""])[0],token): self.send(403,"Forbidden","text/plain"); return
                if self.path=="/backup": msg="Көшірме жасалды: "+service.backup()
                elif self.path=="/restore":
                    dest,count=service.restore(form.get("name",[""])[0]); msg=f"Қалпына келді: {count} жазба, {dest.name}"
                elif self.path=="/record": service.add_record(form.get("content",[""])[0]); msg="Жазба қосылды"
                else: self.send(404,"Not found","text/plain"); return
                self.page(msg)
            except Exception as e: self.page("Операция орындалмады: "+type(e).__name__,400)
    return ThreadingHTTPServer((host,port),Handler)

def main():
    service=BackupService(os.getenv("DATA_DIR","data"),os.getenv("SOURCE_DIR","source"))
    interval=int(os.getenv("BACKUP_INTERVAL_SECONDS","300"))
    if interval<0: raise ValueError("Invalid interval")
    def schedule():
        while True:
            time.sleep(interval)
            try: service.backup()
            except Exception: pass
    if interval: threading.Thread(target=schedule,daemon=True).start()
    server=make_server(service,os.getenv("HOST","127.0.0.1"),int(os.getenv("PORT","8080")))
    print("BackupGuard running",flush=True); server.serve_forever()
if __name__=="__main__": main()
