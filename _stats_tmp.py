import sqlite3

db = sqlite3.connect(r"C:\Users\Administrator\myagent\sessions.db")
c = db.cursor()
tables = [r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
print("tables:", tables)
for t in ["sessions", "messages", "facts", "favorites", "intents", "diary", "moods", "summaries"]:
    try:
        print(t, c.execute("select count(*) from %s" % t).fetchone()[0])
    except Exception as e:
        print(t, "ERR", e)
try:
    print("owners:", c.execute("select owner, count(*) from sessions group by owner order by 2 desc limit 10").fetchall())
    print("span:", c.execute("select min(created_at), max(created_at) from messages").fetchone())
except Exception as e:
    print("owner/span ERR", e)
