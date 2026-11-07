import sqlite3, json

p = r"C:\Users\Administrator\myagent\chroma_db\chroma.sqlite3"
db = sqlite3.connect("file:%s?mode=ro" % p.replace("\\", "/"), uri=True)
c = db.cursor()
try:
    rows = c.execute("select id, name from collections order by name").fetchall()
except Exception as e:
    print("collections ERR", e)
    rows = []
total = 0
for cid, name in rows:
    try:
        n = c.execute("select count(*) from embeddings e join segments s on e.segment_id=s.id where s.collection=?", (cid,)).fetchone()[0]
    except Exception as e:
        n = "ERR:%s" % e
    try:
        total += int(n)
    except Exception:
        pass
    print("%-22s %s" % (name, n))
print("total rows:", total)
