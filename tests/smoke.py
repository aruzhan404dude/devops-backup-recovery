import re, urllib.request, urllib.parse, json
base="http://127.0.0.1:8080"
def get(url): return urllib.request.urlopen(url,timeout=10).read().decode()
assert get(base+"/health").strip()=="ok"
token=re.search('name="csrf" value="([^"]+)"',get(base))[1]
def post(path, **kwargs):
    return urllib.request.urlopen(base+path,data=urllib.parse.urlencode(dict(csrf=token,**kwargs)).encode(),timeout=10).read().decode()
page=post("/backup")
name=re.search(r"backup-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}\.zip",page)[0]
assert "Қалпына келді" in post("/restore",name=name)
assert "backup_success_total" in get(base+"/metrics")
print("Smoke passed: health, backup, recovery and metrics")
